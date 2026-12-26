import unittest

import bench_game as bench


def capture(skip=None, extra=0, change=None):
    lines = [",".join(bench.FIELDS)]
    i = 0
    for month, size in enumerate(bench.MONTHS, 1):
        for d in range(1, size + 1):
            t = i + (extra if i >= 200 else 0)
            date = f"1936.{month:02d}.{d:02d}.24"
            line = f"{1000*t},{t},00:00:00,{date},{2*i},3145728,2097152"
            if i != skip:
                lines.append(change(line) if change and i == 5 else line)
            i += 1
    return ("\r\n".join(lines) + "\r\n").encode()


class TestGameTiming(unittest.TestCase):
    def test_windows(self):
        report = bench.summarize(capture(), 8)
        half, full = report["full"]
        self.assertEqual(half["last"], "1936.06.30.24")
        self.assertEqual(full["last"], "1936.12.27.24")
        self.assertEqual((half["secs"], full["secs"], full["cpu"]), (180, 360, 25))
        self.assertEqual((full["private"], full["ws"]), (3, 2))
        self.assertEqual(len(report["portions"]), 12)
        self.assertEqual(bench.summarize(capture(), 8, 180)["full"], [half])

    def test_review_late_pause_without_removing_it(self):
        report = bench.summarize(capture(extra=12), 8)
        self.assertEqual(report["full"][1]["secs"], 372)
        self.assertEqual(list(report["gaps_over_3x_median"].values()), [13])

    def test_invalid_samples(self):
        for sample in [capture(skip=101), capture()[:1000], capture(change=lambda x: x.replace(
                "01.06.24", "01.05.24")), capture(change=lambda x: x.replace(",5,", ",nan,")),
                capture(change=lambda x: x.replace(",5,", ",4,")),
                capture(change=lambda x: x.replace(",10,", ",2,")),
                capture(change=lambda x: x.replace(",3145728,", ",0,"))]:
            with self.assertRaises(ValueError):
                bench.summarize(sample, 8)
        with self.assertRaises(ValueError):
            bench.summarize(capture(), 0)

    def test_two_pairs_compare_totals_and_keep_slow_days(self):
        runs = []
        for edition, extra in zip(("retail", "stats", "stats", "retail"), (0, 1, 10, 3)):
            data = b"\n".join(capture(extra=extra).splitlines()[:362])
            runs.append((edition, bench.summarize(data, 8)))
        result = bench.compare_runs(runs)
        self.assertEqual(result["review"], [3, 4])
        self.assertEqual(result["first_180"]["elapsed_change_pct"], 0)
        full = result["all_360"]
        self.assertEqual(full["secs"], {"retail": 361.5, "stats": 365.5, "difference": 4})
        self.assertEqual(full["paired_elapsed_change_pct"], [0.278, 1.928])
        self.assertEqual(full["elapsed_change_pct"], round(800 / 723, 3))
        self.assertEqual(full["private"]["difference"], 0)
        runs[0][1]["coalesced"] = 1
        self.assertEqual(bench.compare_runs(runs)["review"], [1, 3, 4])
        for order in ((0, 1, 2), (0, 1, 1, 3), (1, 0, 2, 3)):
            with self.assertRaises(ValueError):
                bench.compare_runs([runs[i] for i in order])
        runs[2][1]["samples"] -= 1
        with self.assertRaisesRegex(ValueError, "361"):
            bench.compare_runs(runs)


if __name__ == "__main__":
    unittest.main()
