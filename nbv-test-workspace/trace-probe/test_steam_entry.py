"""Run Windows PowerShell -File with synthetic paths and no real launcher."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest


ENTRY = Path(__file__).resolve().parents[2] / 'nbv-national-buff/steam-playset.ps1'
MOCKS = r"""
function Get-ItemPropertyValue {
    param($LiteralPath, $Name)
    if ($LiteralPath -cne 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\Steam App 394360' -or
        $Name -cne 'InstallLocation') { throw 'unexpected registry request' }
    return $env:TEST_INSTALL
}
function Start-Process {
    param($FilePath, $WorkingDirectory, $ArgumentList, $WindowStyle, [switch]$PassThru, [switch]$Wait)
    if ($WorkingDirectory -cne $env:TEST_INSTALL -or
        $FilePath -cne (Join-Path $env:TEST_INSTALL 'dowser.exe') -or
        $ArgumentList -cne '--' -or $WindowStyle -cne 'Normal' -or
        -not $PassThru -or -not $Wait) { throw 'wrong launcher or arguments' }
    [IO.File]::AppendAllText($env:TEST_RECORD, 'launcher')
    return [pscustomobject]@{ExitCode=[int]$env:TEST_EXIT}
}
"""
PREVIEW = r"""
[CmdletBinding()]
param([string]$GameRoot, [switch]$Launch, [switch]$RequireCurrentPlayset)
if ($GameRoot -cne $env:TEST_INSTALL -or -not $RequireCurrentPlayset) {
    throw 'unsafe preview options'
}
if (-not $Launch) {
    [IO.File]::AppendAllText($env:TEST_RECORD, 'check')
    return
}
[IO.File]::AppendAllText($env:TEST_RECORD, 'preview')
if ($env:TEST_EXIT -ne '0') { throw 'cannot confirm active playset' }
"""


@unittest.skipUnless(os.name == 'nt', 'Windows PowerShell required')
class TestSteamEntry(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix='nbv steam ')
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.install = self.root / 'Steam & games' / 'Hearts of Iron IV'
        self.install.mkdir(parents=True)
        self.game = self.install / 'hoi4.exe'
        self.launcher = self.install / 'dowser.exe'
        for exe in (self.game, self.launcher):
            exe.write_bytes(b'not executable')
        self.appid = self.install / 'steam_appid.txt'
        self.appid.write_text('394360\n')
        self.settings = self.install / 'launcher-settings.json'
        self.settings.write_text(json.dumps(dict(gameId='hoi4', distPlatform='steam')))
        self.script = self.root / '工具 with spaces' / ENTRY.name
        self.script.parent.mkdir()
        self.script.with_name('preview-playset-sources.ps1').write_text(PREVIEW, encoding='utf-8-sig')
        self.record = self.root / 'calls.txt'

    def run_steam(self, *args, expect='', launcher=False, failure=False):
        script = ENTRY.read_text(encoding='utf-8-sig')
        if launcher:
            self.assertIn('if (Read-NbvLauncherChoice)', script)
            script = script.replace('if (Read-NbvLauncherChoice)', 'if ($true)')
        self.script.write_text(MOCKS + script, encoding='utf-8-sig')
        self.record.write_text('')
        env = dict(os.environ, TEST_INSTALL=str(self.install), TEST_RECORD=str(self.record),
                   TEST_EXIT='1' if failure else '0')
        result = subprocess.run(
            ['powershell.exe', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', self.script, *args],
            cwd=self.install, stdin=subprocess.DEVNULL, capture_output=True, env=env, timeout=20)
        context = (args, result.stdout, result.stderr)
        self.assertEqual(self.record.read_text(), expect, context)
        self.assertEqual(result.returncode == 0, bool(expect) and not failure, context)

    def test_steam_commands_use_strict_preview(self):
        for args in ((self.launcher, '--'), (self.launcher,), (self.game,),
                     (self.game, '-gdpr-compliant'), (self.game, '-nolauncher')):
            with self.subTest(args=args):
                self.run_steam(*args, expect='preview')

    def test_only_fixed_launcher_runs_when_selected(self):
        self.run_steam(self.game, '-gdpr-compliant', launcher=True, expect='launcher')
        self.run_steam(self.launcher, '--', launcher=True, expect='launcher', failure=True)

    def test_no_automatic_fallback_on_failure(self):
        self.run_steam(self.launcher, '--', expect='preview', failure=True)

    def test_check_only_validates_command_and_never_launches(self):
        self.run_steam('-CheckOnly', self.launcher, '--', launcher=True, expect='check')
        self.run_steam('-CheckOnly', self.game, '-debug')
        self.run_steam('-CheckOnly')

    def test_reject_untrusted_install_or_arguments(self):
        alternate = self.root / 'dowser.exe'
        alternate.write_bytes(b'not executable')
        for args in ((), ('%command%',), (alternate,), ('dowser.exe',), (self.game, '-debug'),
                     (self.launcher, '--', '-debug'), (self.launcher, '--other'),
                     (self.install / 'other' / '..' / 'dowser.exe',)):
            with self.subTest(args=args):
                self.run_steam(*args, launcher=True)
        self.appid.write_text('123')
        self.run_steam(self.launcher, '--')
        self.appid.write_text('394360')
        self.settings.write_text('{"gameId":"wrong","distPlatform":"steam"}')
        self.run_steam(self.launcher, '--')


if __name__ == '__main__':
    unittest.main()
