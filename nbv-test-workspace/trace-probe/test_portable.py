"""Exercise an extracted portable build against synthetic game data in a temporary folder."""
from contextlib import closing
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

import portable


class PortableTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = TemporaryDirectory(prefix="NBV portable ")
        cls.addClassCleanup(tmp.cleanup)
        cls.root = Path(tmp.name).resolve()
        cls.archive = cls.root / portable.NAME
        cls.report = portable.build(cls.archive)

    def setUp(self):
        self.folder = self.root / self._testMethodName
        self.folder.mkdir()
        self.install = self.folder / "工具 & 测试"
        with ZipFile(self.archive) as archive:
            archive.extractall(self.install)
        self.game = self.folder / "dummy game"
        self.user = self.folder / "dummy profile"
        self.user.mkdir()
        self.ideas = self.game / "common/ideas"
        self.ideas.mkdir(parents=True)
        (self.ideas / "example.txt").write_text(
            "ideas={country={sample={modifier={stability_factor=0.04}}}}", encoding="utf-8")
        (self.game / "launcher-settings.json").write_text(json.dumps(dict(
            gameId="hoi4", distPlatform="steam", rawVersion="1.20.2.0")), encoding="utf-8")
        (self.user / "dlc_load.json").write_text('{"enabled_mods":[]}', encoding="utf-8")
        self.env = dict(os.environ, PYTHONPATH="", PYTHONDONTWRITEBYTECODE="1")

    def run_command(self, *args, ok=True):
        result = subprocess.run(args, cwd=self.folder, env=self.env, capture_output=True,
                                stdin=subprocess.DEVNULL, timeout=60)
        self.assertEqual(result.returncode == 0, ok, (result.stdout, result.stderr))
        return result.stdout.decode("utf-8", errors="replace")

    def test_archive_is_minimal_reproducible_and_contains_no_generated_run(self):
        repeat = self.folder / "again.zip"
        self.assertEqual(portable.build(repeat), self.report)
        with self.assertRaises(FileExistsError):
            portable.build(repeat)
        with ZipFile(repeat) as archive:
            names = archive.namelist()
            self.assertEqual(sum(n.endswith(".dds") for n in names), 343)
            self.assertIn("truck gaming", archive.read("README.md").decode("utf8"))
            for name in names:
                self.assertFalse(name.endswith((".log", ".exe", ".mod", ".sqlite", ".hoi4", ".yml")))
                self.assertNotRegex(name, r"(^|/)(runs|patch|profile|events|history|save games)/")
                if not name.endswith(".dds"):
                    self.assertNotIn(str(self.root).encode(), archive.read(name))
                if name.endswith(".json"):
                    self.assertNotRegex(archive.read(name).decode("utf8"), r"[A-Za-z]:[\\/]")
        with ZipFile(repeat, "a") as archive:
            archive.writestr("profile/logs/game.log", "unapproved")
        with self.assertRaises(ValueError):
            portable.verify(repeat)

    def test_extracted_cli_builds_and_verifies_without_repository(self):
        out = self.folder / "trial"
        command = [sys.executable, "-B", "-X", "utf8",
                   self.install / portable.MOD / "tools/preview_trace.py",
                   "--game-root", self.game, "--user-dir", self.user, "--json", "--fresh"]
        result = json.loads(self.run_command(*command, "--output", out))
        self.assertTrue(result["verified"])
        self.assertEqual(result["sources"], 1)
        self.assertTrue(json.loads(self.run_command(*command, "--verify", out))["verified"])
        self.assertFalse((out / "profile/logs").exists())
        self.assertFalse((self.install / portable.PROBE / "runs").exists())

    @unittest.skipUnless(shutil.which("powershell.exe"), "Windows PowerShell required")
    def test_steam_option_and_check_only_use_the_extracted_scripts(self):
        ps = ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File"]
        entry = self.install / "NBV.ps1"
        option = self.run_command(*ps, entry, "-Mode", "Option").strip()
        expected = self.install / portable.MOD / "steam-playset.ps1"
        self.assertEqual(option, f'powershell.exe -NoProfile -ExecutionPolicy Bypass -File "{expected}" %command%')
        for name in ("hoi4.exe", "dowser.exe"):
            (self.game / name).write_bytes(b"not executable")
        (self.game / "steam_appid.txt").write_text("394360", encoding="utf-8")
        with closing(sqlite3.connect(self.user / "launcher-v2.sqlite")) as conn:
            conn.executescript("""
                CREATE TABLE playsets (id, isActive, isRemoved, hasNotApprovedChanges, offDisk, loadOrder);
                CREATE TABLE playsets_mods (playsetId, modId, enabled, position);
                CREATE TABLE mods (id, gameRegistryId, status);
                CREATE TABLE playsets_dlcs (playsetId, dlcId, enabled);
                INSERT INTO playsets VALUES ('one',1,0,0,0,'custom');
            """)
        # Only substitute registry lookup and the location of the player's Documents folder.
        # Neither runtime entry point nor the archive is patched.
        script = self.folder / "mock.ps1"
        script.write_text(r"""
$ErrorActionPreference = 'Stop'
function Get-ItemPropertyValue {
    param($LiteralPath, $Name)
    if ($Name -ne 'InstallLocation' -or $LiteralPath -notlike '*Steam App 394360') {
        throw 'Unexpected registry request'
    }
    return $env:TEST_GAME
}
function Start-Process { throw 'CheckOnly must not start anything' }
function python.exe {
    $command = @($args)
    $i = [Array]::IndexOf($command, '--user-dir')
    if ($i -lt 0 -or $command -notcontains '--require-current-playset' -or $command -contains '--fresh') {
        throw 'Expected strict prepare-only request'
    }
    $command[$i+1] = $env:TEST_PROFILE
    & $env:TEST_PYTHON @command
    if ($LASTEXITCODE -ne 0) { throw 'Preview failed' }
}
& $env:TEST_ENTRY -Mode CheckOnly
""", encoding="utf-8-sig")
        self.env.update(TEST_GAME=str(self.game), TEST_PROFILE=str(self.user),
                        TEST_ENTRY=str(entry), TEST_PYTHON=sys.executable)
        self.run_command(*ps, script)
        trial, = (self.install / portable.PROBE / "runs").glob("play-*")
        self.assertTrue((trial / "patch/nbv-trace-manifest.json").is_file())
        self.assertFalse((trial / "profile/logs").exists())


if __name__ == "__main__":
    unittest.main()
