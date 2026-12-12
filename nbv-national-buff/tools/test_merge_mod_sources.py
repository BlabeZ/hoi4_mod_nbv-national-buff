"""Check extension overrides, family isolation, and source provenance."""
import unittest

from merge_mod_sources import merge


def table(value='0.1', label='Shared name', layer='base'):
    return {'by_modifier': {'stability_factor': [dict(
        source_id='same_id', source_type='idea', source_category='country',
        name_loc_key='same_id', display_name_zh=label, display_name_en=label,
        value_literal=value, value=value, activation_script='has_idea = same_id',
        source={'file': 'common/ideas/example.txt', 'layer': layer})]}}


class MergeModSourcesTests(unittest.TestCase):
    def test_identical_rows_share_only_within_family(self):
        result = merge({p: table(layer=p) for p in ('kr', 'kr_lkmt', 'kx', 'kx_kxx')})
        rows = result['stability_factor']
        self.assertEqual([r['profile'] for r in rows], ['kr_shared', 'kx_shared'])
        self.assertEqual(rows[1]['available_in'], ['kx', 'kx_kxx'])
        self.assertEqual(rows[1]['source_by_profile']['kx_kxx']['layer'], 'kx_kxx')

    def test_overridden_value_is_exclusive_to_correct_stack(self):
        rows = merge({'kx': table(), 'kx_kxx': table('0.3')})['stability_factor']
        self.assertEqual([(r['profile'], r['value_literal']) for r in rows],
                         [('kx', '0.1'), ('kx_kxx', '0.3')])

    def test_name_override_is_not_collapsed(self):
        rows = merge({'kx': table(), 'kx_kxx': table(label='Extension name')})['stability_factor']
        self.assertEqual([r['profile'] for r in rows], ['kx', 'kx_kxx'])

    def test_missing_extension_never_expands_availability(self):
        row = merge({'kx': table()})['stability_factor'][0]
        self.assertEqual(row['profile'], 'kx')
        self.assertEqual(row['available_in'], ['kx'])

    def test_unknown_profile_fails_closed(self):
        with self.assertRaises(ValueError):
            merge({'unknown': table()})


if __name__ == '__main__':
    unittest.main()
