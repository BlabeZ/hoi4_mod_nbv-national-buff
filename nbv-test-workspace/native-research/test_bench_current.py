"""Developer fixture timing controls, with no dependency on a running game."""
import unittest

import bench_current as bench
import check_catalog as catalog
from test_current import HAS_GCC


class Benchmark(unittest.TestCase):
    def test_nearest_rank_across_batch_means(self):
        values = [1000 * i for i in range(21, 0, -1)]
        self.assertEqual(bench.timings(values), dict(median_us=11, p95_us=20))
        for invalid in ([], [0], [None], [-1], [True]):
            self.assertRaises(ValueError, bench.timings, invalid)

    def test_no_empty_selection_timings_or_partial_samples(self):
        entries = list(catalog.definitions("tax = { category = country }", "sample"))
        run = {f"g{i}_rows": int(i in (0, 2)) for i in range(7)}
        run.update(iterations=200, g0_list_ns=3046, g0_detail_ns=1801, g2_list_ns=2410, g2_detail_ns=1123)
        self.assertEqual(bench.summarize(entries, [run])["Economy"]["detail"]["median_us"], 1.123)
        for bad in (dict(g1_detail_ns=345), dict(g2_rows=0), dict(iterations=100), dict(g0_detail_ns=0)):
            self.assertRaises(ValueError, bench.summarize, entries, [run, {**run, **bad}])
        self.assertRaises(ValueError, bench.summarize, entries, [run, {k:v for k,v in run.items()
                                                                     if k != "g2_list_ns"}])

    def test_whole_fixed_sweeps_only(self):
        batch = dict(base=528, iterations=200, fixed_ns=282000, fixed_render_ns=62000)
        samples = [batch] * bench.SAMPLES
        report = bench.fixed_timings(samples)
        self.assertEqual(report["resolve_render"]["median_us"], 282)
        self.assertEqual(report["render_only"]["p95_us"], 62)
        self.assertRaises(ValueError, bench.fixed_timings, samples[1:])
        for bad in (dict(base=527), dict(iterations=199), dict(fixed_ns=None), dict(fixed_render_ns=0)):
            self.assertRaises(ValueError, bench.fixed_timings, samples[1:] + [{**batch, **bad}])

    @unittest.skipUnless(HAS_GCC, "Requires the Windows x64 developer toolchain")
    def test_real_fixture_excludes_empty_groups_and_checks_page_wrap(self):
        rows, _ = catalog.build.make_payload()
        with catalog.fixture() as exe:
            for n in (0, 10, 11):
                text = ("operation_cost = { category = intelligence_agency }\n"
                        "hidden = { category = state }\n"
                        "general = { category = country }\n" +
                        "".join(f"tax_{i} = {{ category = war_production }}\n" for i in range(n)))
                entries = list(catalog.definitions(text, "sample"))
                data = catalog.exercise(exe, rows, entries, bench=True)
                self.assertEqual(data["base"], 528)
                self.assertGreater(data["fixed_ns"], 0)
                self.assertGreater(data["fixed_render_ns"], 0)
                if not n:
                    untimed = catalog.exercise(exe, rows, entries)
                    self.assertNotIn("fixed_ns", untimed)
                    self.assertNotIn("fixed_render_ns", untimed)
                groups = bench.summarize(entries, [data])
                self.assertEqual(groups["All"]["rows"], n + 1)
                self.assertEqual(groups["General"]["rows"], 1)
                self.assertEqual("Economy" in groups, bool(n))
                self.assertEqual("detail_us" in data, bool(n))
                if n:
                    self.assertEqual(groups["Economy"]["last_page_rows"], 10 if n == 10 else 1)
                self.assertNotIn("Intelligence", groups)
