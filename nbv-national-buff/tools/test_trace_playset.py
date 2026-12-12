"""Self-contained playset fixtures. No access to the launcher or real mods."""
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import trace_playset
from trace_playset import scan_playset


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding='utf-8-sig')
    return path


class TracePlaysetTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory(prefix='trace-playset-')
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.game = self.root / 'game'
        self.user = self.root / 'profile'
        self.playset = self.user / 'dlc_load.json'
        self.base = write(self.game / 'common/ideas/Base.txt', 'original')
        write(self.game / 'launcher-settings.json', '{"rawVersion":"1.20.2.0"}')
        self.enable()

    def enable(self, *keys, disabled=()):
        write(self.playset, json.dumps(dict(enabled_mods=[f'mod/{k}.mod' for k in keys],
                                            disabled_dlcs=disabled)))

    def mod(self, key, workshop_id=None, external='', internal=''):
        root = self.root / 'workshop' / key
        meta = f'name="mod {key}"\n'
        if workshop_id:
            meta += f'remote_file_id="{workshop_id}"\n'
        write(root / 'descriptor.mod', meta + internal)
        write(self.user / 'mod' / (key + '.mod'), meta + f'path="{root.as_posix()}"\n' + external)
        return root

    def scan(self):
        return scan_playset(self.game, self.user, self.playset)

    def fingerprint(self):
        return self.scan()[2]['sha256']

    def test_vanilla_with_custom_metrics_and_bilingual_localization(self):
        for folder in ('dynamic_modifiers', 'modifier_definitions', 'country_leader',
                       'decisions', 'idea_tags', 'characters'):
            write(self.game / 'common' / folder / 'Survey.txt', 'data')
        write(self.game / 'localisation/replace/Test.yml', '# note\nl_english:\n')
        write(self.game / 'localisation/simp_chinese/other.yml', 'l_simp_chinese:\n')
        write(self.game / 'localisation/french/other.yml', 'l_french:\n')
        write(self.game / 'common/unused/random.txt', 'data')
        files, owners, receipt = self.scan()
        self.assertEqual(len(files), 9)
        self.assertIn('localisation/replace/test.yml', files)
        self.assertIn('localisation/simp_chinese/other.yml', files)
        self.assertIn('common/modifier_definitions/survey.txt', files)
        self.assertEqual(owners['common/ideas/base.txt']['layer'], 0)
        self.assertFalse(owners['common/ideas/base.txt']['ambiguous_layer'])
        self.assertEqual(receipt['game_version'], '1.20.2.0')
        self.assertEqual(receipt, json.loads(json.dumps(receipt)))

    def test_track_only_direct_faction_goal_files_and_respect_replacement(self):
        goal = 'common/factions/goals/example.txt'
        write(self.game / goal, 'original')
        original = self.fingerprint()
        for folder in ('common/factions/rules', 'common/factions/templates', 'common/factions/goals/groups'):
            write(self.game / folder / 'irrelevant.txt', 'other')
        self.assertEqual(original, self.fingerprint())
        write(self.game / goal, 'updated')
        self.assertNotEqual(original, self.fingerprint())
        first = self.mod('first', internal='replace_path="common/factions/goals"\n')
        custom = write(first / 'common/Factions/Goals/New.txt', 'changed')
        self.enable('first')
        files, owners, _ = self.scan()
        self.assertNotIn(goal, files)
        self.assertEqual(files['common/factions/goals/new.txt'], custom)
        self.assertFalse(owners['common/factions/goals/new.txt']['ambiguous_layer'])
        second = self.mod('second')
        write(second / goal, 'other')
        self.enable('first', 'second')
        _, owners, _ = self.scan()
        self.assertTrue(owners[goal]['ambiguous_layer'])

    @patch('trace_view.window', new=lambda layout, **options: {})
    def test_building_scan_respects_replacements_conflicts_and_duplicate_ids(self):
        import build_trace_patch as builder

        def building(name, value):
            return ('buildings={' + name + '={country_modifiers={modifiers={stability_factor='
                    + value + '}}}}')

        place = 'common/buildings/sites.txt'
        write(self.game / place, building('hall', '.01'))
        first = self.mod('first', '1')
        second = self.mod('second', '2')
        write(first / place, building('hall', '.05'))
        write(first / 'common/buildings/extra.txt', building('tower', '.1'))
        write(first / 'common/buildings/other.txt', building('square', '.03'))
        self.enable('first')
        out = self.root / 'ready'
        result = builder.build(self.game, self.user, self.playset, out, keys=['stability_factor'])
        hall, = [r for r in result['rows'] if r['source_id'] == 'hall']
        self.assertEqual((hall['source_type'], hall['value'], hall['workshop_id']), ('building', '.05', '1'))
        self.assertIn('stability_factor=.05', (out / place).read_text(encoding='utf-8-sig'))
        write(second / place, building('hall', '.4'))
        write(second / 'common/buildings/new.txt', 'buildings={tower={state_modifiers={}}}')
        self.enable('first', 'second')
        with self.assertRaises(ValueError):
            builder.verify(self.game, self.user, self.playset, out)
        other = self.root / 'changed'
        result = builder.build(self.game, self.user, self.playset, other, keys=['stability_factor'])
        self.assertEqual([r['source_id'] for r in result['rows']], ['square'])
        self.assertFalse((other / place).exists())
        self.assertFalse((other / 'common/buildings/extra.txt').exists())
        self.assertTrue(result['skipped']['ambiguous_source_file'])
        self.assertTrue(result['skipped']['duplicate_definition'])

    def test_scan_prunes_unrelated_trees_and_preserves_mixed_case(self):
        for name in ('common/unused', 'common/ideastest', 'history', 'events', 'documentation'):
            write(self.game / name / 'nested/ignore.txt', 'ignore')
        mixed = 'common/TeChNoLoGies/Nested/Example.TxT'
        write(self.game / mixed, 'technology')
        write(self.game / 'common/modifiers/status.TXT', 'status')
        write(self.game / 'common/ideas/not-a-source.yml', 'ignore')
        write(self.game / 'localisation/ignore.txt', 'l_english:')
        write(self.game / 'common/defines/00_graphics.lua', 'audited extra')
        visits = []
        scan = os.scandir

        def record(folder):
            visits.append(Path(folder))
            return scan(folder)

        with patch('os.scandir', record):
            files, owners, _ = self.scan()
        self.assertEqual(owners[mixed.lower()]['relative'], mixed)
        self.assertEqual(set(files), {mixed.lower(), 'common/ideas/base.txt',
                                      'common/modifiers/status.txt', 'common/defines/00_graphics.lua'})
        for name in ('common/unused', 'common/ideastest', 'history', 'events', 'documentation'):
            self.assertNotIn(self.game / name, visits)

    def test_fast_language_filter_checks_header_even_in_misnamed_files(self):
        folder = self.game / 'localisation/french'
        write(folder / 'french.yml', 'l_french:\n title: "Bonjour"\n')
        write(folder / 'comment.yml', '# l_english:\n title: "l_simp_chinese:"\n')
        mixed = write(folder / 'bilingual.YML', 'l_french:\n title: "Bonjour"\n  l_english :\n')
        write(folder / 'other.yml', '# heading\nl_simp_chinese:\n')
        with patch.object(trace_playset, 'LANGUAGE', wraps=trace_playset.LANGUAGE) as regex:
            files, _, first = self.scan()
        self.assertEqual(regex.search.call_count, 3)
        self.assertEqual(set(files), {'common/ideas/base.txt', 'localisation/french/bilingual.yml',
                                      'localisation/french/other.yml'})
        write(mixed, 'l_french:\n')
        self.assertNotEqual(first['sha256'], self.fingerprint())

    def test_only_byte_identical_descriptors_reuse_parsing(self):
        root = self.mod('single', '100')
        self.enable('single')
        registration = self.user / 'mod/single.mod'
        descriptor = root / 'descriptor.mod'
        original = Path.read_bytes
        reads = []

        def record(path):
            if path in (registration, descriptor):
                reads.append(path)
            return original(path)

        with patch.object(Path, 'read_bytes', record), \
                patch.object(trace_playset, 'parse_script', wraps=trace_playset.parse_script) as parser:
            first = self.fingerprint()
            self.assertEqual(first, self.fingerprint())
            self.assertEqual(parser.call_count, 2)
            self.assertEqual(reads.count(registration), 2)
            self.assertEqual(reads.count(descriptor), 2)
            before = descriptor.stat()
            descriptor.write_bytes(original(descriptor).replace(b'single', b'Single'))
            os.utime(descriptor, ns=(before.st_atime_ns, before.st_mtime_ns))
            self.assertNotEqual(first, self.fingerprint())
            self.assertEqual(parser.call_count, 3)
        trace_playset._descriptor(registration)['replace_path'].append('common/ideas')
        self.assertEqual(trace_playset._descriptor(registration)['replace_path'], [])

    def test_build_checksum_changes_even_when_raw_version_is_unchanged(self):
        settings = self.game / 'launcher-settings.json'
        metadata = dict(rawVersion='1.20.2.0', version='Operation Postern v1.20.2.0.25c1 (1ca0)')
        write(settings, json.dumps(metadata))
        first = self.scan()[2]
        self.assertEqual(first['game_build'], metadata['version'])
        write(settings, json.dumps(dict(metadata, gameDataPath='test-profile')))
        self.assertEqual(first['sha256'], self.fingerprint())
        write(settings, json.dumps(dict(metadata, version='Operation Postern v1.20.2.0.25c1 (abcd)')))
        second = self.scan()[2]
        self.assertEqual(first['game_version'], second['game_version'])
        self.assertNotEqual(first['sha256'], second['sha256'])

    def test_last_layer_wins_with_original_case_and_workshop_id(self):
        first = self.mod('first', '12345')
        write(first / 'common/ideas/base.txt', 'first')
        last = self.mod('second', '67890')
        override = write(last / 'common/ideas/BASE.txt', 'second')
        self.enable('first', 'second')
        files, owners, receipt = self.scan()
        key = 'common/ideas/base.txt'
        self.assertEqual(files[key], override)
        self.assertEqual(owners[key]['vanilla_relative'], 'common/ideas/Base.txt')
        self.assertEqual(owners[key]['relative'], 'common/ideas/BASE.txt')
        self.assertEqual(owners[key]['name'], 'mod second')
        self.assertEqual(owners[key]['workshop_id'], '67890')
        self.assertEqual(owners[key]['layer'], 2)
        self.assertTrue(owners[key]['ambiguous_layer'])
        write(self.base, 'hidden change')
        self.assertEqual(receipt['sha256'], self.fingerprint())
        self.enable('second', 'first')
        self.assertNotEqual(receipt['sha256'], self.fingerprint())
        self.assertEqual(self.scan()[1][key]['workshop_id'], '12345')

    def test_overhaul_replaces_subtree_before_adding_its_files(self):
        a = 'replace_path="common/ideas"\n'
        b = 'replace_path="common/characters"\n'
        root = self.mod('overhaul', '45', a + b, b + a)
        write(root / 'common/ideas/Other.txt', 'new')
        write(self.game / 'common/ideas/deep/sub.txt', 'hidden')
        write(self.game / 'common/idea_tags/slots.txt', 'slots')
        self.enable('overhaul')
        files, owners, receipt = self.scan()
        self.assertEqual(set(files), {'common/ideas/other.txt', 'common/idea_tags/slots.txt'})
        self.assertEqual(receipt['mods'][0]['replace_path_source'], 'both')
        self.assertFalse(owners['common/ideas/other.txt']['ambiguous_layer'])

    def test_shadowed_mod_changes_fingerprint_even_if_winner_does_not_change(self):
        low = self.mod('low')
        self.mod('middle')
        high = self.mod('high', internal='replace_path="common/ideas"\n')
        key = 'common/ideas/base.txt'
        winner = write(high / key, 'winner')
        self.enable('low', 'middle', 'high')
        _, owners, original = self.scan()
        # Vanilla and a single mod replacing its own directory are safe.
        self.assertFalse(owners[key]['ambiguous_layer'])
        shadowed = write(low / 'common/ideas/BASE.txt', 'hidden')
        files, owners, competing = self.scan()
        self.assertEqual(files[key], winner)
        self.assertTrue(owners[key]['ambiguous_layer'])
        self.assertEqual(original['effective_files'], competing['effective_files'])
        self.assertNotEqual(original['sha256'], competing['sha256'])
        self.assertEqual([p['layer'] for p in competing['layer_conflicts'][key]['providers']], [1, 3])
        write(shadowed, 'different hidden data')
        changed = self.fingerprint()
        self.assertNotEqual(changed, competing['sha256'])
        write(self.root / 'workshop/middle' / key, 'third competitor')
        self.assertNotEqual(changed, self.fingerprint())

    def test_other_mod_replacement_is_not_confused_with_own_or_sibling_path(self):
        base = self.mod('base', internal='replace_path="COMMON/IDEAS/"\n')
        extra = self.mod('extra')
        own = 'common/ideas/own.txt'
        nested = 'common/ideas/subfolder/other.txt'
        sibling = 'common/idea_tags/slots.txt'
        write(base / own, 'base')
        write(extra / sibling, 'extra')
        self.enable('base', 'extra')
        _, owners, _ = self.scan()
        self.assertFalse(owners[own]['ambiguous_layer'])
        self.assertFalse(owners[sibling]['ambiguous_layer'])
        write(extra / nested, 'extra')
        _, owners, receipt = self.scan()
        self.assertTrue(owners[nested]['ambiguous_layer'])
        self.assertEqual(receipt['layer_conflicts'][nested]['replace_path_layers'], [1])
        self.enable('extra', 'base')
        files, _, receipt = self.scan()
        self.assertNotIn(nested, files)
        self.assertIn(nested, receipt['layer_conflicts'])
        write(extra / nested, 'hidden new version')
        self.assertNotEqual(self.fingerprint(), receipt['sha256'])

    def test_file_replacement_marks_only_that_file(self):
        self.mod('mask', external='replace_path="common/dynamic_modifiers/First.txt"\n')
        provider = self.mod('provider')
        for name in ('first', 'second'):
            write(provider / f'common/dynamic_modifiers/{name}.txt', 'content')
        self.enable('mask', 'provider')
        _, owners, _ = self.scan()
        self.assertTrue(owners['common/dynamic_modifiers/first.txt']['ambiguous_layer'])
        self.assertFalse(owners['common/dynamic_modifiers/second.txt']['ambiguous_layer'])

    def test_only_one_descriptor_has_replace_paths(self):
        for field, evidence in [('internal', 'descriptor'), ('external', 'registration')]:
            with self.subTest(field=field):
                root = self.mod(field, **{field: 'replace_path="common/ideas"\n'})
                if field == 'external':
                    (root / 'descriptor.mod').unlink()
                self.enable(field)
                files, _, receipt = self.scan()
                self.assertFalse(files)
                self.assertEqual(receipt['mods'][0]['replace_path_source'], evidence)

    def test_conflicting_replacements_are_rejected(self):
        self.mod('bad', external='replace_path="common/ideas"', internal='replace_path="events"')
        self.enable('bad')
        with self.assertRaisesRegex(ValueError, 'replace_path'):
            self.scan()

    def test_self_detection_is_independent_of_order_and_patch_folder_name(self):
        first = self.mod('first', '101')
        write(first / 'common/ideas/me.txt', 'keep')
        self.enable('first')
        original = self.fingerprint()
        nbv = self.mod('nbv', '3826858105')
        local = self.mod('local')
        write(local / 'common/scripted_guis/nbv_scripted_gui.txt', 'local NBV')
        generated = self.mod('renamed')
        write(generated / 'nbv-trace-manifest.json', '{}')
        patch = self.mod('nbv_trace_patch')
        for folder in (nbv, local, generated, patch):
            write(folder / 'common/ideas/me.txt', 'skip')
        self.enable('renamed', 'nbv', 'first', 'local', 'nbv_trace_patch')
        files, owners, receipt = self.scan()
        self.assertEqual(files['common/ideas/me.txt'], first / 'common/ideas/me.txt')
        self.assertFalse(owners['common/ideas/me.txt']['ambiguous_layer'])
        self.assertEqual(receipt['sha256'], original)
        self.assertEqual([m['kind'] for m in receipt['excluded']], ['trace_patch', 'nbv', 'nbv', 'trace_patch'])

    def test_internal_workshop_identity_and_patch_marker_take_precedence_over_name(self):
        viewer = self.mod('renamed', internal='remote_file_id="3826858105"\n')
        write(viewer / 'common/ideas/viewer.txt', 'excluded')
        patch = self.mod('standalone')
        write(patch / 'nbv-trace-manifest.json', '{}')
        write(patch / 'common/scripted_guis/nbv_scripted_gui.txt', 'standalone GUI')
        other = self.mod('nbv')
        write(other / 'common/ideas/ordinary.txt', 'included')
        self.enable('renamed', 'standalone', 'nbv')
        files, _, receipt = self.scan()
        self.assertNotIn('common/ideas/viewer.txt', files)
        self.assertIn('common/ideas/ordinary.txt', files)
        self.assertEqual([m['kind'] for m in receipt['excluded']], ['nbv', 'trace_patch'])
        self.assertEqual(receipt['excluded'][0]['workshop_id'], '3826858105')

    def test_disagreeing_workshop_identity_cannot_hide_a_mod(self):
        self.mod('conflict', external='remote_file_id="3826858105"\n', internal='remote_file_id="42"\n')
        self.enable('conflict')
        with self.assertRaisesRegex(ValueError, 'remote_file_id'):
            self.scan()

    def test_new_changed_deleted_source_and_dlc_selection_change_the_digest(self):
        before = self.fingerprint()
        added = write(self.game / 'common/modifier_definitions/new.txt', 'v1')
        with_new = self.fingerprint()
        self.assertNotEqual(before, with_new)
        write(added, 'v2')
        self.assertNotEqual(with_new, self.fingerprint())
        added.unlink()
        self.assertEqual(before, self.fingerprint())
        self.enable(disabled=['sample'])
        self.assertNotEqual(before, self.fingerprint())

    def test_local_registration_without_descriptor_and_backslashes(self):
        write(self.user / 'local/common/ideas/local.txt', 'local')
        write(self.user / 'mod/local.mod', 'name="Local"\npath="local"\n')
        write(self.playset, json.dumps({'enabled_mods': ['mod\\local.mod']}))
        _, owners, _ = self.scan()
        self.assertIsNone(owners['common/ideas/local.txt']['workshop_id'])

    def test_invalid_or_ambiguous_inputs_are_rejected(self):
        self.mod('first', '123')
        self.mod('copy', '123')
        self.enable('first', 'copy')
        with self.assertRaisesRegex(ValueError, '重复'):
            self.scan()
        self.enable('bad')
        for body, error in [('archive="foo.zip"', 'archive'), ('path="../game"', '相对路径'),
                            (f'path="{self.game.as_posix()}"', '游戏或用户目录')]:
            with self.subTest(body=body):
                write(self.user / 'mod/bad.mod', 'name="bad"\n' + body)
                with self.assertRaisesRegex(ValueError, error):
                    self.scan()
        write(self.playset, '{"enabled_mods":["../escaped.mod"]}')
        with self.assertRaisesRegex(ValueError, '登记'):
            self.scan()
        write(self.playset, '{"enabled_mods":"all"}')
        with self.assertRaisesRegex(ValueError, 'enabled_mods'):
            self.scan()


if __name__ == '__main__':
    unittest.main()
