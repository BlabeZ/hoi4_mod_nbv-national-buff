"""Build local Windows tools. No installation, launch options or game writes."""
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import uuid

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import release_target as target
from live_image import require

CSC = Path(os.environ.get("WINDIR", "C:/Windows")) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
# Verified signed Paradox launcher shipped with the reference installation.
LAUNCHER = "d08035c314afcf513de77c2fd612b26da8a82537c64e8ac394b4b0a44a68fd3c"


PREFIX = b"NBV5 "


def packet_for(release):
    """Deterministic record with an integrity checksum, not a publisher signature."""
    body = (json.dumps(release,ensure_ascii=True,indent=2,sort_keys=True)+"\n").encode("ascii")
    result = PREFIX + sha256(body).hexdigest().encode("ascii") + b"\n" + body
    require(len(result) <= 262144, "Release too large")
    return result


def body_for(packet):
    header, sep, body = packet.partition(b"\n")
    require(sep and body and len(packet) <= 262144 and
            header == PREFIX + sha256(body).hexdigest().encode("ascii"), "Wrong release fingerprint")
    return body


def compile_set(home, pins, *, fixture, test_steam=False):
    """Embed only locally supplied trust roots. Compile recovery last to pin both tools."""
    require(home.is_dir() and not list(home.iterdir()) and home.resolve() == home, "Use a fresh directory")
    common = ["Entry.cs", "LaunchGuard.cs", "Lab.cs", "VersionPolicy.cs", "ReleaseFile.cs"]
    paths = ""
    if not fixture:
        common += ["OfficialFile.cs", "Bundle.cs", "ManagedMods.cs", "Registration.cs", "InstallPaths.cs"]
        paths = "".join(f"internal static string {k} {{ get {{ return InstallPaths.{k}; }} }}\n"
                        for k in ("Local", "Profile", "Config", "Game", "Manifest", "Download"))
    pins = dict(pins, Instance=uuid.uuid4().hex)
    with tempfile.TemporaryDirectory(prefix="nbv-build-") as folder:
        tmp = Path(folder)
        src = tmp / "Pins.cs"
        for name, kind, extra in (("NBVUpdate.exe", "WORKER", []), ("Entry.exe", "RELAY", []),
                                  ("NBVRecovery.exe", "RECOVERY", ["SteamOptions.cs", "Recovery.cs"])):
            src.write_text("internal static class Pins {\n" + paths + "".join(
                f"internal const string {k} = {json.dumps(str(v))};\n" for k, v in pins.items()) + "}\n",
                encoding="ascii")
            flags = ("LAB;STEAM_OPTIONS_FIXTURE;" if fixture else "CANDIDATE;") + kind
            if test_steam:
                flags += ";STEAM_OPTIONS_FIXTURE"
            dest = tmp / name
            subsystem = "exe" if fixture else "winexe"
            subprocess.run([str(CSC), "/nologo", "/optimize+", "/platform:x64", "/warnaserror+",
                            "/r:System.Web.Extensions.dll", "/r:System.Windows.Forms.dll",
                            "/r:System.Drawing.dll", "/codepage:65001", "/define:" + flags,
                            "/target:" + subsystem, "/out:" + str(dest), str(src),
                            *(str(HERE / f) for f in common + extra)], cwd=tmp, check=True, timeout=45)
            if kind != "RECOVERY":
                pins["Worker" if kind == "WORKER" else "Start"] = target.digest(dest)
        for name in ("NBVRecovery.exe", "NBVUpdate.exe", "Entry.exe"):
            with (home / name).open("xb") as out:
                out.write((tmp / name).read_bytes())


def candidate(home, packet, *, test_steam=False, launcher=LAUNCHER):
    """Build the one supported line. Only inert test fixtures can override the launcher pin."""
    require(test_steam or launcher == LAUNCHER, "Wrong launcher")
    release = json.loads(body_for(packet))
    require(release["edition"] == "single-player-ae" and release["format"] == 5
            and release["game"] == target.VERSION and release["build"] == target.BUILD
            and release["revision"] == target.REVISION and release["app"] == 394360,
            "Only the current integrated build can be installed")
    require(test_steam or release["input"] == target.RETAIL, "Wrong retail input")
    pins = dict(Edition=release["edition"], Retail=release["input"],
                Launcher=launcher, Sequence=release["sequence"], Initial=sha256(packet).hexdigest(),
                Revision=target.REVISION, Build=target.BUILD, StartGame=target.VERSION)
    compile_set(home, pins, fixture=False, test_steam=test_steam)


def setup(package, *, test_steam=False, launcher=LAUNCHER):
    """Embed the three pinned binaries. The mod's executable is data only."""
    packet = (package / "update.nbv").read_bytes()
    manifest = target.digest(package / "manifest.json")
    require(json.loads(body_for(packet))["manifest"] == manifest, "Mixed bundle")
    with tempfile.TemporaryDirectory(prefix="nbv-build-") as work:
        folder = Path(work)
        candidate(folder, packet, test_steam=test_steam, launcher=launcher)
        src = folder / "SetupPins.cs"
        src.write_text('internal static class SetupPins { internal const string Packet="' +
                       target.digest(package / "update.nbv") + '", Manifest="' + manifest + '"; }',
                       encoding="ascii")
        output = folder / "NBVSetup.exe"
        args = [str(CSC), "/nologo", "/optimize+", "/platform:x64", "/warnaserror+",
                "/r:System.Web.Extensions.dll", "/r:System.Windows.Forms.dll", "/codepage:65001",
                "/target:winexe", "/out:" + str(output)]
        if test_steam:
            args.append("/define:STEAM_OPTIONS_FIXTURE")
        subprocess.run([*args, *(f"/resource:{tool},{tool.name}" for tool in folder.glob("*.exe")),
                        str(src), str(HERE / "Setup.cs"), str(HERE / "InstallPaths.cs"), str(HERE / "ReleaseFile.cs")],
                       check=True, timeout=45, cwd=folder)
        with (package / output.name).open("xb") as dest:
            dest.write(output.read_bytes())
