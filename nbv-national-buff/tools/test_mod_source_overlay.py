import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from mod_source_overlay import OverlayRoot, contents
from merge_mod_sources import merge, normalize_name


class ModOverlayTests(unittest.TestCase):
    def test_native_quote_decoding_preserves_unicode_and_line_tokens(self):
        self.assertEqual(normalize_name(r'清除 \"Anarchy\"'), '清除 "Anarchy"')
        self.assertEqual(normalize_name(r'first\nsecond'), r'first\nsecond')

    def test_replace_path_file_override_and_localized_override(self):
        with TemporaryDirectory() as folder:
            roots = [Path(folder) / name for name in ('base', 'kr', 'lkmt')]
            def write(index, name, text):
                path = roots[index] / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(text, encoding='utf-8-sig')
            write(0, 'common/ideas/old.txt', 'old = yes')
            write(0, 'common/ideas/same.txt', 'base = yes')
            write(1, 'descriptor.mod', 'replace_path="common/ideas"')
            write(1, 'common/ideas/same.txt', 'kr = yes')
            write(1, 'common/ideas/kept.txt', 'kept = yes')
            write(2, 'common/ideas/same.txt', 'lkmt = yes')
            write(1, 'localisation/english/a.yml', 'l_english:\n name:0 "KR"')
            write(2, 'localisation/english/b.yml', 'l_english:\n name:0 "LKMT"')
            overlay = OverlayRoot('fixture', roots)
            self.assertFalse((overlay / 'common/ideas/old.txt').exists())
            self.assertEqual((overlay / 'common/ideas/same.txt').read_text(), 'lkmt = yes')
            self.assertEqual(len(list((overlay / 'common/ideas').glob('*.txt'))), 2)
            self.assertEqual(overlay.provenance('common/ideas/same.txt')['layer'], 2)
            self.assertEqual(overlay.localizations()['simp_chinese']['name'][0]['text'], 'LKMT')
        contents.cache_clear()

    def test_changed_extension_value_is_not_shared_or_double_counted(self):
        def row(value):
            return dict(source_id='same', source_type='idea', source_category='country',
                        value_literal=value, activation_script='has_idea = same', source={'file':'same.txt'})
        tables = {'kr': {'by_modifier': {'changed': [row('0.15')], 'shared': [row('0.1')]}},
                  'kr_lkmt': {'by_modifier': {'changed': [row('0.20')], 'shared': [row('0.1')]}}}
        merged = merge(tables)
        self.assertEqual([r['profile'] for r in merged['shared']], ['kr_shared'])
        self.assertEqual({r['profile']: r['value_literal'] for r in merged['changed']}, {'kr':'0.15', 'kr_lkmt':'0.20'})
        self.assertEqual(len(merged['shared'][0]['source_by_profile']), 2)


if __name__ == '__main__':
    unittest.main()
