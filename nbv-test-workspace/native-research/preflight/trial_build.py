"""Build and test a one-use Steam relay. The default command only runs fixtures."""
import json
from pathlib import Path
import subprocess
import tempfile
import uuid

import lab
from lab import HERE, CSC, target, require


def compile_trial(home, game, profile, manifest, launcher, settings, program, playset, token, *, fixture):
    """Pin paths and fingerprints at compile time, never from a Workshop script."""
    require(home.is_dir() and not list(home.iterdir()), "Use a fresh relay folder")
    files = dict(Home=str(home), Game=str(game), Profile=str(profile), Manifest=str(manifest),
                 GameVersion=target.VERSION, Build=str(target.BUILD), Revision=target.REVISION,
                 Launcher=launcher, Settings=settings, Program=program, Playset=playset, Session=token)
    pins = home / "Pins.cs"
    code = "internal static class Pins {\n" + "".join(
        f"internal const string {name} = {json.dumps(value)};\n" for name, value in files.items())
    pins.write_text(code + "}\n", encoding="ascii")
    out = home / "NBVTrial.exe"
    defines = "TRIAL;TRIAL_FIXTURE" if fixture else "TRIAL"
    subprocess.run([str(CSC), "/nologo", "/target:winexe", "/optimize+", "/platform:x64",
                    "/warnaserror+", "/r:System.Web.Extensions.dll", "/define:" + defines,
                    "/out:" + str(out), str(HERE / "Entry.cs"), str(HERE / "Trial.cs"), str(HERE / "ReleaseFile.cs"), str(pins)],
                   cwd=home, timeout=40, check=True)
    return out


def self_test():
    with tempfile.TemporaryDirectory(dir=HERE, prefix="nbv relay 测试 ") as tmp:
        root = Path(tmp).resolve()
        require(root.parent == HERE and not root.is_junction(), "Wrong fixture root")
        game, profile, home = [root / n for n in ("game", "profile", "local")]
        for p in (game, profile, home):
            p.mkdir()
        fake, exe = game / "dowser.exe", game / "hoi4.exe"
        fake.write_bytes(b"Not a launcher. Never execute.")
        exe.write_bytes(b"Not a game.")
        settings = game / "launcher-settings.json"
        settings.write_text(json.dumps(dict(rawVersion=target.VERSION, gameDataPath=profile.as_posix(),
                                            gameId="hoi4", exePath="./hoi4.exe")), encoding="utf-8")
        (game / "hoi4_rev.txt").write_text(target.REVISION, encoding="ascii")
        playset = profile / "dlc_load.json"
        playset.write_bytes(b'{"disabled_dlcs":[],"enabled_mods":[]}')
        manifest = root / "appmanifest_394360.acf"
        manifest.write_text('"appid" "394360"\n"StateFlags" "4"\n"TargetBuildID" "0"\n'
                            f'"buildid" "{target.BUILD}"\n', encoding="ascii")
        token = uuid.uuid4().hex
        pins = (game, profile, manifest, target.digest(fake), target.digest(settings),
                target.digest(exe), target.digest(playset), token)
        # Compile both variants. Only the fixture variant runs and it has
        # no Process.Start call in the validation branch.
        other = root / "compile-only"
        other.mkdir()
        compile_trial(other, *pins, fixture=False)
        relay = compile_trial(home, *pins, fixture=True)
        record = home / "handoff.json"
        ready = home / "ready"
        ready.write_text(token, encoding="ascii")

        def check(status, entry=fake, args=("--",), replay=False):
            proc = subprocess.run([relay, entry, *args], cwd=game, timeout=12)
            receipt = json.loads(record.read_bytes())
            require(proc.returncode == (0 if status == "verified" else 2) and
                    receipt["result"] == status and not receipt["forwarded"], (receipt, status))
            if replay:
                duplicate = subprocess.run([relay, entry, *args], cwd=game, timeout=12)
                require(duplicate.returncode == 3 and receipt == json.loads(record.read_bytes()),
                        "Second launch was not blocked")
            record.unlink()

        check("verified", replay=True)
        check("wrong-entry", entry=exe)
        check("unexpected-command", args=("--", "-extra"))
        for path, data, expected in (
            (ready, b"wrong", "inactive-session"),
            (settings, b"{}", "changed-settings"),
            (playset, b"{}", "changed-profile"),
            (exe, b"another program", "changed-program"),
            (fake, b"another entry", "changed-launcher"),
            (manifest, manifest.read_bytes().replace(b'"4"', b'"6"'), "pending-build"),
            (game / "hoi4_rev.txt", b"wrong", "wrong-installation"),
        ):
            saved = path.read_bytes()
            path.write_bytes(data)
            check(expected)
            path.write_bytes(saved)
        (profile / "logs").mkdir()
        check("changed-profile")
    require(not root.exists(), "Relay fixture remains")
    print("PASS: read-only handoff checks, replay refusal, 10 negative controls, no forwarding")


if __name__ == "__main__":
    self_test()
