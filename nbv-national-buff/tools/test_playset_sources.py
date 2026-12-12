"""Playset input safeguards; no game launch or real user-profile writes."""
import json
from pathlib import Path
import tempfile
import unittest

from build_playset_sources import inputs, resolve_layers, verify
from source_snapshot import NativeNameSnapshots


class PlaysetSourcesTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='nbv-playset-test-')
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.user, self.game = self.root / 'user', self.root / 'game'
        self.mods = self.user / 'mod'
        for path in (self.mods, self.game, self.user / 'localnbv/common/scripted_guis'):
            path.mkdir(parents=True)
        (self.game / 'launcher-settings.json').write_text('{"rawVersion":"1.19.4.1"}')
        for name in ('first', 'second'):
            path = self.root / name
            (path / 'common/ideas').mkdir(parents=True)
            (path / 'descriptor.mod').write_text(f'name="{name}"\n')
            (path / 'common/ideas/same.txt').write_text('id = ' + name)
            (self.mods / (name + '.mod')).write_text(f'name="{name}"\npath="{path.as_posix()}"\n')
        (self.user / 'localnbv/common/scripted_guis/nbv_scripted_gui.txt').write_text('')
        (self.mods / 'nbv.mod').write_text('name="NBV"\npath="localnbv"\n')
        self.playset = self.user / 'dlc_load.json'
        self.set_order('first', 'second', 'nbv')
        self.manifest = self.root / 'manifest.json'
        _, receipt, _ = inputs(self.playset, self.user, self.game)
        self.manifest.write_text(json.dumps({'inputs': receipt}))

    def set_order(self, *names):
        self.playset.write_text(json.dumps({'enabled_mods': ['mod/' + n + '.mod' for n in names]}))

    def test_relative_nbv_path_excluded_and_later_file_wins(self):
        overlay, _, excluded = inputs(self.playset, self.user, self.game)
        self.assertEqual(excluded, ['mod/nbv.mod'])
        self.assertEqual((overlay / 'common/ideas/same.txt').read_text(), 'id = second')
        verify(self.manifest, self.playset, self.user, self.game)

    def test_new_effective_file_invalidates_candidate(self):
        (self.root / 'second/common/ideas/new.txt').write_text('new = yes')
        with self.assertRaisesRegex(ValueError, 'stale'):
            verify(self.manifest, self.playset, self.user, self.game)

    def test_order_change_invalidates_candidate(self):
        self.set_order('second', 'first', 'nbv')
        with self.assertRaisesRegex(ValueError, 'stale'):
            verify(self.manifest, self.playset, self.user, self.game)

    def test_replace_path_disagreement_rejected(self):
        path = self.mods / 'first.mod'
        path.write_text(path.read_text() + 'replace_path="common/ideas"\n')
        with self.assertRaisesRegex(ValueError, 'replace_path mismatch'):
            resolve_layers(self.playset, self.user, self.game)

    def test_legacy_mod_without_internal_descriptor(self):
        (self.root / 'first/descriptor.mod').unlink()
        _, records, _ = resolve_layers(self.playset, self.user, self.game)
        self.assertIsNone(records[0]['descriptor_sha256'])

    def test_duplicate_nbv_rejected(self):
        self.set_order('first', 'second', 'nbv', 'nbv')
        with self.assertRaisesRegex(ValueError, 'exactly one NBV'):
            resolve_layers(self.playset, self.user, self.game)

    def test_snapshot_name_reads_effective_playset_localisation(self):
        for root, label in ((self.game, 'original'), (self.root / 'second', 'override')):
            folder = root / 'localisation/english'
            folder.mkdir(parents=True)
            (folder / 'names.yml').write_text('l_english:\n test:0 "[ROOT.GetAdjective] ' + label + '"\n')
        names = NativeNameSnapshots({'dynamic-source-bindings.json': {
            'scope': 'explicit_ordered_playset_candidate', 'game_root': 'overlay:current_playset/',
            'source_layers': [str(self.game), str(self.root / 'second')]}})
        locales = [{}, {}]
        alias = names.alias({'native_dynamic_name': True, 'name_loc_key': 'test'}, 1, 'test', locales)
        self.assertEqual(locales[0][alias], '[ROOT.GetAdjective] override')
        self.assertEqual(locales[1][alias], '[ROOT.GetAdjective] override')


if __name__ == '__main__':
    unittest.main()
