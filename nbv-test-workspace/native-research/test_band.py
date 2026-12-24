"""Offline tests for the bounded, type-separated token probes."""
from pathlib import Path
import re
from tempfile import TemporaryDirectory
import unittest

from token_band import analyze, install


TAG = "Xy123A"
PREFIX = "nbband_xy123a"


def synthetic_log(distance=4):
    lines = []
    for phase in ("before", "owned", "cleared"):
        lines.append(f"{phase} bounds 100 {100 + distance}")
        for i in range(min(8, distance + 1)):
            lines.append(f"{phase} key {100 + i} {PREFIX}_i{4 if i == distance else i}")
    for phase in ("empty", "held", "switched", "removed"):
        active = phase in ("held", "switched")
        gate = "da=1 db=0" if phase in ("empty", "held") else "da=0 db=1"
        lines.append(f"{phase} gate {gate}")
        for key in ("da", "db"):
            lines.append(f"{phase} member {PREFIX}_{key} {'yes' if active else 'no'}")
        lines.append(f"{phase} total 0.18400")
    return "\r\n".join(f"[13:50:01][1936.01.01.12]: NBB {TAG} {s}" for s in lines + ["done"])


class BandTest(unittest.TestCase):
    def test_scope_and_limits(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            with self.assertRaises(ValueError):
                install(root, "../etc")
            self.assertFalse(list(root.iterdir()))
            script = install(root, TAG)
            files = {p.parent.name: p.read_text(encoding="utf8") for p in root.rglob("*.txt")}
            self.assertEqual(set(files), {"ideas", "dynamic_modifiers", "synchronized_dynamic_tokens"})
            ids = re.findall(r"token:(\w+)", script)
            self.assertEqual(ids, [PREFIX + k for k in ("_i0", "_i4", "_da", "_db")])
            self.assertEqual(files["synchronized_dynamic_tokens"].splitlines(), ids[2:])
            self.assertEqual(len(re.findall(PREFIX + r"_i[0-4] = ", files["ideas"])), 5)
            self.assertIn("hidden_ideas", files["ideas"])
            self.assertNotIn("has_idea", script)
            self.assertNotIn(PREFIX + "_i3", script)
            self.assertEqual(script.count("_cursor.GetTokenKey"), 24)
            self.assertEqual(script.count("meta_effect ="), 4)
            self.assertEqual(script.count("has_dynamic_modifier ="), 4)
            self.assertEqual(script.count("{"), script.count("}"))
            with self.assertRaises(FileExistsError):
                install(root, TAG)

    def test_report_distinguishes_bounds_from_membership(self):
        report = analyze(synthetic_log(), TAG)
        self.assertEqual(report["bands"]["before"]["middle"], [PREFIX + "_i" + n for n in "123"])
        self.assertFalse(report["bands"]["owned"]["truncated"])
        self.assertTrue(analyze(synthetic_log(10), TAG)["bands"]["owned"]["truncated"])
        self.assertTrue(report["known_dynamic"]["switched"]["both_attached"])
        self.assertFalse(report["known_dynamic"]["removed"]["both_attached"])
        self.assertEqual(analyze(synthetic_log(1), TAG)["bands"]["owned"]["middle"], [])

    def test_fail_closed(self):
        raw = synthetic_log()
        for bad in (raw + "\n" + raw, raw.replace("held member", "missing"),
                    raw.replace("held total 0.18400", "held total 0.19400"),
                    raw.replace("owned key 100", "owned key 110"), raw.replace("done", "stopped")):
            with self.assertRaises(ValueError):
                analyze(bad, TAG)


if __name__ == "__main__":
    unittest.main()
