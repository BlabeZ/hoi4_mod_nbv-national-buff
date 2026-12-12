"""Exercise run.ps1 with synthetic files and mocked process commands only."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest


RUNNER = Path(__file__).with_name('run.ps1')
DEFAULT = '%USER_DOCUMENTS%/Paradox Interactive/Hearts of Iron IV'
HARNESS = r"""
$ErrorActionPreference = 'Stop'
function Get-Process {
    if ($env:MODE -eq 'busy') { [pscustomobject]@{ProcessName='Paradox Launcher'} }
}
function Start-Process {
    param($FilePath, $WorkingDirectory, $ArgumentList, $WindowStyle, [switch]$PassThru)
    $cfg = Join-Path $WorkingDirectory 'launcher-settings.json'
    $p = $env:TRACE_PROFILE
    if (([IO.File]::ReadAllText($cfg) | ConvertFrom-Json).gameDataPath -cne $p.Replace('\','/')) {
        throw 'Wrong profile selected'
    }
    if ($env:MODE -like 'play_*') {
        if (($ArgumentList -join ' ') -ne '-nolauncher' -or $WindowStyle -ne 'Normal') { throw 'Bad menu launch' }
    } elseif ($ArgumentList -notcontains '-start_tag=GER' -or $WindowStyle -ne 'Hidden') { throw 'Bad launch' }
    if ($env:MODE -eq 'failed') { throw 'Mock launch failure' }
    if ($env:MODE -eq 'external') { [IO.File]::WriteAllText($cfg, '{"external":true}') }
    if ($env:MODE -eq 'playset') { [IO.File]::WriteAllText($playset, '{"external":true}') }
    [void][IO.Directory]::CreateDirectory((Join-Path $p 'logs'))
    if ($env:MODE -eq 'review') { [IO.File]::WriteAllText((Join-Path $p 'review.done'), 'done') }
    $text = if ($env:MODE -in 'timeout','exit') { 'not yet' } else { 'log [PROBE] done' }
    if ($env:MODE -like 'play_*') {
        if ($env:MODE -notin 'play_no_log','play_exit') {
            [IO.File]::WriteAllText((Join-Path $p 'logs\system.log'), 'HOI4 startup')
        }
    } else { [IO.File]::WriteAllText((Join-Path $p 'logs\game.log'), $text) }
    $game = [pscustomobject]@{ Id=123; Handle=22; StartTime=(Get-Date)
        HasExited=($env:MODE -in 'exit','play_exit'); ExitCode=1; Waits=0 }
    $game | Add-Member ScriptMethod Kill {
        if ($env:MODE -like 'play_*') { throw 'Interactive game was killed' }
        if ($env:MODE -eq 'killfail') { throw 'Mock stop failure' }
        $this.HasExited = $true
    }
    $game | Add-Member ScriptMethod WaitForExit {
        if ($env:MODE -like 'play_*') {
            $cfg = Join-Path $env:GAME_DIR 'launcher-settings.json'
            $bak = Join-Path $env:TRACE_PROFILE 'launcher-settings.original.json'
            if ([IO.File]::ReadAllText($cfg) -cne [IO.File]::ReadAllText($bak)) {
                throw 'Launcher not restored before user play'
            }
            $this.Waits++
            if ($this.Waits -eq 1) {
                Start-Sleep -Milliseconds 1100
                return $false
            }
            if ($env:MODE -eq 'play_external') { [IO.File]::WriteAllText($cfg, '{"external":true}') }
            if ($env:MODE -eq 'play_changed') { [IO.File]::WriteAllText($playset, '{"external":true}') }
            $this.HasExited = $true
            if ($env:MODE -ne 'play_crash') { $this.ExitCode = 0 }
        }
        return $this.HasExited
    }
    return $game
}
$source = [IO.File]::ReadAllText($env:RUNNER)
$source = $source.Replace("[Environment]::GetFolderPath('MyDocuments')", '$env:DOCS')
$code = [scriptblock]::Create($source)
$options = @{ GameRoot=$env:GAME_DIR; Profile=$env:TRACE_PROFILE; TimeoutSeconds=1; DryRun=($env:MODE -in 'dry','play_dry') }
if ($env:MODE -like 'play_*') { $options.Interactive = $true }
if ($env:MODE -eq 'review') { $options.ReviewUI = $true }
elseif ($env:MODE -notlike 'play_*' -or $env:MODE -eq 'play_conflict') { $options.Marker = '[PROBE] done' }
& $code @options
"""


@unittest.skipUnless(os.name == 'nt', 'Windows PowerShell required')
class TestTraceRunner(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.game = self.base / 'Fake Game'
        self.profile = self.base / 'fixture $1'
        self.daily = self.base / 'Paradox Interactive' / 'Hearts of Iron IV'
        for folder in self.game, self.profile, self.daily:
            folder.mkdir(parents=True)
        (self.game / 'hoi4.exe').write_bytes(b'not an executable')
        self.cfg = self.game / 'launcher-settings.json'
        self.original = json.dumps(dict(gameDataPath=DEFAULT)).encode('utf-8-sig')
        self.cfg.write_bytes(self.original)
        for folder in self.daily, self.profile:
            (folder / 'dlc_load.json').write_bytes(b'{"enabled_mods":[]}')

    def invoke(self, mode, expect_success=False):
        env = dict(os.environ, MODE=mode, RUNNER=str(RUNNER.resolve()), GAME_DIR=str(self.game),
                   DOCS=str(self.base), TRACE_PROFILE=str(self.profile))
        result = subprocess.run(['powershell.exe', '-NoProfile', '-NonInteractive', '-Command', HARNESS],
                                capture_output=True, timeout=20, env=env)
        self.assertEqual(result.returncode == 0, expect_success, (result.stdout, result.stderr))
        if mode not in ('external', 'play_external'):
            self.assertEqual(self.cfg.read_bytes(), self.original)
        self.assertFalse(list(self.game.glob('*.tmp')))
        return result

    def test_dry_run_writes_nothing(self):
        before = set(self.profile.iterdir())
        self.invoke('dry', True)
        self.assertEqual(set(self.profile.iterdir()), before)

    def test_review_uses_separate_stop_signal_and_restores_early(self):
        self.invoke('review', True)
        data = json.loads((self.profile / 'result.json').read_bytes())
        self.assertTrue(data['completed'] and data['ui_review'] and data['review_done'])
        self.assertTrue(data['restored_before_exit'] and data['process_stopped'])
        self.assertFalse(data['marker_seen'])

    def test_rejects_unsafe_inputs(self):
        self.invoke('busy')
        self.original = b'{"gameDataPath":"another-session"}'
        self.cfg.write_bytes(self.original)
        self.invoke('other')
        self.original = json.dumps(dict(gameDataPath=DEFAULT)).encode()
        self.cfg.write_bytes(self.original)
        (self.profile / 'logs').mkdir()
        log = self.profile / 'logs/game.log'
        log.write_bytes(b'[PROBE] done')
        self.invoke('stale')
        self.assertEqual(log.read_bytes(), b'[PROBE] done')
        self.assertFalse((self.profile / 'launcher-settings.original.json').exists())
        self.profile = self.daily
        self.invoke('daily')
        self.assertFalse((self.profile / 'launcher-settings.original.json').exists())

    def test_success_and_reuse(self):
        self.invoke('success', True)
        path = self.profile / 'result.json'
        before = path.read_bytes()
        data = json.loads(before)
        self.assertTrue(data['completed'] and data['marker_seen'] and data['process_stopped'])
        self.assertEqual(self.original, (self.profile / 'launcher-settings.original.json').read_bytes())
        self.invoke('reuse')
        self.assertEqual(path.read_bytes(), before)

    def test_interactive_guards_and_early_restore(self):
        self.invoke('play_missing_settings')
        (self.profile / 'settings.txt').write_text('autosave="NEVER"\n')
        self.invoke('play_conflict')
        self.invoke('play_dry', True)
        self.assertFalse((self.profile / 'launcher-settings.original.json').exists())
        (self.profile / 'mod').mkdir()
        for name in ['nbx_sample', 'nbv_trace_overhaul', 'nbv_trace_patch']:
            entry = f'mod/{name}.mod'
            (self.profile / entry).write_text('name="Test"')
            (self.profile / 'dlc_load.json').write_text(json.dumps(dict(enabled_mods=[entry])))
            if name != 'nbv_trace_patch':
                self.invoke('play_unsafe')
        self.invoke('play_normal', True)
        data = json.loads((self.profile / 'result.json').read_bytes())
        self.assertTrue(data['completed'] and data['restored_before_exit'] and data['interactive'])
        self.assertFalse(data['marker_seen'])
        self.assertEqual(data['startup_log'], 'system.log')
        self.assertEqual(data['exit_code'], 0)
        self.profile = self.daily
        (self.daily / 'settings.txt').write_text('dummy')
        self.invoke('play_daily')
        self.assertFalse((self.daily / 'launcher-settings.original.json').exists())

    def test_interactive_errors_never_kill_game_or_overwrite_external_changes(self):
        for mode, message in [('play_no_log', 'No isolated startup log'), ('play_exit', 'before isolated startup'),
                              ('play_crash', 'Game exited with code'), ('play_external', 'Unexpected launcher'),
                              ('play_changed', 'Daily playset changed')]:
            with self.subTest(mode=mode):
                self.profile = self.base / mode
                self.profile.mkdir()
                (self.profile / 'dlc_load.json').write_bytes(b'{"enabled_mods":[]}')
                (self.profile / 'settings.txt').write_text('autosave="NEVER"\n')
                self.cfg.write_bytes(self.original)
                self.invoke(mode)
                data = json.loads((self.profile / 'result.json').read_bytes())
                self.assertFalse(data['completed'])
                self.assertNotIn('Interactive game was killed', data['failure'])
                self.assertIn(message, data['failure'])
                self.assertEqual(data['launcher_restored'], mode != 'play_external')
                self.assertEqual(data['user_playset_unchanged'], mode != 'play_changed')
                if mode == 'play_external':
                    self.assertEqual(self.cfg.read_bytes(), b'{"external":true}')

    def test_failures(self):
        for mode, message in [('timeout', 'Timeout'), ('exit', 'exited before'), ('failed', 'Mock launch failure'),
                              ('killfail', 'Mock stop failure'), ('external', 'Unexpected launcher'),
                              ('playset', 'Daily playset changed')]:
            with self.subTest(mode=mode):
                self.profile = self.base / mode
                self.profile.mkdir()
                (self.profile / 'dlc_load.json').write_bytes(b'{"enabled_mods":[]}')
                self.cfg.write_bytes(self.original)
                result = self.invoke(mode)
                data = json.loads((self.profile / 'result.json').read_bytes())
                self.assertFalse(data['completed'])
                self.assertIn(message, data['failure'], (result.stdout, result.stderr))
                self.assertEqual(data['launcher_restored'], mode != 'external')
                self.assertEqual(data['user_playset_unchanged'], mode != 'playset')
                if mode == 'external':
                    self.assertEqual(self.cfg.read_bytes(), b'{"external":true}')


if __name__ == '__main__':
    unittest.main()
