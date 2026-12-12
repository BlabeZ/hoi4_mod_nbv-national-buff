"""Exercise the isolated extra sources without a running game."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "nbv-national-buff/tools"))
from trace_instrument import instrument_file
from validate_mod import parse_script
from extra_sources import check, events, sample_files


def fixture(gate_off=0):
    rows = [
        ("start", None, 0), ("gate_off", "gate", gate_off), ("gate_on", "gate", ".08"),
        ("gate_reset", "gate", gate_off), ("slot_zero", "slot", ".137"),
        ("slot_one", "slot", "-.042"), ("variable", "variable", "-.029"),
        ("saved", "saved", ".052"), ("ruling", "ruling", ".37"), ("party", "party", ".37"),
        ("end", None, 0),
    ]
    result = []
    for phase, active, amount in rows:
        value = f"{float(amount):.5f}"
        fields = " ".join(f"{k}={value if k == active else '0.00000'}"
                          for k in ("gate", "slot", "variable", "saved", "ruling", "party"))
        result.append(f"[test] NBV_EXTRA {phase} total={value} share=0.37000 {fields} END_EXTRA")
    return "\n".join(result)


class ExtraSourcesTests(unittest.TestCase):
    def test_sample_binds_and_produces_valid_script(self):
        rows = []
        for path, text in sample_files().items():
            if path.endswith(".txt"):
                output, found, issues = instrument_file(path, text, {"nbx_prosperity"})
                self.assertFalse(issues)
                parse_script(output, path)
                rows.extend(found)
        self.assertEqual(len(rows), 6)
        script = "nbx_experiment = {\n" + "\n".join(events({"rows": rows})) + "\n}"
        parse_script(script)
        self.assertEqual(script.count("NBV_EXTRA "), 11)
        self.assertIn("set_variable = { nbx_slot = 1 }", script)
        self.assertIn("clr_country_flag = nbx_gate_active", script)
        for row in rows:
            self.assertEqual(script.count(row["mirror"]), 11)
        for invalid in (rows[:-1], rows + rows[:1], rows[:-1] + [dict(rows[-1], mirror="bad")],
                        rows[:-1] + [dict(rows[-1], mirror=rows[0]["mirror"])]):
            with self.assertRaises(ValueError):
                events({"rows": invalid})

    def test_native_gate_behavior_is_observed_independently(self):
        for gate_off in (0, .08):
            problems = []
            rows = check(fixture(gate_off), problems)
            self.assertEqual(problems, [])
            self.assertEqual(len(rows), 11)
            for row in (rows[1], rows[3]):
                self.assertEqual(row["native_gate_suppressed"], gate_off == 0)

    def test_missing_stale_mismatched_or_non_numeric_values_fail(self):
        valid = fixture()
        for bad in ("", valid + "\n" + valid, valid.replace("slot_one", "slot_zero"),
                    valid.replace("slot=-0.04200", "slot=0.13700"), valid.replace("share=0.37000", "share=0"),
                    valid.replace("gate=0.08000", "gate=0"), valid.replace("saved=0.05200", "saved=bad"),
                    valid.replace("total=0.13700", "total=0.01"), valid.replace("party=0.37000", "party=0"),
                    valid.replace("gate=0.00000", "gate=0 gate=0"), valid.replace("slot=0.00000", "slot=.08")):
            with self.subTest(log=bad[:80]):
                failures = []
                check(bad, failures)
                self.assertTrue(failures)


if __name__ == "__main__":
    unittest.main()
