"""Offline author checks. All corruptions are in-memory synthetic controls."""
from dataclasses import replace
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import review_update as review


class Review(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base = review.packaged("stats")

    def test_pins_and_no_install_permission(self):
        report = review.compare(self.base, self.base)
        self.assertEqual(report["status"], "known-static-match")
        self.assertEqual([len(report[k]) for k in ("calls", "functions", "data")], [6, 9, 5])
        self.assertEqual(set(report["data"].values()), {"layout-only"})
        self.assertFalse(report["runtime_verified"] or report["install_authorized"])

    def test_unknown_digest_never_promoted(self):
        other = replace(self.base, digest="0"*64)
        report = review.compare(self.base, other)
        self.assertEqual(report["status"], "review-unknown-file")
        self.assertFalse(report["install_authorized"])

    def test_archived_ae_not_mistaken_for_stats_even_when_all_calls_match(self):
        report = review.compare(self.base, review.packaged("legacy-ae"))
        self.assertEqual(report["changed_sections"], [".text"])
        self.assertEqual(report["changed_layout"], [])
        self.assertEqual(set(report["calls"].values()), {"same"})
        self.assertEqual(report["status"], "review-other-changes")

    def test_current_integrated_program_has_a_distinct_unwind_layout(self):
        integrated = review.packaged("ae")
        report = review.compare(self.base, integrated)
        self.assertEqual(report["changed_sections"], [".text"])
        self.assertEqual(report["changed_layout"], [".pdata"])
        self.assertEqual(set(report["calls"].values()), {"same"})
        self.assertEqual(set(report["functions"].values()), {"same"})
        self.assertEqual(report["status"], "review-interfaces")
        self.assertFalse(report["install_authorized"] or report["runtime_verified"])
        self.assertEqual(review.compare(integrated, integrated)["status"], "known-static-match")

    def test_match_history_to_same_non_ironman_package(self):
        details = review.rule_evidence()
        self.assertEqual((details["rules"], details["ironman_checks"]), (298, 0))
        self.assertEqual(details["historical_sessions"], 2)
        self.assertTrue(details["historical_warnings"])
        self.assertFalse(details["steam_unlock_verified"] or details["multiplayer_verified"])

    def test_current_private_rules_are_separate_from_archived_evidence(self):
        details = review.current_rules()
        self.assertEqual(details["rules"], 298)
        self.assertEqual(details["path"], "mod/nbv-native/common/nbv_achieves.txt")
        self.assertFalse(details["runtime_verified"])
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            for name in (review.package.LEGACY_AE + "/" + review.ae.RULE_FILE,
                         review.package.AE_FOLDER + "/" + review.package.RULE_FILE,
                         review.package.AE_FOLDER + "/mod/nbv-native/" + review.package.gate.TRIGGER_PATH):
                (root / name).parent.mkdir(parents=True, exist_ok=True)
                (root / name).write_bytes((review.stats.OUTPUT / name).read_bytes())
            with patch.object(review.stats, "OUTPUT", root):
                current = root / review.package.AE_FOLDER
                old = current / "mod/nbv-native/common/achievements.txt"
                old.write_bytes(b"# stale override")
                with self.assertRaisesRegex(ValueError, "Mixed vanilla"):
                    review.current_rules()
                old.unlink()
                (current / review.package.RULE_FILE).write_bytes(b"wrong content")
                with self.assertRaisesRegex(ValueError, "Unexpected input"):
                    review.current_rules()
                self.assertEqual(review.rule_evidence()["historical_sessions"], 2)

    def test_only_one_function_changes(self):
        address = review.source_references()["nbx_copy"]
        index = address - self.base.sections[".text"].address
        data = bytearray(self.base.text)
        data[index] ^= 1
        report = review.compare(self.base, replace(self.base, text=data))
        self.assertEqual(report["functions"]["nbx_copy"], "changed")
        self.assertEqual(set(report["calls"].values()), {"same"})
        self.assertEqual(report["status"], "review-interfaces")

    def test_virtual_data_shrinks(self):
        layout = dict(self.base.sections)
        layout[".data"] = replace(layout[".data"], memory_size=layout[".data"].raw_size)
        report = review.compare(self.base, replace(self.base, sections=layout))
        self.assertEqual(set(report["data"].values()), {"review"})
        self.assertIn(".data", report["changed_layout"])
        self.assertEqual(report["status"], "review-interfaces")

    def test_distinguish_moved_missing_and_ambiguous_samples(self):
        data = bytes(range(180))
        address = self.base.sections[".text"].address + 60
        original = replace(self.base, text=data)
        for changed, status in [(b"_" + data, "moved"), (b"_" + data*2, "ambiguous"),
                                (data*2, "ambiguous"),
                                (b"space"*40, "changed"), (data, "same")]:
            with self.subTest(status=status):
                self.assertEqual(review.code_status(original, replace(original, text=changed),
                                                    address, 5), status)

    def test_invalid_image_is_rejected(self):
        for raw in (b"", b"hello", b"MZ"+bytes(300), b"MZ"+bytes(58)+b"\xff"*300):
            with self.assertRaises(ValueError):
                review.sections(raw)


if __name__ == "__main__":
    unittest.main()
