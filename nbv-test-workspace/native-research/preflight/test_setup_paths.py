"""Offline setup tests. Only the test assembly can receive --install here."""
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
CSC = Path(os.environ.get("WINDIR", "C:/Windows")) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
STUB = r"""
using System;
using System.IO;
class FakeRecovery {
    public static int Main(string[] args) {
        try {
            string[] paths = { InstallPaths.Game, InstallPaths.Local, InstallPaths.Profile,
                               InstallPaths.Config, InstallPaths.Download, InstallPaths.Manifest };
            string root = InstallPaths.SteamRoot(InstallPaths.Config);
            if (!File.Exists(Path.Combine(root, "nbv-steam.fixture"))) return 3;
            if (args.Length == 1 && args[0] == "--paths") {
                Console.OutputEncoding = InstallPaths.Utf8;
                foreach (var path in paths) Console.WriteLine(path);
                return 0;
            }
            if (args.Length != 1 || args[0] != "--install" ||
                Environment.CurrentDirectory != InstallPaths.Local) return 4;
            if (File.Exists(Path.Combine(root, "reject"))) {
                Console.Error.WriteLine("fixture-installer-refused");
                return 5;
            }
            return 0;
        } catch (Exception e) { Console.Error.WriteLine(e.Message); return 2; }
    }
}
"""


@unittest.skipUnless(CSC.is_file(), "Requires the Windows .NET Framework compiler")
class SetupPaths(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        output = tempfile.TemporaryDirectory(prefix="nbv-setup-build-")
        cls.addClassCleanup(output.cleanup)
        root = Path(output.name).resolve()
        cls.image = b"inert integrated program"
        cls.manifest = json.dumps({"sha256": {"game/hoi4.exe": sha256(cls.image).hexdigest()}}).encode()
        cls.body = json.dumps(dict(format=5, app=394360, game="1.20.2.1", build=27391996,
            revision="f"*40, edition="single-player-ae", manifest=sha256(cls.manifest).hexdigest(),
            input=sha256(b"inert test fixture").hexdigest(), output=sha256(cls.image).hexdigest())).encode()
        cls.packet = b"NBV5 " + sha256(cls.body).hexdigest().encode() + b"\n" + cls.body
        (root / "SetupPins.cs").write_text(
            "internal static class SetupPins {\n"
            f'internal const string Packet = "{sha256(cls.packet).hexdigest()}";\n'
            f'internal const string Manifest = "{sha256(cls.manifest).hexdigest()}";\n'
            "}\n", "ascii")
        (root / "FakeRecovery.cs").write_text(STUB, "ascii")
        common = [CSC, "/nologo", "/warnaserror+", "/platform:x64", "/codepage:65001",
                  "/r:System.Web.Extensions.dll"]
        subprocess.run([*common, "/out:NBVRecovery.exe", HERE / "InstallPaths.cs",
                        "FakeRecovery.cs"], cwd=root, timeout=30, check=True)
        cls.tools = {"Entry.exe": b"unexecutable fixture", "NBVUpdate.exe": b"update fixture",
                     "NBVRecovery.exe": (root / "NBVRecovery.exe").read_bytes()}
        for name, data in cls.tools.items():
            if name != "NBVRecovery.exe":
                (root / name).write_bytes(data)
        for target, flags in (("compile-only.exe", ["/target:winexe"]),
                              ("NBVSetup.exe", ["/define:STEAM_OPTIONS_FIXTURE"])):
            subprocess.run([*common, *flags, "/out:" + target, "/r:System.Windows.Forms.dll",
                            *[f"/resource:{name},{name}" for name in cls.tools],
                            HERE / "Setup.cs", HERE / "InstallPaths.cs", HERE / "ReleaseFile.cs", "SetupPins.cs"],
                           cwd=root, check=True, timeout=30)
        cls.setup_bytes = (root / "NBVSetup.exe").read_bytes()

    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="nbv-setup-")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.marker = self.root / "nbv-steam.fixture"
        self.marker.touch()
        self.apps = self.root / "Library/steamapps"
        self.game = self.apps / "common/Hearts of Iron IV"
        self.acf = self.apps / "appmanifest_394360.acf"
        self.source = self.apps / "workshop/content/394360/999"
        self.settings = self.game / "launcher-settings.json"
        self.profile = self.root / "个人 文档/游戏资料"
        self.local = self.profile / "NBV"
        self.config = self.root / "userdata/123/config/localconfig.vdf"
        self.setup = self.source / "NBVSetup.exe"
        self.download = self.source / "update.nbv"
        self.recovery = self.local / "NBVRecovery.exe"
        for directory in (self.game, self.profile, self.config.parent, self.source):
            directory.mkdir(parents=True)
        for path in (self.config, self.acf, self.game / "hoi4.exe", self.game / "dowser.exe",
                     self.profile / "dlc_load.json"):
            path.write_bytes(b"inert test fixture")
        self.acf.write_text('"appid" "394360"\n"buildid" "27391996"\n"StateFlags" "4"\n"TargetBuildID" "0"\n')
        (self.game / "hoi4_rev.txt").write_text("f" * 40, "ascii")
        (self.source / "game").mkdir()
        (self.source / "game/hoi4.exe").write_bytes(self.image)
        (self.source / "nbv-release.json").write_bytes(self.body)
        self.setup.write_bytes(self.setup_bytes)
        self.download.write_bytes(self.packet)
        (self.source / "manifest.json").write_bytes(self.manifest)
        self.settings.write_text(json.dumps(dict(gameId="hoi4", exePath="./hoi4.exe", rawVersion="1.20.2.1",
                                                 gameDataPath=str(self.profile))), "utf-8")

    def invoke(self, *args, error=None, exe=None):
        proc = subprocess.run([exe or self.setup, *args], cwd=self.root, timeout=15, capture_output=True)
        message = (proc.stdout + proc.stderr).decode("utf-8", "replace")
        self.assertEqual(proc.returncode, 2 if error is not None else 0, message)
        if error:
            self.assertIn(error, message)
        return message

    def test_install_exact_payload_no_second_install_and_offline_record(self):
        self.invoke("--install", self.game, self.config)
        for name, data in self.tools.items():
            self.assertEqual((self.local / name).read_bytes(), data)
        self.assertEqual(self.config.read_bytes(), b"inert test fixture")
        self.assertEqual((self.game / "hoi4.exe").read_bytes(), b"inert test fixture")
        self.invoke("--install", self.game, self.config, error="destination-exists")
        self.game.rename(self.game.with_name("gone"))
        self.source.rename(self.source.with_name("gone"))
        self.acf.unlink()
        self.config.unlink()
        self.assertEqual(self.invoke("--paths", exe=self.recovery).splitlines(),
                         list(map(str, (self.game, self.local, self.profile,
                                        self.config, self.download, self.acf))))
        record = self.local / "install.json"
        record.write_bytes(record.read_bytes().replace(b"{", b'{"game":"duplicate",', 1))
        self.invoke("--paths", exe=self.recovery, error="invalid-install-record")

    def test_auto_workshop_game_and_explicit_account(self):
        self.invoke("--check")
        second = self.root / "userdata/234/config/localconfig.vdf"
        second.parent.mkdir(parents=True)
        second.write_bytes(b"other account")
        self.invoke("--check", error="ambiguous-steam-account")
        self.invoke("--check", self.game, self.config)
        self.assertFalse(self.local.exists())
        self.invoke("--install", self.game, self.config)
        self.assertEqual(second.read_bytes(), b"other account")

    def test_documents_and_default_library(self):
        docs = self.root / "Documents/Paradox Interactive/Hearts of Iron IV"
        docs.mkdir(parents=True)
        (docs / "dlc_load.json").write_bytes(b"dummy")
        self.settings.write_text(json.dumps(dict(gameId="hoi4", exePath="./hoi4.exe", rawVersion="1.20.2.1",
                                                 gameDataPath="%USER_DOCUMENTS%/Paradox Interactive/Hearts of Iron IV")))
        self.source.rename(self.root / "downloads")
        self.apps.rename(self.root / "steamapps")
        self.invoke("--check", exe=self.root / "downloads/NBVSetup.exe")
        self.assertFalse((docs / "NBV").exists())

    def test_alternate_launch_entry_is_not_a_duplicate_root_property(self):
        settings = json.loads(self.settings.read_text())
        settings["alternativeExecutables"] = [
            dict(exePath="./hoi4.exe", exeArgs=["-debug_mode"],
                 label={"en": 'Debug "}" launch'}, gameDataPath="../ignore")]
        value = json.dumps(settings)
        self.settings.write_text(value)
        self.invoke("--check")
        # The same key at root level, even escaped, is unsafe to accept.
        for duplicate, message in ((r'"exe\u0050ath"', "ambiguous-launcher-settings"),
                                   ('"EXEPATH"', "ambiguous-launcher-settings"),
                                   ("'exePath'", "wrong-launcher-settings"),
                                   ("exePath", "wrong-launcher-settings")):
            with self.subTest(duplicate=duplicate):
                self.settings.write_text(value.replace("{", "{" + duplicate + ':"bad",', 1))
                self.invoke("--check", error=message)
        self.assertFalse(self.local.exists())

    def test_no_writes_when_processes_active_or_fixture_missing(self):
        for name in ("steam.running", "game.running", "launcher.running"):
            marker = self.root / name
            marker.touch()
            self.invoke("--install", self.game, self.config, error="setup-busy")
            self.assertFalse(self.local.exists())
            marker.unlink()
        self.marker.unlink()
        self.invoke("--install", self.game, self.config, error="missing-fixture")
        self.assertFalse(self.local.exists())

    def test_changed_packet_manifest_profile_and_ambiguous_settings(self):
        for path in (self.source / "manifest.json", self.download):
            data = path.read_bytes()
            path.write_bytes(data + b"!")
            self.invoke("--install", self.game, self.config, error="setup-file-mismatch")
            path.write_bytes(data)
        value = self.settings.read_text()
        self.settings.write_text(value.replace("{", '{"gameDataPath":"duplicate",', 1))
        self.invoke("--install", self.game, self.config, error="ambiguous-launcher-settings")
        self.settings.write_text(json.dumps(dict(gameId="hoi4", exePath="./hoi4.exe", rawVersion="1.20.2.1",
                                                 gameDataPath="../profile")))
        self.invoke("--install", self.game, self.config, error="invalid-install-path")
        self.assertFalse(self.local.exists())

    def test_failed_registration_keeps_tools_and_diagnostics(self):
        (self.root / "reject").touch()
        self.invoke("--install", self.game, self.config, error="fixture-installer-refused")
        for name, data in self.tools.items():
            self.assertEqual((self.local / name).read_bytes(), data)
        self.assertIn(b"fixture-installer-refused", (self.local / "setup-error.txt").read_bytes())


if __name__ == "__main__":
    unittest.main()
