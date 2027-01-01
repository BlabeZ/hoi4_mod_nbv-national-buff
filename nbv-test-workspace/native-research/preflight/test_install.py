"""End-to-end Windows installation and silent startup with a dummy launcher only."""
from datetime import datetime
from pathlib import Path
import json
import os
import subprocess
import tempfile
import time
import unittest

if __package__:
    from . import lab
    from .test_steam_options import config
else:
    import lab
    from test_steam_options import config

t = lab.target
RULES = "mod/nbv-native/common/nbv_achieves.txt"
LEGACY_RULES = "mod/nbv-native/common/achievements.txt"
TRIGGER = "mod/nbv-native/common/scripted_triggers/nbv_achievements.txt"
UI = "mod/nbv-native/interface/nbv.gui"
DESC = "mod/nbv-native/descriptor.mod"
# Pinned only by CANDIDATE + STEAM_OPTIONS_FIXTURE, never accepted as actual games.
ACHIEVEMENT = b"fixture achievement"
NEXT_RETAIL = b"fixture second official"


def descriptor(version, game):
    data = (f'name="国家修正统计"\nversion="{version}"\nsupported_version="{game}"\ntags={{ "Utilities" }}\n'
            'dependencies={\n    "Project One"\n    "Project Two"\n}\n').encode()
    return {DESC:data, "descriptor.mod":data, "mod/nbv-native.mod":data + b'path="mod/nbv-native"\n'}


def initialize(root, retail, *, recorder=None):
    apps = root / "steamapps"
    game = apps / "common/Hearts of Iron IV"
    profile = root / "隔离测试"
    config_file = root / "userdata/123/config/localconfig.vdf"
    for path in (game, profile / "mod", config_file.parent):
        path.mkdir(parents=True)
    (root / "nbv-steam.fixture").touch()
    config_file.write_bytes(config('-debug "two words"'))
    (game / "hoi4.exe").write_bytes(retail)
    (game / "hoi4_rev.txt").write_text(t.REVISION, "ascii")
    (game / "launcher-settings.json").write_text(json.dumps(dict(
        gameId="hoi4", exePath="./hoi4.exe", rawVersion=t.VERSION, gameDataPath=str(profile))), "utf-8")
    (apps / "appmanifest_394360.acf").write_text(
        '"appid" "394360"\n"StateFlags" "4"\n"TargetBuildID" "0"\n'
        f'"buildid" "{t.BUILD}"\n', "ascii")
    (profile / "dlc_load.json").write_bytes(b'{"enabled_mods":["mod/nbv-native.mod"],"disabled_dlcs":[]}')
    (profile / "mod/other.mod").write_bytes(b'other')
    if recorder is None:
        lab.compile_cs(game / "dowser.exe", lab.HERE / "Recorder.cs")
    else:
        (game / "dowser.exe").write_bytes(recorder)
    return game, profile, config_file


def invoke(exe, args, *, code=0, cwd=None):
    proc = subprocess.run([exe, *args], cwd=cwd or exe.parent, capture_output=True, timeout=45,
                          env=dict(os.environ, SteamAppId="394360"), creationflags=subprocess.CREATE_NO_WINDOW)
    if proc.returncode != code:
        raise AssertionError((exe.name, proc.returncode, proc.stdout, proc.stderr))
    return proc


def relay(game, home, expected, *, timings=None):
    # Inert test assembly hashed as the simulated dowser. Never accept real game paths.
    root = game.parents[2]
    assert (root / "nbv-steam.fixture").is_file() and home.is_relative_to(root)
    record = game / "recorder.json"
    assert not record.exists()
    start = time.perf_counter()
    invoke(home / "Entry.exe", [game / "dowser.exe", *lab.ARGS], cwd=game)
    if timings is not None:
        timings.append(round(time.perf_counter() - start, 3))
    until = time.monotonic() + 3
    while not record.exists() and time.monotonic() < until:
        time.sleep(0.025)
    seen = json.loads(record.read_bytes())
    lab.wait_for_recorder(seen["pid"])
    record.unlink()
    assert seen["args"] == lab.ARGS and Path(seen["cwd"]) == game and seen["digest"] == expected
    return json.loads((home / "last-launch.json").read_bytes())


@unittest.skipUnless(os.name == "nt" and lab.CSC.is_file(), "Requires Windows .NET Framework")
class Integrated(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory(prefix="nbv-package-")
        cls.addClassCleanup(tmp.cleanup)
        cls.master = Path(tmp.name).resolve()
        cls.retail, cls.output = b"fixture official", b"fixture integrated program"
        cls.files = {"game/hoi4.exe":cls.output, RULES:b"rules", UI:b"interface", TRIGGER:b"gate",
                     "mod/nbv-native/interface/topbar.gui":b"bar", "mod/nbv-native/interface/alerts.gui":b"alerts",
                     "mod/nbv-native/gfx/overview.dds":b"art", "mod/nbv-native/events/events.txt":b"events",
                     "mod/nbv-native/localisation/text.yml":b"labels", **descriptor("0.9.0",t.VERSION)}

        def prepare(files, release, sequence, version=t.VERSION, build=t.BUILD):
            files.update(descriptor(release, version))
            meta = dict(edition="single-player-ae", release=release, runtime="0.8.7", game_version=version,
                        steam_build=build, source_sha256=lab.digest(files["game/hoi4.exe"]),
                        rules_sha256=lab.digest(files[RULES]), trigger_sha256=lab.digest(files[TRIGGER]),
                        mod="nbv-native", layout="shared", vanilla_order=["nbv-native"],
                        sha256={k:lab.digest(v) for k,v in files.items() if k!="manifest.json"})
            files["manifest.json"] = json.dumps(meta).encode()
            return dict(format=5, app=394360, sequence=sequence, game=version, build=build, revision=t.REVISION,
                        input=lab.digest(cls.retail), output=meta["source_sha256"], length=len(files["game/hoi4.exe"]),
                        edition=meta["edition"], release=meta["release"], runtime=meta["runtime"], rollout="auto",
                        manifest=lab.digest(files["manifest.json"]), rules=meta["rules_sha256"],
                        required={"hoi4_rev.txt":lab.digest(t.REVISION.encode())})
        plan = prepare(cls.files, "0.9.0", 8)
        cls.upgrade = {**cls.files, "game/hoi4.exe": b"second integrated program", UI:b"updated UI"}
        next_plan = prepare(cls.upgrade, "0.9.1", 9)
        cls.patch_version = "1.20.2.2"
        cls.relabeled = dict(cls.files)
        cls.compatible = dict(cls.upgrade)
        cls.major = {**cls.upgrade, "game/hoi4.exe": b"matching major update"}
        cls.older = dict(cls.files)
        cls.ancestor = dict(cls.files)
        cls.ui_only = {**cls.files, UI:b"another UI, identical program"}
        cls.conflict = dict(cls.upgrade)
        cls.malformed = dict(cls.upgrade)
        cls.split = {**cls.upgrade, "mod/nbv-vanilla-achievements/descriptor.mod":b"other mod"}
        cls.shadow = {**cls.upgrade, LEGACY_RULES:b"legacy rules"}
        plans = [plan, dict(plan,sequence=7), dict(plan,sequence=9,build=t.BUILD+1),
            dict(plan, sequence=9, edition="stats"), dict(plan, sequence=9, manifest="0"*64),
            dict(plan,sequence=9,format=3), dict(plan,sequence=9,rollout="manual"), next_plan,
            prepare(cls.relabeled,"0.9.0",10,cls.patch_version,t.BUILD+1),
            prepare(cls.compatible,"0.9.1",10,cls.patch_version,t.BUILD+1),
            prepare(cls.major,"1.0.0",11,"2.0.0.0",t.BUILD+2),prepare(cls.split,"0.9.2",11),
            prepare(cls.older,"0.8.9",12),prepare(cls.conflict,"0.9.0",13),
            prepare(cls.malformed,"0.09.2",14), prepare(cls.ancestor,"1.0.1",15,"2.0.0.0",t.BUILD+2),
            prepare(cls.ui_only,"0.9.2",10), prepare(cls.shadow,"0.9.2",11)]
        packets = [lab.build_guard.packet_for(item) for item in plans]
        rows = (cls.upgrade,cls.relabeled,cls.compatible,cls.major,cls.split,cls.older,cls.conflict,
                cls.malformed,cls.ancestor,cls.ui_only,cls.shadow)
        cls.packets = packets[:-len(rows)]
        for files, packet in zip(rows,packets[-len(rows):],strict=True):
            files.update({"update.nbv":packet,"nbv-release.json":lab.build_guard.body_for(packet)})
        cls.files["update.nbv"] = cls.packets[0]
        cls.files["nbv-release.json"] = lab.build_guard.body_for(cls.packets[0])
        for name, data in cls.files.items():
            path = cls.master / name
            path.parent.mkdir(exist_ok=True, parents=True)
            path.write_bytes(data)
        # Pin one copy of our test double for all cases.
        lab.compile_cs(cls.master / "recorder.exe", lab.HERE / "Recorder.cs")
        lab.build_guard.setup(cls.master, test_steam=True, launcher=t.digest(cls.master / "recorder.exe"))

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="nbv-install-"))).resolve()
        self.game, self.profile, self.config = initialize(
            self.root, self.retail, recorder=(self.master / "recorder.exe").read_bytes())
        self.playset = self.profile / "dlc_load.json"
        self.exe = self.game / "hoi4.exe"
        self.start = self.game / "dowser.exe"
        self.pkg = self.root / "local-package"
        for name in [*self.files,"NBVSetup.exe"]:
            dest = self.pkg / name
            dest.parent.mkdir(parents=True,exist_ok=True)
            dest.write_bytes((self.master / name).read_bytes())
        self.setup = self.pkg / "NBVSetup.exe"
        self.home = self.profile / "NBV"
        self.initial = self.home / "first-install.bak"
        self.initial_record = self.home / "first-install.json"
        self.entry = self.home / "Entry.exe"
        self.tool = self.home / "NBVRecovery.exe"
        self.acf = self.root / "steamapps/appmanifest_394360.acf"
        self.feed = self.pkg / "update.nbv"
        self.before = self.config.read_bytes()
        for f in [self.playset, self.profile / "mod/other.mod"]:
            self.addCleanup(lambda p,d:self.assertEqual(p.read_bytes(),d),f,f.read_bytes())

    def enabled(self, value):
        for name in [UI, RULES, TRIGGER]:
            self.assertEqual((self.home / "active" / name[4:]).is_file(),value)
        self.assertFalse((self.home / "active" / LEGACY_RULES[4:]).exists())
        self.assertTrue((self.home / "active/nbv-native/descriptor.mod").is_file())
        self.assertFalse((self.home / "active/nbv-vanilla-achievements").exists())

    def check_backup(self, record, data, build=t.BUILD, game=t.VERSION):
        meta = json.loads(record.read_bytes())
        self.assertEqual((meta["build"], meta["game"], meta["revision"]), (build, game, t.REVISION))
        self.assertEqual((meta["sha256"], meta["length"]), (lab.digest(data), len(data)))
        self.assertIsNotNone(datetime.fromisoformat(meta["utc"]).tzinfo)

    def check_official(self, data, build=t.BUILD, game=t.VERSION):
        self.assertEqual((self.home / (lab.digest(data) + ".original")).read_bytes(), data)
        self.check_backup(self.home / f"official-{build}.json", data, build, game)

    def install(self, initial=None):
        if initial is None:
            initial = self.retail
        else:
            self.exe.write_bytes(initial)
        unknowns = self.profile / "NBV-Backups"
        before = set(unknowns.iterdir()) if unknowns.exists() else None
        invoke(self.setup,["--check"])
        self.assertFalse(self.home.exists())
        self.assertEqual(set(unknowns.iterdir()) if unknowns.exists() else None, before)
        self.assertEqual(self.exe.read_bytes(), initial)
        invoke(self.setup,["--install", self.game, self.config])
        self.assertEqual(self.exe.read_bytes(),self.output)
        self.assertEqual(self.initial.read_bytes(), initial)
        self.check_backup(self.initial_record, initial)
        if initial == self.retail:
            self.check_official(initial)
        else:
            self.assertFalse(list(self.home.glob("*.original")))
            self.assertFalse(list(self.home.glob("official-*.json")))
        self.assertIn(b"%command%",self.config.read_bytes())
        self.enabled(True)

    def advance_steam(self, program):
        self.exe.write_bytes(program)
        self.acf.write_text(self.acf.read_text().replace(str(t.BUILD), str(t.BUILD + 1)))
        settings = self.game / "launcher-settings.json"
        settings.write_text(json.dumps(dict(json.loads(settings.read_bytes()), rawVersion=self.patch_version)))

    def publish_next(self, program, *, output=None):
        package = dict(self.compatible)
        record = json.loads(package["nbv-release.json"])
        record["input"] = lab.digest(program)
        if output is not None:
            # Model an accidental repack with coherent file fingerprints. Only
            # the identity of the chosen program reveals the wrong payload.
            package["game/hoi4.exe"] = output
            meta = json.loads(package["manifest.json"])
            meta["source_sha256"] = meta["sha256"]["game/hoi4.exe"] = lab.digest(output)
            package["manifest.json"] = json.dumps(meta).encode()
            record.update(output=lab.digest(output), length=len(output),
                          manifest=lab.digest(package["manifest.json"]))
        package["update.nbv"] = lab.build_guard.packet_for(record)
        package["nbv-release.json"] = lab.build_guard.body_for(package["update.nbv"])
        self.publish(package)

    def publish(self, files):
        for name, data in files.items():
            path = self.pkg / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)

    def as_workshop(self):
        # Steam owns the only registration. The installer must not edit it.
        item = self.root / "steamapps/workshop/content/394360/1234"
        item.parent.mkdir(parents=True)
        self.pkg.rename(item)
        self.pkg = item
        self.feed = item / "update.nbv"
        self.setup = item / "NBVSetup.exe"
        reg = self.profile / "mod/ugc_1234.mod"
        reg.write_bytes(f'name="国家修正统计"\npath="{item.as_posix()}"\nremote_file_id="1234"'.encode())
        self.addCleanup(lambda data:self.assertEqual(reg.read_bytes(), data), reg.read_bytes())

    def test_workshop_has_one_steam_owned_identity_and_fails_inert(self):
        self.as_workshop()
        self.install()
        names = {"common","interface","gfx","localisation","events"}
        def single():
            self.assertEqual({p.name for p in (self.profile / "mod").glob("*.mod")}, {"other.mod","ugc_1234.mod"})
        single()
        active = self.pkg / UI.removeprefix("mod/nbv-native/")
        self.assertTrue((self.pkg / "common/nbv_achieves.txt").is_file())
        self.assertFalse((self.pkg / "common/achievements.txt").exists())
        stamp = active.stat().st_mtime_ns
        self.assertEqual(relay(self.game, self.home, lab.digest(self.output))["result"], "current")
        self.assertEqual(active.stat().st_mtime_ns, stamp)
        self.publish(self.upgrade)
        expected = lab.digest(self.upgrade["game/hoi4.exe"])
        self.assertEqual(relay(self.game, self.home, expected)["result"], "updated")
        self.assertEqual(active.read_bytes(), b"updated UI")
        self.assertTrue(all((self.pkg / key).is_dir() for key in names))
        self.assertFalse(list(self.pkg.glob("nbv-preserved-*")))
        single()
        active.write_bytes(b"edited")
        self.feed.unlink()
        relay(self.game, self.home, lab.digest(self.retail))
        self.enabled(False)
        self.assertTrue(all(not (self.pkg / key).exists() for key in names))
        self.assertTrue(any(p.read_bytes() == b"edited" for p in self.pkg.glob("nbv-preserved-*/nbv.gui")))
        self.assertTrue((self.pkg / "descriptor.mod").is_file())
        self.publish(self.upgrade)
        self.assertEqual(relay(self.game, self.home, expected)["result"], "updated")
        self.assertTrue(active.exists())
        invoke(self.tool,["--uninstall"])
        self.assertTrue(all(not (self.pkg / key).exists() for key in names))
        self.assertEqual(self.config.read_bytes(), self.before)
        single()

    def test_offline_workshop_uninstall_preserves_steam_files(self):
        self.as_workshop()
        self.install()
        self.pkg.rename(self.root / "unsubscribed")
        invoke(self.tool,["--uninstall"])
        self.assertEqual(self.exe.read_bytes(), self.retail)
        self.assertFalse(self.pkg.exists())
        self.assertEqual(self.config.read_bytes(), self.before)

    def test_workshop_does_not_adopt_manual_files(self):
        self.as_workshop()
        manual = self.pkg / "common/achievements.txt"
        manual.parent.mkdir()
        manual.write_bytes(b"manual")
        stamp = self.exe.stat().st_mtime_ns
        invoke(self.setup,["--install", self.game, self.config],code=2)
        self.assertEqual(self.exe.stat().st_mtime_ns,stamp)
        self.assertEqual(manual.read_bytes(),b"manual")
        self.assertEqual(self.config.read_bytes(),self.before)

    def test_old_registrations_are_never_overwritten(self):
        path = self.profile / "mod/nbv-vanilla-achievements.mod"
        path.write_bytes(b"manually managed")
        invoke(self.setup,["--install", self.game, self.config],code=2)
        self.assertFalse(self.home.exists())
        self.assertEqual(path.read_bytes(),b"manually managed")
        self.assertEqual(self.exe.read_bytes(),self.retail)
        self.assertFalse((self.profile / "mod/nbv-native.mod").exists())

    def test_even_a_consistent_split_package_is_refused_before_replacement(self):
        self.install()
        self.exe.write_bytes(self.retail)
        stamp = self.exe.stat().st_mtime_ns
        self.publish(self.split)
        result = relay(self.game, self.home, lab.digest(self.retail))
        self.assertEqual(result["code"], "unexpected-registration")
        self.assertEqual(stamp, self.exe.stat().st_mtime_ns)
        self.enabled(False)

    def test_even_a_consistent_update_cannot_shadow_foreign_achievements(self):
        self.as_workshop()
        self.install()
        self.exe.write_bytes(self.retail)
        stamp = self.exe.stat().st_mtime_ns
        self.publish(self.shadow)
        result = relay(self.game, self.home, lab.digest(self.retail))
        self.assertEqual(result["code"], "incomplete-managed-mods")
        self.assertEqual(stamp, self.exe.stat().st_mtime_ns)
        self.assertFalse((self.pkg / "common").exists())
        self.enabled(False)

    def test_workshop_first_then_exact_matching_major_needs_no_manual_step(self):
        self.install()
        self.publish(self.major)
        status = relay(self.game,self.home,lab.digest(self.retail))
        self.assertEqual(status["code"], "waiting-for-game")
        self.assertFalse((self.home/"paused").exists())
        self.enabled(False)
        self.acf.write_text(self.acf.read_text().replace(str(t.BUILD),str(t.BUILD+2)))
        settings = self.game / "launcher-settings.json"
        settings.write_text(json.dumps(dict(json.loads(settings.read_bytes()),rawVersion="2.0.0.0")))
        expected = lab.digest(self.major["game/hoi4.exe"])
        self.assertEqual(relay(self.game,self.home,expected)["result"],"updated")
        self.enabled(True)
        self.assertEqual(relay(self.game,self.home,expected)["result"],"current")
        self.publish(self.files)
        status = relay(self.game,self.home,lab.digest(self.retail))
        self.assertEqual(status["code"],"waiting-for-patch")
        self.enabled(False)

    def test_paused_corrupt_ui_is_withdrawn_without_writing_program(self):
        self.as_workshop()
        self.install()
        invoke(self.tool,["--pause"])
        stamp = self.exe.stat().st_mtime_ns
        (self.pkg / "common/nbv_achieves.txt").write_bytes(b"tampered")
        self.assertEqual(relay(self.game,self.home,lab.digest(self.output))["result"],"interface-disabled")
        self.assertEqual(self.exe.stat().st_mtime_ns,stamp)
        self.assertFalse((self.pkg / "common").exists())
        self.enabled(False)

    def test_user_pause_is_not_undone_by_a_matching_package(self):
        self.install()
        invoke(self.tool,["--pause"])
        self.publish(self.upgrade)
        self.assertEqual(relay(self.game,self.home,lab.digest(self.output))["result"],"paused-installed")
        self.assertTrue((self.home / "paused").exists())
        invoke(self.tool,["--resume"])
        self.assertEqual(relay(self.game,self.home,lab.digest(self.upgrade["game/hoi4.exe"]))["result"],"updated")

    def test_install_play_restore_uninstall(self):
        self.install()
        self.assertEqual(relay(self.game,self.home,lab.digest(self.output))["result"],"current")
        self.exe.write_bytes(self.retail)
        self.assertEqual(relay(self.game,self.home,lab.digest(self.output))["result"],"updated")
        self.feed.unlink()
        (self.home / "NBVUpdate.exe").unlink()
        relay(self.game,self.home,lab.digest(self.retail))
        self.enabled(False)
        self.assertFalse((self.home / "paused").exists())
        invoke(self.tool,["--uninstall"])
        self.assertEqual(self.config.read_bytes(),self.before)
        self.assertFalse(self.entry.exists() or (self.profile / "mod/nbv-native.mod").exists())

    def test_steam_first_retains_new_game_and_deactivates_one_mod(self):
        self.install()
        # Model reissued official bytes, independently recognized even on a new build.
        self.exe.write_bytes(self.retail)
        stamp = self.exe.stat().st_mtime_ns
        self.acf.write_text(self.acf.read_text().replace(str(t.BUILD),str(t.BUILD+1)))
        settings = self.game / "launcher-settings.json"
        for version in ["1.20.2.2", "1.21.0.0"]:
            settings.write_text(json.dumps(dict(json.loads(settings.read_bytes()),rawVersion=version)))
            result = relay(self.game,self.home,lab.digest(self.retail))
            self.assertEqual(result["code"], "waiting-for-patch")
            self.assertEqual(self.exe.stat().st_mtime_ns,stamp)
            self.enabled(False)
        self.exe.write_bytes(b"unverified")
        invoke(self.entry,[self.start],cwd=self.game,code=2)
        self.assertFalse((self.game / "recorder.json").exists())
        self.assertEqual(self.exe.read_bytes(),b"unverified")

    def test_pending_download_hands_verified_game_to_launcher_without_mod(self):
        self.as_workshop()
        self.install()
        initial = self.acf.read_bytes()
        self.exe.write_bytes(self.retail)
        stamp = self.exe.stat().st_mtime_ns
        for pending in (initial.replace(b'"TargetBuildID" "0"', b'"TargetBuildID" "99999999"'),
                        initial.replace(b'"StateFlags" "4"', b'"StateFlags" "6"')):
            self.assertNotEqual(pending, initial)
            self.acf.write_bytes(pending)
            status = relay(self.game, self.home, lab.digest(self.retail))
            self.assertEqual(status["result"], "continued-original")
            self.assertEqual(status["code"], "wrong-or-pending-build")
            self.assertEqual(self.exe.stat().st_mtime_ns, stamp)
            self.assertEqual(self.acf.read_bytes(), pending)
            self.assertEqual((self.home / "last-good.nbv").read_bytes(), self.feed.read_bytes())
            self.assertFalse((self.pkg / "common").exists() or (self.pkg / "interface").exists())
            self.enabled(False)
        self.acf.write_bytes(initial)
        self.assertEqual(relay(self.game, self.home, lab.digest(self.output))["result"], "updated")
        self.enabled(True)
        self.assertTrue((self.pkg / "common/nbv_achieves.txt").is_file())
        self.assertFalse((self.pkg / "common/achievements.txt").exists())

    def test_invalid_packages_never_replace_steam_original(self):
        self.install()
        self.exe.write_bytes(self.retail)
        stamp = self.exe.stat().st_mtime_ns
        for packet in [*self.packets[1:],self.packets[0][:-1]+b"!"]:
            self.feed.write_bytes(packet)
            (self.pkg / "nbv-release.json").write_bytes(packet.partition(b"\n")[2])
            relay(self.game,self.home,lab.digest(self.retail))
            self.assertEqual(self.exe.stat().st_mtime_ns,stamp)
            self.enabled(False)

    def test_keyless_replacement_then_replay(self):
        self.install()
        for name, data in self.upgrade.items():
            (self.pkg / name).write_bytes(data)
        expected = lab.digest(self.upgrade["game/hoi4.exe"])
        self.assertEqual(relay(self.game,self.home,expected)["result"],"updated")
        self.assertEqual((self.home / "active" / UI[4:]).read_bytes(),b"updated UI")
        stamp = self.exe.stat().st_mtime_ns
        self.assertEqual(relay(self.game,self.home,expected)["result"],"current")
        self.assertEqual(self.exe.stat().st_mtime_ns,stamp)
        for name in self.upgrade:
            (self.pkg / name).write_bytes(self.files[name])
        result = relay(self.game,self.home,lab.digest(self.retail))
        self.assertEqual(result["code"],"rollback-or-conflict")
        self.enabled(False)
        self.assertIn(b"0.9.1",(self.home / "active/nbv-native/descriptor.mod").read_bytes())

    def test_sequence_alone_cannot_override_mod_version(self):
        self.install()
        self.exe.write_bytes(self.retail)
        stamp = self.exe.stat().st_mtime_ns
        for pkg, code in [(self.older,"component-downgrade"), (self.conflict,"release-conflict"),
                          (self.malformed,"invalid-component-version")]:
            with self.subTest(code=code):
                self.publish(pkg)
                result = relay(self.game,self.home,lab.digest(self.retail))
                self.assertEqual(result["code"],code)
                self.assertEqual(stamp,self.exe.stat().st_mtime_ns)
                self.assertEqual((self.home / "last-good.nbv").read_bytes(),self.files["update.nbv"])
                self.enabled(False)

    def test_same_retail_reissued_on_next_build_rejects_relabeled_old_output(self):
        self.install()
        self.advance_steam(self.retail)
        stamp = self.exe.stat().st_mtime_ns
        for name, data in self.relabeled.items():
            (self.pkg / name).write_bytes(data)
        self.assertEqual(relay(self.game,self.home,lab.digest(self.retail))["code"],"build-conflict")
        self.assertEqual(stamp,self.exe.stat().st_mtime_ns)
        self.enabled(False)
        for name, data in self.compatible.items():
            (self.pkg / name).write_bytes(data)
        expected = lab.digest(self.compatible["game/hoi4.exe"])
        self.assertEqual(relay(self.game,self.home,expected)["result"],"updated")
        self.enabled(True)
        self.check_official(self.retail)
        self.check_official(self.retail, t.BUILD + 1, self.patch_version)
        invoke(self.tool,["--restore"])
        self.assertEqual(self.exe.read_bytes(),self.retail)

    def test_new_manifest_cannot_reuse_an_older_binary_across_builds(self):
        self.install()
        self.publish(self.upgrade)
        relay(self.game,self.home,lab.digest(self.upgrade["game/hoi4.exe"]))
        accepted = (self.home/"last-good.nbv").read_bytes()
        self.acf.write_text(self.acf.read_text().replace(str(t.BUILD),str(t.BUILD+2)))
        settings = self.game / "launcher-settings.json"
        settings.write_text(json.dumps(dict(json.loads(settings.read_bytes()),rawVersion="2.0.0.0")))
        self.exe.write_bytes(self.retail)
        stamp = self.exe.stat().st_mtime_ns
        self.publish(self.ancestor)
        result = relay(self.game,self.home,lab.digest(self.retail))
        self.assertEqual(result["code"],"build-conflict")
        self.assertEqual(self.exe.stat().st_mtime_ns,stamp)
        self.assertEqual((self.home/"last-good.nbv").read_bytes(),accepted)
        self.enabled(False)

    def test_ui_only_same_retail_updates_one_mod_without_rewriting_program(self):
        self.install()
        stamp = self.exe.stat().st_mtime_ns
        self.publish(self.ui_only)
        result = relay(self.game,self.home,lab.digest(self.output))
        self.assertEqual(result["result"],"metadata-only")
        self.assertEqual(self.exe.stat().st_mtime_ns,stamp)
        self.assertEqual((self.home/"active"/UI[4:]).read_bytes(),self.ui_only[UI])
        self.enabled(True)

    def test_offline_uninstall_after_launcher_serialized_descriptors(self):
        self.install()
        for name, header in {
            "nbv-native":'name="国家修正统计"\nversion="0.9.0"\ntags={\n\t"Utilities"\n}\n'
                         'dependencies={\n\t"Project One"\n\t"Project Two"\n}\n',
        }.items():
            dest = self.profile / "mod" / (name+".mod")
            path = (self.home / "active" / name).as_posix()
            dest.write_bytes((header + f'supported_version="1.20.2.1"\npath="{path}"').encode())
        self.feed.unlink()
        invoke(self.tool,["--uninstall"])
        self.assertFalse(list((self.profile/"mod").glob("nbv*.mod")))
        self.assertEqual(self.exe.read_bytes(),self.retail)

    def test_uninstall_respects_user_edited_registration(self):
        self.install()
        reg = self.profile/"mod/nbv-native.mod"
        edited = reg.read_bytes() + b'# my settings\n'
        reg.write_bytes(edited)
        invoke(self.tool,["--uninstall"], code=2)
        self.assertEqual(reg.read_bytes(),edited)
        self.assertEqual(self.exe.read_bytes(),self.retail)
        self.assertEqual(self.config.read_bytes(),self.before)

    def test_corrupt_fallback_templates_do_not_block_verified_game(self):
        self.install()
        self.exe.write_bytes(self.retail)
        (self.home/"managed-mods/nbv-native/descriptor.mod").unlink()
        self.feed.unlink()
        relay(self.game,self.home,lab.digest(self.retail))
        self.assertFalse((self.home/"active").exists())
        self.assertTrue(any((p/UI[4:]).exists() for p in self.home.glob("nbv-preserved-*")))

    def test_detach_survives_blocked_worker_and_missing_subscription(self):
        self.install()
        self.feed.unlink()
        self.entry.unlink()
        with (self.home / "guard.lock").open("rb"):
            result = invoke(self.tool,["--detach"])
            self.assertIn(b"detached-check-mods",result.stdout)
            self.assertEqual(self.config.read_bytes(),self.before)
        invoke(self.tool,["--uninstall"])
        self.assertEqual(self.exe.read_bytes(),self.retail)

    def test_first_install_checks_input_before_creating_tools_and_can_retry(self):
        folder = self.profile / "NBV-Backups"
        for program in (self.output, b"manually replaced program", ACHIEVEMENT[:-1] + b"!"):
            self.exe.write_bytes(program)
            backup = folder / (lab.digest(program) + ".unverified")
            record = folder / (lab.digest(program) + ".json")
            for args in (["--check"], ["--install", self.game, self.config]):
                result = invoke(self.setup,args,code=2)
                self.assertIn(b"original-mismatch",result.stderr)
                self.assertFalse(self.home.exists())
                self.assertEqual(self.exe.read_bytes(),program)
                self.assertEqual(self.config.read_bytes(),self.before)
                if args[0] == "--check":
                    self.assertFalse(backup.exists() or record.exists())
                else:
                    self.assertEqual(backup.read_bytes(), program)
                    self.check_backup(record, program)
        self.exe.write_bytes(self.retail)
        self.install()
        self.assertEqual(len(list(folder.glob("*.unverified"))), 3)

    def test_unknown_backup_does_not_overwrite_existing_content(self):
        program = b"unverified manually installed program"
        self.exe.write_bytes(program)
        folder = self.profile / "NBV-Backups"
        folder.mkdir()
        backup = folder / (lab.digest(program) + ".unverified")
        backup.write_bytes(b"other user's backup")
        invoke(self.setup, ["--install", self.game, self.config], code=2)
        self.assertEqual(backup.read_bytes(), b"other user's backup")
        self.assertEqual(self.exe.read_bytes(), program)
        self.assertEqual(self.config.read_bytes(), self.before)
        self.assertFalse(self.home.exists())

    def test_modified_install_updates_and_restores_initial_offline(self):
        self.as_workshop()
        self.install(ACHIEVEMENT)
        initial_receipt = self.initial_record.read_bytes()
        self.assertEqual(relay(self.game, self.home, lab.digest(self.output))["result"], "current")
        self.publish(self.upgrade)
        expected = lab.digest(self.upgrade["game/hoi4.exe"])
        self.assertEqual(relay(self.game, self.home, expected)["result"], "updated")
        self.assertEqual(self.initial_record.read_bytes(), initial_receipt)
        self.assertEqual(self.initial.read_bytes(), ACHIEVEMENT)
        self.assertFalse(list(self.home.glob("*.original")))
        self.pkg.rename(self.root / "unsubscribed")
        self.entry.unlink()
        (self.home / "NBVUpdate.exe").unlink()
        invoke(self.tool, ["--restore"], code=2)
        self.assertEqual(self.exe.read_bytes(), self.upgrade["game/hoi4.exe"])
        self.assertIn(b"restored-initial", invoke(self.tool, ["--restore-initial"]).stdout)
        self.assertEqual(self.exe.read_bytes(), ACHIEVEMENT)
        self.assertTrue((self.home / "paused").exists())
        self.enabled(False)

    def test_modified_install_no_official_backup_hands_off_without_mod(self):
        self.install(ACHIEVEMENT)
        self.feed.unlink()
        live_time = self.exe.stat().st_mtime_ns
        status = relay(self.game, self.home, lab.digest(self.output))
        self.assertEqual(status["result"], "continued-installed")
        self.assertEqual(self.exe.stat().st_mtime_ns, live_time)
        self.assertFalse((self.home / "paused").exists())
        self.enabled(False)
        invoke(self.tool, ["--uninstall"])
        self.assertEqual(self.config.read_bytes(), self.before)
        self.assertEqual(self.exe.read_bytes(), ACHIEVEMENT)
        self.assertEqual(self.initial.read_bytes(), ACHIEVEMENT)
        self.assertFalse(self.entry.exists())

    def test_restored_modified_game_can_still_start_and_resume(self):
        self.install(ACHIEVEMENT)
        invoke(self.tool, ["--restore-initial"])
        self.assertEqual(relay(self.game, self.home, lab.digest(ACHIEVEMENT))["result"], "paused-initial")
        self.enabled(False)
        invoke(self.tool, ["--resume"])
        self.assertEqual(relay(self.game, self.home, lab.digest(self.output))["result"], "updated")
        self.enabled(True)
        self.assertEqual(self.initial.read_bytes(), ACHIEVEMENT)

    def test_modified_install_rollback_on_conflicting_launch_options(self):
        # This conflict is detected when attaching the entry, after replacement.
        external = config("-skiplauncher")
        self.exe.write_bytes(ACHIEVEMENT)
        self.config.write_bytes(external)
        invoke(self.setup, ["--install", self.game, self.config], code=2)
        self.assertEqual(self.config.read_bytes(), external)
        self.assertEqual(self.exe.read_bytes(), ACHIEVEMENT)
        self.assertEqual(self.initial.read_bytes(), ACHIEVEMENT)
        self.assertFalse((self.profile / "mod/nbv-native.mod").exists())

    def test_initial_recovery_rejects_corrupt_files_and_foreign_changes(self):
        self.install(ACHIEVEMENT)
        record = self.initial_record.read_bytes()
        changed = json.dumps(dict(json.loads(record), build=t.BUILD+1)).encode()
        for path, altered in [(self.initial, ACHIEVEMENT[:-1] + b"!"),
                              (self.initial_record, changed), (self.exe, b"other editor")]:
            with self.subTest(path=path.name):
                before = path.read_bytes()
                path.write_bytes(altered)
                current = self.exe.read_bytes()
                invoke(self.tool, ["--restore-initial"], code=2)
                self.assertEqual(self.exe.read_bytes(), current)
                self.assertEqual(path.read_bytes(), altered)
                self.assertFalse((self.home / "paused").exists())
                self.enabled(True)
                path.write_bytes(before)

    def damaged_backup_handoff(self, path):
        path.write_bytes(b"external change")
        self.publish(self.upgrade)
        stamp = self.exe.stat().st_mtime_ns
        status = relay(self.game, self.home, lab.digest(self.output))
        self.assertEqual(status["result"], "continued-installed")
        self.assertEqual(self.exe.stat().st_mtime_ns, stamp)
        self.assertEqual(path.read_bytes(), b"external change")
        self.assertEqual((self.home / "last-good.nbv").read_bytes(), self.files["update.nbv"])
        self.assertFalse((self.home / "paused").exists())
        self.enabled(False)

    def test_corrupt_initial_receipt_still_hands_off_verified_installed_program(self):
        self.install(ACHIEVEMENT)
        self.damaged_backup_handoff(self.initial_record)
        self.assertEqual(self.initial.read_bytes(), ACHIEVEMENT)

    def test_corrupt_official_backup_still_hands_off_verified_installed_program(self):
        self.install()
        self.damaged_backup_handoff(self.home / (lab.digest(self.retail) + ".original"))
        self.assertEqual(self.initial.read_bytes(), self.retail)

    def test_failed_automatic_restore_rechecks_installed_program_before_handoff(self):
        self.install()
        self.feed.unlink()
        # Simulate a read lock from an indexer. File.Replace cannot write back
        # the pristine game, but the exact installed image can still be verified.
        with self.exe.open("rb") as locked:
            self.assertEqual(relay(self.game, self.home, lab.digest(self.output))["result"], "continued-installed")
            self.assertEqual(locked.read(), self.output)
        self.assertFalse((self.home / "paused").exists())
        self.enabled(False)
        self.assertEqual(relay(self.game, self.home, lab.digest(self.retail))["result"], "continued-original")
        self.assertEqual(self.exe.read_bytes(), self.retail)

    def test_same_build_steam_repair_supplies_official_backup_after_modified_install(self):
        self.install(ACHIEVEMENT)
        first = self.initial_record.read_bytes()
        self.exe.write_bytes(self.retail)
        self.assertEqual(relay(self.game, self.home, lab.digest(self.output))["result"], "updated")
        self.check_official(self.retail)
        self.feed.unlink()
        self.assertEqual(relay(self.game, self.home, lab.digest(self.retail))["result"], "continued-original")
        self.enabled(False)
        self.assertEqual(self.initial.read_bytes(), ACHIEVEMENT)
        self.assertEqual(self.initial_record.read_bytes(), first)

    def test_new_retail_backed_up_before_patch_and_old_initial_never_restored(self):
        self.install(ACHIEVEMENT)
        self.advance_steam(NEXT_RETAIL)
        stamp = self.exe.stat().st_mtime_ns
        status = relay(self.game, self.home, lab.digest(NEXT_RETAIL))
        self.assertEqual(status["code"], "waiting-for-patch")
        self.assertEqual(self.exe.stat().st_mtime_ns, stamp)
        self.check_official(NEXT_RETAIL, t.BUILD + 1, self.patch_version)
        self.enabled(False)
        self.publish_next(NEXT_RETAIL)
        expected = self.compatible["game/hoi4.exe"]
        self.assertEqual(relay(self.game, self.home, lab.digest(expected))["result"], "updated")
        self.enabled(True)
        invoke(self.tool, ["--restore-initial"], code=2)
        self.assertEqual(self.exe.read_bytes(), expected)
        self.assertFalse((self.home / "paused").exists())
        self.enabled(True)
        invoke(self.tool, ["--restore"])
        self.assertEqual(self.exe.read_bytes(), NEXT_RETAIL)
        self.assertEqual(self.initial.read_bytes(), ACHIEVEMENT)
        self.check_backup(self.initial_record, ACHIEVEMENT)

    def test_distinct_official_backups_and_offline_recovery_after_steam_upgrade(self):
        self.install()
        old_record = self.home / f"official-{t.BUILD}.json"
        saved = old_record.read_bytes()
        self.advance_steam(NEXT_RETAIL)
        (self.home / "NBVUpdate.exe").unlink()
        self.assertEqual(relay(self.game, self.home, lab.digest(NEXT_RETAIL))["result"], "continued-original")
        self.check_official(NEXT_RETAIL, t.BUILD + 1, self.patch_version)
        self.check_official(self.retail)
        self.assertEqual(old_record.read_bytes(), saved)
        self.assertEqual(self.initial.read_bytes(), self.retail)
        self.enabled(False)

    def test_conflicting_official_archive_keeps_steam_program_and_prevents_install(self):
        self.install()
        self.advance_steam(NEXT_RETAIL)
        self.publish_next(NEXT_RETAIL)
        conflict = self.home / (lab.digest(NEXT_RETAIL) + ".original")
        conflict.write_bytes(b"external change")
        stamp = self.exe.stat().st_mtime_ns
        self.assertEqual(relay(self.game, self.home, lab.digest(NEXT_RETAIL))["result"], "continued-original")
        self.assertEqual(self.exe.stat().st_mtime_ns, stamp)
        self.assertEqual(conflict.read_bytes(), b"external change")
        self.assertEqual(self.initial.read_bytes(), self.retail)
        self.assertEqual((self.home / "last-good.nbv").read_bytes(), self.files["update.nbv"])
        self.enabled(False)

    def test_modified_program_not_accepted_as_retail_on_another_build(self):
        self.install()
        self.advance_steam(ACHIEVEMENT)
        self.publish_next(ACHIEVEMENT)
        invoke(self.entry, [self.start], cwd=self.game, code=2)
        self.assertFalse((self.game / "recorder.json").exists())
        self.assertEqual(self.exe.read_bytes(), ACHIEVEMENT)
        self.assertFalse((self.home / f"official-{t.BUILD + 1}.json").exists())
        self.assertFalse((self.home / (lab.digest(ACHIEVEMENT) + ".original")).exists())
        self.assertEqual(self.initial.read_bytes(), self.retail)

    def test_first_edition_programs_cannot_be_repackaged_as_new_integrated_build(self):
        self.install(ACHIEVEMENT)
        self.advance_steam(NEXT_RETAIL)
        stamp = self.exe.stat().st_mtime_ns
        for wrong in (ACHIEVEMENT, self.retail):
            with self.subTest(program=wrong):
                self.publish_next(NEXT_RETAIL, output=wrong)
                status = relay(self.game, self.home, lab.digest(NEXT_RETAIL))
                self.assertEqual(status["code"], "build-conflict")
                self.assertEqual(self.exe.stat().st_mtime_ns, stamp)
                self.assertEqual(self.initial.read_bytes(), ACHIEVEMENT)
                self.assertEqual((self.home / "last-good.nbv").read_bytes(), self.files["update.nbv"])
                self.enabled(False)

    def test_first_install_checks_build_and_revision_before_writes(self):
        settings = self.game / "launcher-settings.json"
        changes = [(self.acf, self.acf.read_bytes().replace(str(t.BUILD).encode(),b"99999999")),
                   (self.acf, self.acf.read_bytes().replace(b'"StateFlags" "4"', b'"StateFlags" "6"')),
                   (self.game/"hoi4_rev.txt",b"0"*40),
                   (settings,settings.read_bytes().replace(t.VERSION.encode(),b"1.21.0.0"))]
        for path, changed in changes:
            original = path.read_bytes()
            self.assertNotEqual(original,changed)
            path.write_bytes(changed)
            for program in (self.retail, ACHIEVEMENT):
                self.exe.write_bytes(program)
                error = invoke(self.setup,["--install",self.game,self.config],code=2)
                self.assertIn(b"wrong-or-pending-build",error.stderr)
                self.assertFalse(self.home.exists())
                self.assertFalse((self.profile / "NBV-Backups").exists())
                self.assertEqual(self.config.read_bytes(),self.before)
                self.assertEqual(self.exe.read_bytes(),program)
            path.write_bytes(original)

    def test_mixed_ui_or_exe_during_install(self):
        (self.pkg / UI).write_bytes(b"foreign")
        invoke(self.setup,["--check"],code=2)
        invoke(self.setup,["--install",self.game,self.config],code=2)
        self.assertFalse(self.home.exists())
        self.assertEqual(self.exe.read_bytes(),self.retail)
        self.assertEqual(self.config.read_bytes(),self.before)
        self.assertFalse((self.profile / "mod/nbv-native.mod").exists())

    def test_new_package_before_game_never_patches_unapproved_input(self):
        self.install()
        self.exe.write_bytes(self.retail)
        (self.pkg / "game/hoi4.exe").write_bytes(b"another release")
        result = relay(self.game,self.home,lab.digest(self.retail))
        self.assertEqual(result["code"],"bundle-file-mismatch")
        self.enabled(False)

    def test_changed_installed_mod_is_preserved_on_fallback(self):
        self.install()
        (self.home / "active" / UI[4:]).write_bytes(b"edited")
        self.exe.write_bytes(self.retail)
        self.feed.unlink()
        relay(self.game,self.home,lab.digest(self.retail))
        self.enabled(False)
        self.assertTrue(any((p/UI[4:]).read_bytes()==b"edited" for p in self.home.glob("nbv-preserved-*")))
