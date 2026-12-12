"""Fixture-only checks for the isolated probe, without Steam or HOI4."""
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from check import check_log


class ProbeTests(unittest.TestCase):
    def test_prepare_both_variants_on_empty_database(self):
        script = Path(__file__).with_name("prepare.py")
        with TemporaryDirectory() as tmp:
            game = Path(tmp).resolve() / "game"
            (game / "common").mkdir(parents=True)
            for baseline in (True, False):
                out = game.parent / ("control" if baseline else "patched")
                cmd = [sys.executable, "-B", str(script), "--out", str(out), "--game-root", str(game)]
                if baseline:
                    cmd.append("--baseline")
                result = subprocess.run(cmd, capture_output=True, timeout=60)
                self.assertEqual(result.returncode, 0, result.stderr)
                meta = json.loads((out / "prepared.json").read_text(encoding="utf8"))
                self.assertEqual(meta["baseline"], baseline)
                self.assertEqual(len(meta["sample_rows"]), 0 if baseline else 5)
                self.assertEqual(meta["enabled_mods"][-1],
                                 "mod/nbx_sample.mod" if baseline else "mod/nbv_trace_patch.mod")
                script_file = out / "sample/common/scripted_effects/nbx_experiment.txt"
                events = script_file.read_text(encoding="utf8")
                self.assertEqual(events.count("NBV_TRACE_VALUES "), 9)
                self.assertEqual(events.count("NBV_TRACE_LINE "), 0 if baseline else 45)
                self.assertEqual(events.count("NBV_TRACE_TIP "), 0 if baseline else 18)
                self.assertIn("NBV_TRACE_PROBE_DONE run=" + meta["run_id"], events)
                self.assertEqual(list((game / "common").iterdir()), [])

    def test_pending_compares_cached_not_future_value(self):
        data = [("base", 0, 50, 0), ("law", 0, 220, 123), ("minister", 0, 250, 123),
                ("both", 70, 320, 193), ("equal", 240, 320, 240), ("pending", 310, 320, 240),
                ("applied", 310, 390, 310), ("dismiss", 310, 360, 310), ("end", 310, 50, 0)]
        lines = [f"NBV_TRACE_VALUES {phase} input={i/1000} stability_factor={s/1000} "
                 f"nbx_prosperity={p/1000} END_VALUES" for phase, i, s, p in data]
        meta = {"run_id": "fixture", "baseline": True}
        log = "\n".join(lines + ["NBV_TRACE_PROBE_DONE run=fixture"])
        self.assertEqual(check_log(log, meta)["failures"], [])
        for invalid in [log.replace("pending input=0.31 stability_factor=0.32",
                                    "pending input=0.31 stability_factor=0.39"),
                        log.replace("fixture", "previousrun"), log + "\n" + lines[-1]]:
            self.assertTrue(check_log(invalid, meta)["failures"])
        self.assertTrue(check_log(log, dict(meta, baseline=False))["failures"])


if __name__ == "__main__":
    unittest.main()
