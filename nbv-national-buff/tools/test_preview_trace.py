"""Prepare playable profiles only in synthetic fixtures. Never start the game."""
import json
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
import unittest

import preview_trace as preview
from trace_playset import _descriptor


def put(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding='utf-8')
    return path


class PreviewTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory(prefix='nbv-preview-')
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.user = self.root / 'daily'
        self.game = self.root / 'game'
        self.out = self.root / '试玩 1'
        put(self.game / 'common/ideas/example.txt',
            'ideas = { country = { example = { modifier = { stability_factor = 0.04 } } } }')
        put(self.game / 'launcher-settings.json', '{"rawVersion":"1.20.2.0"}')
        put(self.user / 'save games/important.hoi4', 'never copy this')
        put(self.user / 'settings.txt', 'fullScreen=yes')
        self.workshop = self.root / 'workshop' / '100'
        self.law = put(self.workshop / 'common/ideas/bills.txt',
                       'ideas = { parliament = { bill = { modifier = { stability_factor = 0.07 } } } }')
        put(self.workshop / 'gfx/do-not-copy.dds', 'artwork')
        put(self.user / 'mod/ugc_100.mod', f'name="模拟 MOD"\nremote_file_id="100"\npath="{self.workshop.as_posix()}"\n')
        put(self.user / 'mod/local.mod', 'name="Local"\npath="mod/local" # comment\n')
        put(self.user / 'mod/local/descriptor.mod', 'name="Local"')
        put(self.user / 'mod/old.mod', 'name="previous"\npath="mod/old"')
        put(self.user / 'mod/old/nbv-trace-manifest.json', '{}')
        put(self.user / 'mod/nbv.mod', 'name="Viewer"\npath="mod/nbv"\nremote_file_id="3826858105"\n')
        put(self.user / 'mod/nbv/descriptor.mod', 'name="Viewer"')
        self.enabled = ['mod/old.mod', 'mod/ugc_100.mod', 'mod/local.mod', 'mod/nbv.mod']
        self.playset = self.user / 'dlc_load.json'
        put(self.playset, json.dumps(dict(enabled_mods=self.enabled, disabled_dlcs=['sample'])))

    def build(self):
        return preview.prepare(self.game, self.user, self.out, ('stability_factor',), 1, ('bill',))

    def verify(self):
        return preview.verify(self.game, self.user, self.out, fresh=True)

    def test_fresh_local_run_is_separate_and_preserves_order(self):
        def snapshot(root):
            return {p: p.read_bytes() for p in root.rglob('*') if p.is_file()}

        before = [snapshot(p) for p in (self.game, self.user, self.workshop)]
        result = self.build()
        self.assertEqual([r['source_id'] for r in result['rows']], ['bill'])
        self.assertEqual(self.verify()['rows'], result['rows'])
        self.assertEqual(before, [snapshot(p) for p in (self.game, self.user, self.workshop)])
        profile = self.out / 'profile'
        active = json.loads((profile / 'dlc_load.json').read_text(encoding='utf-8'))
        self.assertEqual(active['enabled_mods'], self.enabled[1:] + [preview.PATCH])
        self.assertEqual(active['disabled_dlcs'], ['sample'])
        for name in active['enabled_mods']:
            self.assertTrue(Path(_descriptor(profile / name)['path']).is_absolute())
        self.assertEqual(Path(_descriptor(profile / preview.PATCH)['path']), self.out / 'patch')
        self.assertEqual((profile / 'mod/ugc_100.mod').read_bytes(), (self.user / 'mod/ugc_100.mod').read_bytes())
        settings = (profile / 'settings.txt').read_text()
        for flag in ('l_simp_chinese', 'fullScreen=no', 'autosave_tocloud=no', 'save_career_to_cloud=no'):
            self.assertIn(flag, settings)
        for pattern in ('*.hoi4', '*.dds', 'events', 'on_actions', 'old.mod'):
            self.assertFalse(list(self.out.rglob(pattern)))

    def test_verify_catches_changed_source_patch_and_registration(self):
        self.build()
        for path in [self.law, self.out / 'patch/descriptor.mod', self.out / 'profile/mod/local.mod',
                     self.out / 'patch/nbv-trace-manifest.json', self.user / 'mod/nbv.mod']:
            with self.subTest(path=path):
                original = path.read_bytes()
                path.write_bytes(original + b'\n')
                with self.assertRaises(ValueError):
                    self.verify()
                path.write_bytes(original)

    def test_cannot_reuse_profile_or_write_to_inputs(self):
        self.build()
        put(self.out / 'profile/save games/user.hoi4', 'save')
        with self.assertRaisesRegex(ValueError, '全新'):
            self.verify()
        with self.assertRaises(FileExistsError):
            self.build()
        for path in (self.game, self.user, self.workshop):
            self.out = path / 'new'
            with self.assertRaises(ValueError):
                self.build()
            self.assertFalse(self.out.exists())

    def test_bad_source_or_test_addon_leaves_no_profile(self):
        for name in ('../escape.mod', 'mod/nbx_sample.mod', 'mod/nbv_trace_overhaul.mod'):
            put(self.playset, json.dumps(dict(enabled_mods=[name])))
            with self.assertRaises(ValueError):
                self.build()
        put(self.playset, json.dumps(dict(enabled_mods=self.enabled)))
        with self.assertRaises(ValueError):
            preview.prepare(self.game, self.user, self.out, keys=('not_registered',))
        self.assertFalse(self.out.exists())

    @unittest.skipUnless(shutil.which('powershell.exe') and shutil.which('python.exe'), 'Windows only')
    def test_windows_entry_prepares_and_verifies_without_a_game_executable(self):
        script = Path(__file__).resolve().parents[1] / 'preview-playset-sources.ps1'
        base = ['powershell.exe', '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass',
                '-File', str(script), '-GameRoot', str(self.game), '-UserDir', str(self.user)]
        for args in (['-Keys', 'stability_factor', '-Focus', 'bill', '-Limit', '1', '-Output', str(self.out)],
                     ['-Verify', str(self.out)]):
            result = subprocess.run(base + args, capture_output=True, timeout=60)
            self.assertEqual(result.returncode, 0, (result.stdout, result.stderr))
        self.assertEqual(len(self.verify()['rows']), 1)


if __name__ == '__main__':
    unittest.main()
