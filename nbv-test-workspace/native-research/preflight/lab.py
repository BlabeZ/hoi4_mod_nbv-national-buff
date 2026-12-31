"""Offline Windows experiment. No live installation, game launch or Steam API.

Run without arguments for synthetic tests. --local GAME PROFILE additionally
reads known inputs and replays the integrated installer in a temporary folder.
"""
import argparse
from base64 import b64encode
from contextlib import contextmanager
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
if __package__:
    from . import build_guard
else:
    import build_guard

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import build_achievement as ae
import build_current as stats
import build_integrated as integrated
import live_image as image
from live_image import require
import release_target as target

CSC = Path(os.environ.get("WINDIR", "C:/Windows")) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
ARGS = ["--", "-debug", "two words", "", "测试", 'literal"quote', "C:\\a path\\", "&", "%temp%"]


def digest(data):
    return sha256(data).hexdigest()


def pack(edition, sequence, original, result, blocks):
    return dict(format=2, rollout="auto", game=target.VERSION, revision=target.REVISION, build=target.BUILD,
                edition=edition, sequence=sequence, input=digest(original), output=digest(result),
                length=len(result), parts=[dict(offset=pos, data=b64encode(part).decode("ascii"))
                                           for pos, part in blocks])


def compile_cs(out, *sources):
    args = [str(CSC), "/nologo", "/optimize+", "/warnaserror+", "/platform:x64",
            "/r:System.Web.Extensions.dll", "/out:" + str(out)]
    subprocess.run([*args, *map(str, sources)], cwd=out.parent, check=True, timeout=45)


def wait_for_recorder(pid):
    """Only the harness waits for its own short-lived Windows test double."""
    import _winapi
    try:
        handle = _winapi.OpenProcess(_winapi.SYNCHRONIZE, False, pid)
    except OSError as error:
        if error.winerror == 87:  # already exited
            return
        raise
    try:
        require(_winapi.WaitForSingleObject(handle, 5000) == _winapi.WAIT_OBJECT_0, "Recorder hung")
    finally:
        _winapi.CloseHandle(handle)


@contextmanager
def isolated(edition, plans, original, *, originals=None):
    with tempfile.TemporaryDirectory(dir=HERE, prefix="nbv lab 测试 ") as folder:
        root = Path(folder).resolve()
        require(root.parent == HERE and not root.is_junction(), "Bad test folder")
        game, profile, local, feed = [root / name for name in ("game", "profile", "local", "workshop")]
        for directory in (game, profile, local, feed):
            directory.mkdir()
        (game / "hoi4.exe").write_bytes(original)
        (game / "hoi4_rev.txt").write_text(target.REVISION, encoding="ascii")
        (game / "launcher-settings.json").write_text(json.dumps(dict(
            gameId="hoi4", rawVersion=target.VERSION, gameDataPath=str(profile), exePath="./hoi4.exe"
        )), encoding="utf-8")
        (profile / "dlc_load.json").write_text('{"disabled_dlcs":[]}', encoding="ascii")
        (root / "appmanifest_394360.acf").write_text(
            '"AppState"\n{\n"appid" "394360"\n"StateFlags" "4"\n'
            f'"buildid" "{target.BUILD}"\n"TargetBuildID" "0"\n}}\n', encoding="ascii")
        compile_cs(game / "dowser.exe", HERE / "Recorder.cs")
        # Only this uniquely named test double runs. Other isolated projects
        # may use the real Steam client while these fixtures are running.
        (game / "NBVLabChild.exe").write_bytes((game / "dowser.exe").read_bytes())
        packages = [build_guard.packet_for(plan) for plan in plans]
        fake = target.digest(game / "dowser.exe")
        config = root / "userdata/123/config/localconfig.vdf"
        config.parent.mkdir(parents=True)
        (root / "nbv-steam.fixture").touch()
        trusted = {} if edition == "ae" else (originals or {target.BUILD:original})
        pins = dict(Root=str(root), FakeLauncher=fake, Edition=edition,
                    Retail="|".join(f"{b}:{digest(v)}" for b,v in trusted.items()),
                    Config=config, StartGame=target.VERSION)
        build_guard.compile_set(local, pins, fixture=True)
        (feed / "update.nbv").write_bytes(packages[0])
        try:
            yield root, packages
        finally:
            # On assertion failure let our own just-started recorder close its image.
            record = game / "recorder.json"
            if record.exists():
                wait_for_recorder(json.loads(record.read_bytes())["pid"])
    require(not root.exists(), "Temporary directory was not removed")


def run(root, expected, *, args=None, reject=False, result=None, rolled_back=False, choice=""):
    game = root / "game"
    record = game / "recorder.json"
    exe = game / "hoi4.exe"
    before = (target.digest(exe), exe.stat().st_mtime_ns)
    require(not record.exists(), "Unexpected prior launcher receipt")
    command = [game / "dowser.exe", *ARGS] if args is None else args
    start = time.perf_counter()
    proc = subprocess.run([root / "local/Entry.exe", *command], cwd=root,
                          capture_output=True, timeout=25, env=dict(os.environ, NBV_FIXTURE_CHOICE=choice))
    ms = round((time.perf_counter() - start) * 1000)
    message = (proc.stdout + proc.stderr).decode("utf-8", "replace").strip()
    require(proc.returncode == (2 if reject else 0), (expected, proc.returncode, message))
    if expected:
        require(expected in message if reject else expected == message, (expected, message))
    if rolled_back:
        require(reject and target.digest(exe) == before[0], "Failed to roll back bytes")
        require(not (game / "nbv.prior").exists() and not (game / "nbv.pending").exists(),
                "Unexpected transaction debris")
    elif reject or expected in ("metadata-only", "current", "paused-original"):
        require((target.digest(exe), exe.stat().st_mtime_ns) == before, "Unexpected EXE write")
    if reject or expected in ("restored", "cancelled") or args == ["--repair-only"]:
        require(not record.exists(), "Refused/restore call launched a process")
    else:
        until = time.monotonic() + 5
        while not record.exists() and time.monotonic() < until:
            time.sleep(0.03)
        seen = json.loads(record.read_bytes())
        wait_for_recorder(seen["pid"])
        require(seen["args"] == ARGS and Path(seen["cwd"]) == game, "Bad argv or working directory")
        require(seen["digest"] == result, "Launcher saw wrong EXE")
        record.unlink()
    if result:
        require(target.digest(exe) == result, "Unexpected result")
    return ms


def check_probe(root):
    probe = root / "local/Probe.exe"
    receipt = root / "local/entry-probe.json"
    compile_cs(probe, HERE / "Entry.cs")
    for launcher, status in (("dowser.exe", "ok"), ("hoi4.exe", "wrong-entry")):
        game = root / "game"
        result = subprocess.run([probe, game / launcher, "--"], cwd=game, timeout=10)
        info = json.loads(receipt.read_bytes())
        require(info["entry"] == status and info["hasSeparator"] and
                result.returncode == (0 if status == "ok" else 2), "Probe failed")
        require(not (game / "recorder.json").exists(), "Probe forwarded unexpectedly")
        receipt.unlink()


def check_exit_before_launcher(root):
    """The entry must finish while its child is still up. No process watcher."""
    import _winapi
    game = root / "game"
    hold = game / "hold-recorder"
    receipt = game / "recorder.json"
    hold.touch(exist_ok=False)
    child = None
    try:
        with subprocess.Popen([root / "local/Entry.exe", game / "dowser.exe", *ARGS],
                              cwd=root, stdout=subprocess.DEVNULL) as proc:
            require(proc.wait(timeout=5) == 0, "Entry did not hand off")
            until = time.monotonic() + 3
            while not receipt.exists() and time.monotonic() < until:
                time.sleep(0.03)
            child = json.loads(receipt.read_bytes())["pid"]
            handle = _winapi.OpenProcess(_winapi.SYNCHRONIZE, False, child)
            try:
                require(_winapi.WaitForSingleObject(handle, 0) == _winapi.WAIT_TIMEOUT,
                        "Launcher exited before entry")
                blocked = subprocess.run([root / "local/Entry.exe", "--repair-only"], cwd=root,
                                         capture_output=True, timeout=3)
                require(blocked.returncode == 2 and b"busy" in blocked.stderr,
                        "Updater allowed a second launch while the first was active")
            finally:
                _winapi.CloseHandle(handle)
    finally:
        hold.unlink()
        if child:
            wait_for_recorder(child)
        receipt.unlink(missing_ok=True)


def synthetic():
    original = b"NOT AN EXECUTABLE. fixture: source"
    one, two = original[:20] + b"first", original[:20] + b"second"
    a = pack("stats", 1, original, one, [(20, b"first")])
    b = pack("stats", 2, original, two, [(20, b"second")])
    same = dict(b, sequence=3)
    refreshed = b"NOT AN EXECUTABLE. fixture: refresh"
    next_result = refreshed[:23] + b"next"
    new_input = pack("stats", 4, refreshed, next_result, [(23, b"next")])
    recertified = dict(new_input, sequence=5, build=target.BUILD + 1)
    revised_result = refreshed[:23] + b"revision"
    revised = pack("stats", 6, refreshed, revised_result, [(23, b"revision")])
    revised["build"] = target.BUILD + 2
    invalid = [(dict(a, build=a["build"] + 1), "wrong-or-pending-build"),
               (dict(a, companion={"item": ae.WORKSHOP_ID}), "wrong-source"),
               (dict(a, revision="0" * 40), "wrong-installation"),
               (dict(a, game="unknown"), "invalid-game-version"),
               (dict(a, game="1.020.2.1"), "invalid-game-version"),
               (dict(a, rollout="unstated"), "unknown-rollout"),
               (dict(a, format=1), "unsupported-release"),
               (dict(a, edition="ae"), "wrong-edition"),
               (dict(a, parts=a["parts"] * 2), "overlap-or-bounds"),
               (dict(a, length=21), "overlap-or-bounds"),
               (dict(a, output="0" * 64), "wrong-result")]
    plans = [a, b, same, new_input, recertified, revised]
    with isolated("stats", [*plans, *(p for p, _ in invalid)], original,
                  originals={target.BUILD:original, target.BUILD+1:refreshed,
                             target.BUILD+2:refreshed}) as (root, packets):
        check_probe(root)
        game = root / "game"
        exe = game / "hoi4.exe"
        feed = root / "workshop/update.nbv"
        bak = root / "local" / (digest(original) + ".original")
        for raw, reason in [(b"", "bad-size"), (b"xyz", "short-package"),
                             (b"NBV4 " + packets[0][5:], "package-fingerprint-mismatch"),
                             (packets[0][:-1]+b"!", "package-fingerprint-mismatch"),
                             *zip(packets[len(plans):], (reason for _, reason in invalid), strict=True)]:
            feed.write_bytes(raw)
            run(root, reason, reject=True)
        feed.write_bytes(packets[0])
        run(root, "wrong-entry", args=[exe], reject=True)
        run(root, "missing-command", args=[], reject=True)
        run(root, "wrong-entry", args=["%command%"], reject=True)
        other = root / "local/dowser.exe"
        other.write_bytes(b"not an executable")
        run(root, "outside-lab", args=[other], reject=True)
        other.unlink()
        fake = game / "dowser.exe"
        original_stub = fake.read_bytes()
        fake.write_bytes(b"replacement")
        run(root, "untrusted-launcher", reject=True)
        fake.write_bytes(original_stub)
        stub = game / "NBVLabChild.exe"
        stub.write_bytes(b"replacement")
        run(root, "untrusted-launcher", reject=True)
        stub.write_bytes(original_stub)
        with (root / "local/guard.lock").open("rb"):
            run(root, "", reject=True)
        exe.write_bytes(b"X" + original[1:])
        run(root, "unknown-program", reject=True)
        exe.write_bytes(original)
        dlcs = root / "profile/dlc_load.json"
        dlcs.write_text('{"disabled_dlcs":["fixture"]}')
        run(root, "disabled-dlc", reject=True)
        dlcs.write_text('{"disabled_dlcs":[]}')
        acf = root / "appmanifest_394360.acf"
        ready = acf.read_text()
        acf.write_text(ready.replace('"4"', '"6"'))
        run(root, "wrong-or-pending-build", reject=True)
        acf.write_text(ready)
        (game / "nbv.prior").write_bytes(b"interrupted")
        run(root, "recovery-needed", reject=True)
        (game / "nbv.prior").unlink()
        require(not bak.exists(), "A rejected input made a backup")
        run(root, "updated", result=digest(one))
        run(root, "current", result=digest(one))
        check_exit_before_launcher(root)
        require(bak.read_bytes() == original, "Backup is wrong")
        feed.write_bytes(packets[1])
        active = root / "local/last-good.nbv"
        # Keep the old receipt readable but deny its replacement. The failure
        # happens *after* the EXE swap and must put the previous image back.
        with active.open("rb"):
            run(root, "commit-failed-rolled-back", reject=True, rolled_back=True)
        require(active.read_bytes() == packets[0] and not (root / "local/receipt.pending").exists(),
                "Failed to retain the working release")
        run(root, "updated", result=digest(two))
        feed.write_bytes(packets[2])
        with active.open("rb"):
            run(root, "", reject=True)
        require(not (root / "local/receipt.pending").exists(), "UI receipt was not rolled back")
        run(root, "metadata-only", result=digest(two))
        feed.write_bytes(packets[0])
        run(root, "rollback-or-conflict", reject=True)
        feed.write_bytes(packets[2])
        exe.write_bytes(original)
        run(root, "updated", args=["--repair-only"], result=digest(two))
        run(root, "current", result=digest(two))
        bak.write_bytes(one)
        run(root, "backup-mismatch", args=["--restore"], reject=True)
        bak.write_bytes(original)
        # Either side can arrive first. No cross-application, old backup reuse
        # or downgrade when the source and fingerprinted package are out of sync.
        feed.write_bytes(packets[3])
        run(root, "unknown-program", reject=True)
        feed.write_bytes(packets[2])
        exe.write_bytes(refreshed)
        run(root, "unknown-program", reject=True)
        run(root, "not-managed", args=["--restore"], reject=True)
        feed.write_bytes(packets[3])
        run(root, "updated", result=digest(next_result))
        require(bak.read_bytes() == original, "Older backup was overwritten")
        # Synthetic metadata change, identical source and installed output.
        # An updated manifest alone must never count as publisher approval.
        feed.write_bytes(packets[4])
        run(root, "wrong-or-pending-build", reject=True)
        acf.write_text(ready.replace(str(target.BUILD), str(recertified["build"])))
        feed.write_bytes(packets[3])
        run(root, "wrong-or-pending-build", reject=True)
        feed.write_bytes(packets[4])
        run(root, "metadata-only", result=digest(next_result))
        require(active.read_bytes() == packets[4], "New approval was not recorded")
        # The game build ID and the NBV component both change, but the base
        # image stays exactly the same. Only its own full backup can be used.
        feed.write_bytes(packets[5])
        acf.write_text(ready.replace(str(target.BUILD), str(revised["build"])))
        current_backup = root / "local" / (digest(refreshed) + ".original")
        current_backup.write_bytes(original)
        run(root, "original-mismatch", reject=True)
        current_backup.write_bytes(refreshed)
        run(root, "updated", result=digest(revised_result))
        require(active.read_bytes() == packets[5], "Revised component not committed")
        run(root, "restored", args=["--restore"], result=digest(refreshed))
        run(root, "auto-disabled", args=["--repair-only"], reject=True, result=digest(refreshed))
        run(root, "paused-original", result=digest(refreshed))
        exe.write_bytes(original)
        run(root, "paused-file-mismatch", reject=True)
    print("PASS: release fingerprint, refusals, repair, rollback after swap, restore, UI/build metadata, "
          "no repeat writes, argv, exit before launcher")


def synthetic_releases():
    """Fictitious update sequence with inert text files only, never a second HOI4 build."""
    major, minor, patch, hotfix = map(int, target.VERSION.split("."))
    versions = [target.VERSION, f"{major}.{minor}.{patch}.{hotfix+1}",
                f"{major}.{minor}.{patch+1}.0", f"{major}.{minor+1}.0.0",
                f"{major}.{minor+1}.0.1", f"{major+1}.0.0.0"]
    sources, outputs, plans = [], [], []
    for i, version in enumerate(versions):
        # Equal lengths and different contents for every version.
        source = f"fixture game {i} data".encode()
        result = source[:8] + f"updated {i}".encode()
        plan = pack("stats", i+1, source, result, [(8, result[8:])])
        plan.update(game=version, build=target.BUILD+i, revision=f"{i+1:040x}")
        sources.append(source)
        outputs.append(result)
        plans.append(plan)
    plans.append(dict(plans[0], sequence=30))  # bigger counter cannot bless a downgrade
    with isolated("stats", plans, sources[0],
                  originals={target.BUILD+i:v for i,v in enumerate(sources)}) as (root, packets):
        exe, local = root / "game/hoi4.exe", root / "local"
        feed, active = root / "workshop/update.nbv", local / "last-good.nbv"
        acf = root / "appmanifest_394360.acf"
        acf_template = acf.read_text()
        config = exe.parent / "launcher-settings.json"
        options = json.loads(config.read_bytes())

        def install_game(i):
            plan = plans[i]
            config.write_text(json.dumps(dict(options, rawVersion=plan["game"])))
            (exe.parent / "hoi4_rev.txt").write_text(plan["revision"])
            acf.write_text(acf_template.replace(str(target.BUILD), str(plan["build"])))
            exe.write_bytes(sources[i])

        install_game(0)
        run(root, "updated", result=digest(outputs[0]))
        feed.write_bytes(packets[1])
        run(root, "waiting-for-game", reject=True)
        install_game(1)
        feed.write_bytes(packets[0])
        run(root, "waiting-for-patch", reject=True)
        run(root, "continued-original", result=digest(sources[1]), choice="continue")
        feed.write_bytes(packets[1])
        run(root, "updated", result=digest(outputs[1]))
        run(root, "current", result=digest(outputs[1]))

        for i in range(2, len(versions)):
            install_game(i)
            run(root, "waiting-for-patch", reject=True)
            run(root, "continued-original", result=digest(sources[i]), choice="continue")
            require(active.read_bytes() == packets[i-1], "Unmatched game advanced the receipt")
            feed.write_bytes(packets[i])
            exe.write_bytes(outputs[i-1])
            run(root, "unknown-program", reject=True)
            exe.write_bytes(outputs[i])
            run(root, "unknown-program", reject=True)
            exe.write_bytes(sources[i])
            run(root, "updated", result=digest(outputs[i]))
            backup = local / (digest(sources[i]) + ".original")
            require(active.read_bytes() == packets[i] and backup.read_bytes() == sources[i],
                    "Missing matching release receipt or original")
            run(root, "current", result=digest(outputs[i]))
        install_game(0)
        feed.write_bytes(packets[-1])
        run(root, "game-downgrade", reject=True)
        require(active.read_bytes() == packets[len(versions)-1], "Rejected release changed the receipt")
    print("PASS: exact releases across all version components, stale package, handoff, downgrade refusal")


def original_for_replay(installed, standard, combined):
    """Recover a local reference *only* for this test, never as an install fallback."""
    require(digest(installed) == image.ORIGINAL and digest(standard) == stats.PROGRAM
            and digest(combined) == ae.PROGRAM, "Test fixture changed")
    # The two local builds differ only by the already recorded 13 bytes.
    # Undo the existing third-party change in RAM, reject any non-retail result.
    base = bytearray(installed)
    differences = 0
    for start in range(0, len(standard), 65536):
        left, right = standard[start:start+65536], combined[start:start+65536]
        if left != right:
            for index, (a, b) in enumerate(zip(left, right)):
                if a != b:
                    require(base[start+index] == b, "Mismatched local references")
                    base[start+index] = a
                    differences += 1
    require(differences == 13 and digest(base) == target.RETAIL, "Not the pinned retail input")
    return bytes(base)


def local_replay(game, profile):
    """Real local inputs, simulated launcher and Steam configuration. No real installs."""
    if __package__:
        from . import release_bundle as bundle, test_install as checks
    else:
        import release_bundle as bundle, test_install as checks
    settings = json.loads((game / "launcher-settings.json").read_bytes())
    require(settings["gameDataPath"] == target.DAILY_PATH and
            json.loads((profile / "dlc_load.json").read_bytes())["disabled_dlcs"] == [], "Check profile")
    source = stats.OUTPUT / integrated.AE_FOLDER
    release = bundle.plan(game, source, 2)
    installed = (game / "hoi4.exe").read_bytes()
    # The historic pair is needed only for this machine's non-retail test reference.
    retail = (installed if digest(installed) == target.RETAIL else original_for_replay(
        installed, (stats.OUTPUT / integrated.FOLDERS["stats"] / integrated.EXE).read_bytes(),
        (stats.OUTPUT / integrated.LEGACY_AE / integrated.EXE).read_bytes()))
    for workshop in (False, True):
        replay_delivery(game, source, release, retail, checks, bundle, workshop=workshop,
                        before=installed if workshop else retail)


def replay_delivery(game, source, release, retail, checks, bundle, *, workshop, before):
    """Exercise the same verified payload with a local or Steam-owned registration."""
    with tempfile.TemporaryDirectory(prefix="nbv-full-") as tmp:
        root = Path(tmp).resolve()
        require(digest(before) in (image.ORIGINAL, target.RETAIL), "Unreviewed replay input")
        local, p, config = checks.initialize(root, before)
        original_config = config.read_bytes()
        for file in release["required"]:
            (local / file).parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(game / file,local / file)
        package = root / "steamapps" / "content-copy"
        bundle.stage(game,source,package,release,test_steam=True,launcher=target.digest(local/"dowser.exe"))
        if workshop:
            item = root / "steamapps/workshop/content/394360/1234"
            item.parent.mkdir(parents=True)
            package.rename(item)
            package = item
            reg = p / "mod/ugc_1234.mod"
            reg.write_bytes((package/"descriptor.mod").read_bytes() +
                            f'path="{item.as_posix()}"\nremote_file_id="1234"\n'.encode())
            (p/"dlc_load.json").write_bytes(b'{"enabled_mods":["mod/ugc_1234.mod"],"disabled_dlcs":[]}')
        selection = (p/"dlc_load.json").read_bytes()
        initial = {file.name:file.read_bytes() for file in (p/"mod").glob("*.mod")}
        setup = package / "NBVSetup.exe"
        checks.invoke(setup,["--install",local,config])
        home = p / "NBV"
        require(target.digest(local/"hoi4.exe") == release["output"],"Installed program mismatch")
        backup = home / "first-install.bak"
        official = home / (target.RETAIL + ".original")
        require(target.digest(backup) == digest(before), "Wrong first-install backup")
        if before != retail:
            require(not official.exists(), "Third-party backup confused with retail")
            checks.invoke(home/"NBVRecovery.exe", ["--restore-initial"])
            require(target.digest(local/"hoi4.exe") == image.ORIGINAL, "Wrong pre-install restoration")
            checks.invoke(home/"NBVRecovery.exe", ["--resume"])
            checks.relay(local, home, release["output"])
        names = {file.name for file in (p/"mod").glob("*.mod")}
        require(names == (set(initial) if workshop else set(initial) | {"nbv-native.mod"}),
                "Unexpected local registration")
        actual = package if workshop else home/"active"/"nbv-native"
        folders = {"common", "gfx", "events", "interface", "localisation"}
        payload = package/"mod"/"nbv-native"
        for path in payload.rglob("*"):
            if path.is_file():
                require(target.digest(actual/path.relative_to(payload)) == target.digest(path),
                        "Incomplete single registration")
        timings = []
        for _ in range(3):
            require(checks.relay(local,home,release["output"],timings=timings)["result"] == "current",
                    "Handoff failed")
        print("Workshop" if workshop else "Local","verified, simulated Steam handoff (seconds):",timings)
        program = local / "hoi4.exe"
        program.write_bytes(retail)
        stamp = program.stat().st_mtime_ns
        (package / "update.nbv").unlink()
        (home / "NBVUpdate.exe").unlink()
        checks.relay(local,home,target.RETAIL)
        require(target.digest(backup) == digest(before) and target.digest(official) == target.RETAIL
                and (home / f"official-{target.BUILD}.json").is_file(), "Missing separate backups")
        paths = {path.relative_to(home/"active").as_posix() for path in (home/"active").rglob("*")
                 if path.is_file()}
        require(paths == {"nbv-native/descriptor.mod"}
                and stamp == program.stat().st_mtime_ns,"Fallback affected the game or left mod content")
        require(all(not (actual/name).exists() for name in folders) and (actual/"descriptor.mod").is_file(),
                "Enabled playset still exposes scripts")
        checks.invoke(home/"NBVRecovery.exe",["--uninstall"])
        require(target.digest(backup) == digest(before), "Uninstall lost pre-install file")
        require(initial == {f.name:f.read_bytes() for f in (p/"mod").glob("*.mod")} and
                selection == (p/"dlc_load.json").read_bytes(), "Changed unrelated registration or selection")
        require(config.read_bytes() == original_config and program.read_bytes() == retail,"Recovery mismatch")
        print("PASS integrated keyless local files:",release["release"],"requirements",len(release["required"]),
              "install, silent handoff, fallback, disable, restore Steam fixture")
    require(not root.exists(), "Temporary test directory remains")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--local", nargs=2, type=Path, metavar=("GAME", "PROFILE"))
    options = parser.parse_args()
    synthetic()
    synthetic_releases()
    if options.local:
        local_replay(*(p.resolve(strict=True) for p in options.local))
