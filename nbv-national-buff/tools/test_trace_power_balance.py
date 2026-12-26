"""Exercise country balance-of-power ranges in original file order."""
import tempfile
import unittest
from pathlib import Path

from trace_instrument import instrument_file, plan_file, render_plan
from trace_playset import _source_files
from validate_mod import parse_script


FILE = 'common/bop/country.txt'
KEY = 'stability_factor'
RANGE = 'range = { id = A min = -1 max = -0.5 modifier = { stability_factor = 0.15 } }'


class BalanceTests(unittest.TestCase):
    def test_neutral_range_after_side_and_hooks_are_preserved(self):
        hook = 'on_activate = { test = { stability_factor = 0.99 } } on_deactivate = { }'
        side = RANGE[:-1] + hook + ' }'
        neutral = RANGE.replace('id = A min = -1 max = -0.5', 'id = B min = -0.5 max = 0.5')
        raw = '\ufeffpower = { side = { id = left ' + side + ' }\r\n' + neutral + ' }'
        plan, rows, issues = plan_file(FILE, raw, {KEY})
        self.assertEqual([r['source_id'] for r in rows], ['A', 'B'])
        self.assertEqual([i['reason'] for i in issues], ['outside_supported_direct_modifier'])
        self.assertEqual({r['value'] for r in rows}, {'0.15'})
        self.assertTrue(all(r['source_type'] == 'power_balance' and r['power_balance_id'] == 'power'
                            and r['name_loc_key'] == r['source_id'] for r in rows))
        for keep in (set(), {rows[1]['mirror']}, {r['mirror'] for r in rows}):
            text = render_plan(raw, plan, keep)
            parse_script(text.lstrip('\ufeff'), FILE)
            self.assertEqual(text.count(hook), 1)
            self.assertEqual(text.count('hidden_modifier'), len(keep))
            self.assertEqual(text.count('id = left'), 1)
            for mirror in keep:
                self.assertEqual(text.count(mirror + ' = 0.15'), 1)
        self.assertEqual(render_plan(raw, plan, set()), raw)

    def test_hidden_modifier_uses_same_block(self):
        raw = 'balance = { ' + RANGE.replace('stability_factor = 0.15',
                                              'hidden_modifier = { stability_factor = 0.15 }') + ' }'
        text, rows, issues = instrument_file(FILE, raw, {KEY})
        self.assertEqual(len(rows), 1)
        self.assertFalse(issues)
        self.assertEqual(text.count('hidden_modifier'), 1)
        self.assertIn(rows[0]['mirror'] + ' = 0.15', text)

    def test_ambiguous_or_indirect_ranges_are_left_alone(self):
        for item in (RANGE + RANGE.replace('id = A', 'id = a'),
                     RANGE.replace('id = A', 'id = A id = B'),
                     RANGE.replace('min = -1', 'min = variable'),
                     RANGE.replace('max = -0.5', 'max = -0.5 if = { always = yes }'),
                     RANGE.replace('modifier', 'modifier = { } modifier'),
                     RANGE.replace('stability_factor = 0.15', 'scope = { stability_factor = 0.15 }'),
                     'on_activate = { ' + RANGE + ' }'):
            with self.subTest(item=item):
                raw = 'balance = { ' + item + ' }'
                text, rows, issues = instrument_file(FILE, raw, {KEY})
                self.assertEqual(text, raw)
                self.assertFalse(rows)
                self.assertTrue(issues)

    def test_duplicate_containers_and_empty_overrides(self):
        raw = 'balance = { ' + RANGE + ' } BALANCE = { }'
        self.assertEqual(instrument_file(FILE, raw, {KEY})[:2], (raw, []))
        definitions = []
        for name, raw in ((FILE, 'balance = { ' + RANGE + ' }'),
                          ('common/bop/other.txt', 'BALANCE = { } other = { range = { id = a } }')):
            plan_file(name, raw, {KEY}, definitions=definitions)
        ids = [(r['source_type'], r['source_id'].lower()) for r in definitions]
        self.assertEqual(ids.count(('power_balance', 'a')), 2)
        self.assertEqual(ids.count(('power_balance_container', 'balance')), 2)

    def test_ignored_example_and_nested_paths(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            for name in (FILE, 'common/bop/_TEST.txt', 'common/bop/extra/example.txt'):
                file = root / name
                file.parent.mkdir(parents=True, exist_ok=True)
                raw = 'example = { ' + RANGE + ' }'
                file.write_text(raw, encoding='utf-8')
                if name != FILE:
                    self.assertEqual(instrument_file(name, raw, {KEY})[:2], (raw, []))
            self.assertEqual(set(_source_files(root)), {FILE})


if __name__ == '__main__':
    unittest.main()
