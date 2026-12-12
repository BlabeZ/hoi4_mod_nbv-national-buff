"""Synthetic event and log tests. No launcher, Workshop or game access."""
from decimal import Decimal
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import coverage_probe as probe


MARKER = 'NBX_COVERAGE_DONE ' + 'a' * 32


def fixture_report(case):
    rows, metrics = [], []
    for i, (key, amount) in enumerate(case['values'].items()):
        rows.append(dict(source_id=case['idea'], source_type='idea', workshop_id=case['id'], key=key,
                         value=str(Decimal(amount) / 1000), mirror=f'nbv_trace_{i:020x}',
                         snapshot=f'nbvt_values^{i}', function=f'NBVTSource{i}'))
        metrics.append(dict(key=key, tip=f'NBVTMetric{i}', id=i + 100))
    return dict(limit=probe.builder.DEFAULT_LIMIT, keys=[], focus=[], country='', all_metrics=False,
                rows=rows, metrics=metrics)


def sample(mod):
    case = probe.CASES[mod]
    lines = []
    for phase in probe.PHASES:
        active = phase != 'absent'
        lines.append(f'NBX_COV_FLAG {phase} {case["tag"]} {int(active)} END_FLAG')
        for key, amount in case['values'].items():
            def show(n):
                return f'{n:+.3f}' if key == 'political_power_gain' else f'{n * 100:+.2f}%'
            value = Decimal(amount if active else 0) / 1000
            total = Decimal('0.05') + value
            source = f'\n{case["name"]} \x11G{show(value)}\x11!' if active else ''
            lines.extend([f'NBX_COV_TOTAL {phase} {key} {total} {total} \x11YMetric\x11! {show(total)}'
                          f'\nTracking 18 / 18 candidates.{source} END_TOTAL',
                          f'NBX_COV_ROW {phase} {key} {value} {value} {source} END_ROW'])
    return '\n'.join(lines + [MARKER])


class CoverageProbeTests(unittest.TestCase):
    def test_every_previous_gap_and_control_is_in_the_script(self):
        for mod, count in (('kr', 2), ('rt56', 3), ('eaw', 5)):
            case = probe.CASES[mod]
            rows = probe.bindings(case, fixture_report(case))
            script = probe.event_text(case, rows, MARKER)
            probe.parse_script(script)
            self.assertEqual(len(rows), count)
            self.assertEqual(script.count('nbv_refresh = yes'), 3)
            self.assertLess(script.index('remove_ideas = '), script.index('add_ideas = '))
            for key, row in rows.items():
                self.assertEqual(script.count(f'ROOT.modifier@{key}|5'), 3)
                self.assertEqual(script.count(f'[{row["function"]}]'), 3)
                self.assertEqual(script.count(f'[{row["tip"]}]'), 3)
            readings, errors = probe.evaluate(mod, sample(mod), MARKER)
            self.assertEqual(errors, [])
            self.assertEqual(len(readings), count * 3)

    def test_binding_rejects_old_gap_duplicates_and_prioritization(self):
        case = probe.CASES['kr']
        for change in (lambda r: r['rows'].pop(0), lambda r: r['rows'].append(r['rows'][0]),
                       lambda r: r.update(focus=['GER_']), lambda r: r.update(country='GER'),
                       lambda r: r.update(limit=10), lambda r: r['rows'][0].update(value='0.25')):
            report = fixture_report(case)
            change(report)
            with self.assertRaises(ValueError):
                probe.bindings(case, report)

    def test_stale_values_missing_text_duplicates_and_failed_restoration_are_detected(self):
        log = sample('kr')
        for before, after, code in (
                ('-0.70 -0.70', '-0.71 -0.70', 'total_delta'),
                ('-0.75 -0.75', '-0.75 -0.74', 'contribution'),
                ('-70.00%', '-71.00%', 'displayed_total'),
                ('March Leads to April', 'GER_march_to_april', 'tooltip'),
                ('-75.00%', '-74.00%', 'tooltip'),
                ('NBX_COV_ROW absent political_power_factor 0 0  END_ROW',
                 'NBX_COV_ROW absent political_power_factor 0 0 March Leads to April END_ROW', 'source'),
                ('restored GER 1', 'restored GER 0', 'idea_state'),
                ('NBX_COV_TOTAL restored', 'IGNORED', 'missing_TOTAL'),
                (MARKER, '', 'completion_marker')):
            with self.subTest(code=code):
                self.assertIn(before, log)
                _, errors = probe.evaluate('kr', log.replace(before, after, 1), MARKER)
                self.assertIn(code, str(errors))
        self.assertIn('unexpected_or_duplicate_ROW', str(probe.evaluate('kr', log + log, MARKER)[1]))

    def test_flat_gain_is_not_a_percentage(self):
        log = sample('eaw').replace('-0.750\x11!', '-75.00%\x11!')
        self.assertIn('source', str(probe.evaluate('eaw', log, MARKER)[1]))

    def test_rebase_only_the_disposable_registration_and_reject_output_escape(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            workshop = root / '123'
            desc = workshop / 'descriptor.mod'
            probe.put(desc, 'name="Example"\npath="mod/other"\n')
            before = desc.read_bytes()
            probe._register(root / 'profile', 'mod/ugc_123.mod', workshop)
            self.assertEqual(before, desc.read_bytes())
            copy = probe._descriptor(root / 'profile/mod/ugc_123.mod')
            self.assertEqual(copy['path'], workshop.as_posix())
            self.assertEqual(copy['remote_file_id'], '123')
            with patch.object(probe, 'RUNS', root):
                self.assertEqual(probe.run_path('kr'), root / 'coverage-kr')
                for name in ('../coverage-kr', 'coverage-kr/other', 'coverage-eaw'):
                    with self.assertRaises(ValueError):
                        probe.run_path('kr', name)


if __name__ == '__main__':
    unittest.main()
