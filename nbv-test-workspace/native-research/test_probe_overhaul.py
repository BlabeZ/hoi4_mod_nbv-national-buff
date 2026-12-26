import tempfile
import unittest
from pathlib import Path

import probe_overhaul as probe
from validate_mod import parse_script


class PlaysetScan(unittest.TestCase):
    def test_standalone_scan_does_not_split_tno_and_translation(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "nbv-scan"
            probe.prepare(path, 2438003901, standalone=True)
            self.assertNotIn("dependencies", (path / "descriptor.mod").read_text("utf8"))
            self.assertIn("USA =", (path / "common/on_actions/nbx_scan.txt").read_text("utf8"))
            self.assertEqual({p.relative_to(path).as_posix() for p in path.rglob("*") if p.is_file()},
                             {"descriptor.mod", "common/on_actions/nbx_scan.txt", "events/nbx_scan.txt"})

    def test_fixture_is_unique_and_separate(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "nbv-scan"
            marker = probe.prepare(path, 3297046215)
            self.assertIn("Collapsing World", (path / "descriptor.mod").read_text("utf8"))
            text = (path / "events/nbx_scan.txt").read_text("utf8")
            self.assertEqual(text.count(marker), 2)
            self.assertEqual(text.count("NBX METRIC "), 528)
            self.assertIn("TUS =", (path / "common/on_actions/nbx_scan.txt").read_text("utf8"))
            for f in path.rglob("*.txt"):
                parse_script(f.read_text("utf8"), f.name)
            with self.assertRaises(FileExistsError):
                probe.prepare(path, 3297046215)

    def test_distinguish_unavailable_zero_and_untranslated(self):
        marker = "NBX_SCAN_" + "a"*32
        lines = [marker + " BEGIN", "NBX METRIC a <?> METRICEND", "NBX METRIC b <1 / 1> METRICEND"]
        data = [("key", "Label"), ("other", "other"), ("miss", " "), ("val", "$ref$"),
                ("cap", "Battalions <15 or >25"), ("script", "[?slot.GetTokenLocalizedKey]"),
                ("icon", "Monthly \x13GFX_DoctorsStrike_intern growth"),
                ("color", "\x11wGain\x11!"), ("plain", "nbf_example")]
        for p in range(2):
            lines.append(f"NBX SCAN {p} 1 / 1 SCANEND")
            for i, (k, v) in enumerate(data + [("", "")] * (probe.SLOTS - len(data))):
                lines.append(f"NBX LABEL {p} {i} <{k}> <{v}> LABELEND")
        lines.append(marker + " END")
        text = "\n".join(lines)
        report, labels = probe.inspect(text, marker, ["a", "b"], pages=2)
        self.assertEqual(labels, dict(data))
        self.assertEqual(report, dict(fixed=2, missing=["a"], rows=9, pages=1, wrap=1, blank=["miss"],
                                      raw=["other", "plain"], unresolved=["val", "script"],
                                      markup=["icon", "color"]))
        for before, after in [("BEGIN", "END"), ("<1 / 1>", "<>"), ("1 / 1 SCANEND", "1 / 2 SCANEND"),
                              ("<Label>", "<new>"), ("<> <>", "<> <stale>"), ("<val>", "<other>"),
                              ("LABEL 1 2", "LABEL 1 1"), ("<key> <Label>", "<> <>"),
                              ("or >25", "or \n>25")]:
            with self.subTest(before=before):
                self.assertRaises(ValueError, probe.inspect, text.replace(before, after, 1), marker,
                                  ["a", "b"], pages=2)

    def test_common_colors_and_registered_icon_stay_valid(self):
        for title in ("\x13GFX_DoctorsStrike_interns \x11GYes\x11!", "§YPlain§! §R0§! §WText§!"):
            self.assertFalse(probe.catalog_labels.unsafe_title(title))
