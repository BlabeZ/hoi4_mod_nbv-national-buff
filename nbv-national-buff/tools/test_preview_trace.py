"""Prepare playable profiles only in synthetic fixtures. Never start the game."""
import json
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import preview_trace as preview
from trace_playset import _descriptor


def put(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding='utf-8')
    return path


class PreviewTests(unittest.TestCase):
    def test_country_pref_invalidates_cache_without_rewriting_playset(self):
        before = self.playset.read_bytes()
        def generate(name, tag):
            return preview.prepare(self.game, self.user, self.root/name, country=tag)['reused']
        self.assertFalse(generate('fresh', 'SOV'))
        self.assertTrue(generate('reuse', 'sov'))
        self.assertFalse(generate('other-country', 'GER'))
        self.assertEqual(before, self.playset.read_bytes())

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

    def test_steam_requires_active_playset_before_and_after_generation(self):
        args = ['preview_trace', '--game-root', str(self.game), '--user-dir', str(self.user),
                '--output', str(self.out), '--require-current-playset']
        with patch('sys.argv', args), patch.object(preview.patcher, 'build') as build:
            with self.assertRaisesRegex(ValueError, '未能核实'):
                preview.main()
            build.assert_not_called()
        with patch('sys.argv', args), patch.object(preview, 'prepare') as prepare:
            prepare.return_value = dict(reused=False, playset_source='export')
            with self.assertRaisesRegex(ValueError, '未能核实'):
                preview.main()
            prepare.assert_called_once()
        self.assertFalse(self.out.exists())

    @patch('trace_view.window', new=lambda layout, **options: {})
    def test_strict_launch_preflight_keeps_independent_start_and_end_checks(self):
        config = json.loads(self.playset.read_text('utf-8'))
        args = ['preview_trace', '--game-root', str(self.game), '--user-dir', str(self.user),
                '--output', str(self.out), '--require-current-playset', '--fresh', '--json']
        with patch('sys.argv', args), patch('builtins.print'), \
                patch.object(preview, 'current_playset', return_value=(config, 'matched')) as launcher, \
                patch.object(preview.patcher, 'scan_playset', wraps=preview.patcher.scan_playset) as scan:
            preview.main()
            # Prepare and final verification each read the launcher before and after.
            self.assertEqual(launcher.call_count, 4)
            self.assertEqual(scan.call_count, 3)
        args[args.index('--output')] = '--verify'
        with patch('sys.argv', args), patch.object(preview, 'current_playset', side_effect=[
                (config, 'matched'), (config, 'fallback')]) as launcher:
            with self.assertRaisesRegex(ValueError, '复核期间'):
                preview.main()
            self.assertEqual(launcher.call_count, 2)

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
        self.assertEqual(active['enabled_mods'], ['mod/ugc_100.mod', 'mod/local.mod', preview.PATCH])
        self.assertEqual(active['disabled_dlcs'], ['sample'])
        for name in active['enabled_mods']:
            self.assertTrue(Path(_descriptor(profile / name)['path']).is_absolute())
        self.assertEqual(Path(_descriptor(profile / preview.PATCH)['path']), self.out / 'patch')
        self.assertEqual((profile / 'mod/ugc_100.mod').read_bytes(), (self.user / 'mod/ugc_100.mod').read_bytes())
        settings = (profile / 'settings.txt').read_text()
        for flag in ('l_simp_chinese', 'fullScreen=no', 'autosave_tocloud=no', 'save_career_to_cloud=no'):
            self.assertIn(flag, settings)
        for pattern in ('*.hoi4', 'do-not-copy.dds', 'events', 'on_actions', 'old.mod', 'nbv.mod'):
            self.assertFalse(list(self.out.rglob(pattern)))

    def test_only_the_standalone_viewer_and_project_icons_are_included(self):
        self.build()
        patch = self.out / 'patch'
        project = Path(__file__).resolve().parents[1]
        self.assertEqual([p.name for p in (patch / 'interface').glob('*.gui')], ['nbv.gui'])
        for filename in ('nbv.gui', 'nbv.gfx', 'nbv_modifier_icons.gfx'):
            rel = Path('interface') / filename
            self.assertEqual((patch / rel).read_bytes(), (project / rel).read_bytes(), rel)
        icons = {p.relative_to(project) for p in (project / 'gfx/nbv_modifier_icons').glob('*.dds')}
        self.assertTrue(icons)
        self.assertEqual({p.relative_to(patch) for p in patch.rglob('*.dds')}, icons)
        for rel in icons:
            self.assertEqual((patch / rel).read_bytes(), (project / rel).read_bytes(), rel)

    def test_renamed_and_local_viewers_are_not_copied_or_required(self):
        put(self.user / 'mod/installed.mod', 'name="Other title"\npath="mod/installed"')
        put(self.user / 'mod/installed/descriptor.mod', 'remote_file_id="3826858105"')
        put(self.user / 'mod/local_viewer.mod', 'name="Viewer renamed"\npath="mod/local_viewer"')
        put(self.user / 'mod/local_viewer/common/scripted_guis/nbv_scripted_gui.txt', 'viewer')
        enabled = ['mod/installed.mod', *self.enabled, 'mod/local_viewer.mod']
        put(self.playset, json.dumps(dict(enabled_mods=enabled, disabled_dlcs=['sample'])))
        self.build()
        self.assertEqual({p.name for p in (self.out / 'profile/mod').iterdir()},
                         {'ugc_100.mod', 'local.mod', 'nbv_trace_patch.mod'})
        put(self.playset, json.dumps(dict(enabled_mods=self.enabled[1:3], disabled_dlcs=['sample'])))
        self.verify()
        self.out = self.user / 'mod/installed/new'
        put(self.playset, json.dumps(dict(enabled_mods=enabled)))
        with self.assertRaises(ValueError):
            self.build()
        self.assertFalse(self.out.exists())

    def test_verify_catches_changed_source_patch_and_registration(self):
        self.build()
        for path in [self.law, self.out / 'patch/descriptor.mod', self.out / 'profile/mod/local.mod',
                     self.out / 'patch/nbv-trace-manifest.json', self.user / 'mod/ugc_100.mod']:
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

    def test_custom_input_still_protects_daily_documents_before_any_write(self):
        relocated = self.root / 'redirected'
        home = self.root / 'home'
        with patch.object(preview.patcher, '_system_documents', return_value=relocated), \
                patch.object(Path, 'home', return_value=home):
            for documents in (relocated, home / 'Documents'):
                with self.subTest(documents=documents):
                    self.out = documents / 'Paradox Interactive/Hearts of Iron IV/mod/new'
                    with self.assertRaisesRegex(ValueError, '用户资料'):
                        self.build()
                    self.assertFalse(documents.exists())
            preview.patcher.guard_destination(self.root / 'preview', self.game, self.user,
                                              dict(mods=[], excluded=[]))

    def test_bad_source_or_test_addon_leaves_no_profile(self):
        for name in ('../escape.mod', 'mod/nbx_sample.mod', 'mod/nbv_trace_overhaul.mod'):
            put(self.playset, json.dumps(dict(enabled_mods=[name])))
            with self.assertRaises(ValueError):
                self.build()
        put(self.playset, json.dumps(dict(enabled_mods=self.enabled)))
        with self.assertRaises(ValueError):
            preview.prepare(self.game, self.user, self.out, keys=('not_registered',))
        self.assertFalse(self.out.exists())

    def test_cache_hit_skips_generation_and_only_copies_verified_patch(self):
        original = self.build()
        self.assertFalse(original['reused'])
        old = self.out
        put(old / 'profile/save games/old.hoi4', 'old campaign')
        put(old / 'profile/logs/game.log', 'old log')
        put(old / 'profile/mod/nbx_sample.mod', 'old test')
        put(old / 'profile/settings.txt', 'old settings')
        self.out = self.root / '新试玩'
        with patch.object(preview.patcher, 'build', side_effect=AssertionError('unexpected rebuild')):
            new = self.build()
        self.assertTrue(new['reused'])
        self.assertEqual(new['files'], original['files'])
        self.assertEqual(_descriptor(self.out / 'profile' / preview.PATCH)['path'],
                         (self.out / 'patch').as_posix())
        put(old / 'patch/descriptor.mod', 'old patch changed later')
        self.verify()  # no hardlinks, saves, old settings, logs or test mods

    # These loops vary one input at a time. The full icon payload is already
    # exercised on both build and reuse paths above.
    @patch('trace_view.window', new=lambda layout, **options: {})
    def test_cache_invalidation_rebuilds_after_inputs_or_patch_change(self):
        self.build()
        for key, change in [
            ('order', lambda: put(self.playset, json.dumps(dict(
                enabled_mods=self.enabled[::-1], disabled_dlcs=['sample'])))),
            ('version', lambda: put(self.game / 'launcher-settings.json', '{"rawVersion":"1.20.3.0"}')),
            ('build', lambda: put(self.game / 'launcher-settings.json',
                                  '{"rawVersion":"1.20.3.0","version":"v1.20.3.0.1 (1111)"}')),
            ('hotfix', lambda: put(self.game / 'launcher-settings.json',
                                   '{"rawVersion":"1.20.3.0","version":"v1.20.3.0.1 (2222)"}')),
            ('source', lambda: put(self.law, self.law.read_text() + '\n# changed')),
            ('patch', lambda: put(self.out / 'patch/events/unwanted.txt', 'must never be copied')),
            ('manifest', lambda: put(self.out / 'patch/nbv-trace-manifest.json', '{}')),
            ('pointer', lambda: put(self.root / preview.LAST_RUN, 'broken')),
        ]:
            with self.subTest(key=key):
                change()
                self.out = self.root / key
                self.assertFalse(self.build()['reused'])
                self.assertFalse((self.out / 'patch/events').exists())

    @patch('trace_view.window', new=lambda layout, **options: {})
    def test_build_options_and_forced_rebuild(self):
        def generate(name, **kwargs):
            return preview.prepare(self.game, self.user, self.root / name, **kwargs)

        initial = generate('default')
        self.assertEqual(initial['limit'], preview.patcher.DEFAULT_LIMIT)
        self.assertFalse(initial['all_metrics'])
        self.assertTrue(generate('same')['reused'])
        self.assertFalse(generate('forced', rebuild=True)['reused'])
        full = generate('full', all_metrics=True)
        self.assertFalse(full['reused'])
        self.assertTrue(full['all_metrics'])
        self.assertFalse(generate('limited', all_metrics=True, limit=1)['reused'])
        self.assertFalse(generate('focus', all_metrics=True, limit=1, focus=['bill'])['reused'])
        self.assertFalse(generate('keys', all_metrics=True, limit=1, focus=['bill'],
                                  keys=['stability_factor'])['reused'])

    def test_generator_and_view_changes_invalidate_receipt(self):
        synthetic = self.root / 'generator'
        initial = preview._generator_digest(synthetic)
        for path in ('tools/trace_selection.py', 'tools/data/trace-selection.json',
                     'tools/data/display-layout.json', 'gfx/nbv_modifier_icons/fixture.dds',
                     'interface/nbv.gui'):
            put(synthetic / path, 'file content')
            updated = preview._generator_digest(synthetic)
            self.assertNotEqual(initial, updated, path)
            initial = updated
        self.build()
        with patch.object(preview, '_generator_digest', return_value=initial):
            with self.assertRaisesRegex(ValueError, '重新生成'):
                self.verify()
            self.out = self.root / 'updated'
            self.assertFalse(self.build()['reused'])

    def test_cache_pointer_cannot_leave_the_preview_parent(self):
        self.build()
        index = self.root / preview.LAST_RUN
        data = json.loads(index.read_text(encoding='utf-8'))
        data['run'] = '../other_run'
        put(index, json.dumps(data))
        self.out = self.root / 'other'
        with patch.object(preview.patcher, 'verify', side_effect=AssertionError('invalid cached path')):
            self.assertFalse(self.build()['reused'])

    def test_cli_summary_reports_only_eligible_candidates(self):
        report = dict(layout=[{}, {}, {}], metrics=[{}, {}], rows=[{}, {}, {}, {}], reused=True,
                      selection=dict(eligible_candidates=7, fully_traced=1), candidate_counts={'all': 40})
        with patch.object(preview, 'prepare', return_value=report), \
                patch('sys.argv', ['preview_trace.py', '--json']), patch('builtins.print') as output:
            preview.main()
        data = json.loads(output.call_args.args[0])
        self.assertEqual([data[k] for k in ('displayed', 'metrics', 'sources', 'candidates', 'fully_traced')],
                         [3, 2, 4, 7, 1])
        self.assertTrue(data['reused'])

    def test_active_playset_drives_both_scan_and_launch_without_changing_export(self):
        original = self.playset.read_bytes()
        self.build()
        self.out = self.root / "changed"
        active = dict(enabled_mods=["mod/local.mod"], disabled_dlcs=["sample"])
        with patch.object(preview, "current_playset", return_value=(active, "launcher")):
            result = self.build()
            self.assertFalse(result["reused"])
            self.assertEqual(result["playset_source"], "launcher")
            self.assertEqual([r["source_id"] for r in result["rows"]], ["example"])
            config = json.loads((self.out / "profile/dlc_load.json").read_text(encoding="utf8"))
            self.assertEqual(config["enabled_mods"], ["mod/local.mod", preview.PATCH])
            self.assertEqual(self.verify()["playset_source"], "launcher")
        self.assertEqual(original, self.playset.read_bytes())
        with self.assertRaises(ValueError):
            self.verify()

    @unittest.skipUnless(shutil.which('powershell.exe') and shutil.which('python.exe'), 'Windows only')
    def test_windows_entry_prepares_and_verifies_without_a_game_executable(self):
        script = Path(__file__).resolve().parents[1] / 'preview-playset-sources.ps1'
        base = ['powershell.exe', '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass',
                '-File', str(script), '-GameRoot', str(self.game), '-UserDir', str(self.user)]
        extra = self.root / 'complete'
        for args in (['-Keys', 'stability_factor', '-Focus', 'bill', '-Limit', '1', '-Output', str(self.out)],
                     ['-Verify', str(self.out)], ['-Rebuild', '-AllMetrics', '-Output', str(extra)]):
            result = subprocess.run(base + args, capture_output=True, timeout=60)
            self.assertEqual(result.returncode, 0, (result.stdout, result.stderr))
        self.assertEqual(len(self.verify()['rows']), 1)
        full = preview.verify(self.game, self.user, extra, fresh=True)
        self.assertTrue(full['all_metrics'])
        self.assertEqual(full['limit'], preview.patcher.DEFAULT_LIMIT)


if __name__ == '__main__':
    unittest.main()
