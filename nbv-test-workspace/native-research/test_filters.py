"""Replay the compact mixed-name controls with no installation or live profile."""
from copy import deepcopy
import json
import unittest

from check_filters import EVIDENCE, TECH, compact, replay, survey


class FilterTests(unittest.TestCase):
    def setUp(self):
        self.record = json.loads(EVIDENCE.read_text(encoding="utf-8"))
        self.inputs = self.record["inputs"]

    def test_compact_evidence(self):
        report = replay(self.inputs)
        self.assertEqual(self.record["summary"], report)
        self.assertEqual(len(report["d2"]["invalid_idea_inputs"]), 3)
        self.assertEqual(report["d2"]["technology_hits"], [TECH])
        self.assertEqual(report["d2"]["unsynced_token_warnings"], 9)
        self.assertEqual(report["d3"]["advisor_token_key"], "")
        self.assertNotIn("NBD_NAME ", json.dumps(self.inputs))

    def test_unrelated_survey_names_discarded_after_sequence_check(self):
        marker = self.inputs["d2"]["marker"]
        prefix = "[12:01:02][1936.01.01.12]: "
        raw = ("\r\n".join(prefix * 2 + row for row in (
            "NBD_RANGE 200 203 3", "NBD_NAME 200 nbd_range_first",
            "NBD_NAME 201 other", "NBD_NAME 202 sample", marker))).encode()
        self.assertEqual(compact(raw, marker), ["NBD_RANGE 200 203 3", marker])
        self.assertEqual(survey(raw, {"sample"})["controls"], {"sample": 202})
        with self.assertRaises(ValueError):
            survey(raw.replace(b"201", b"202"), {"sample"})
        with self.assertRaises(ValueError):
            compact(raw + b"\n" + raw, marker)

    def test_phase_meta_and_button_changes(self):
        disabled = self.inputs["d2"]["samples"]["off"]
        for original, wrong in [
            ("0.23000", "0.62000"), ("0.19000", "0.23000"),
            ("tech=1 meta=0", "tech=0 meta=0"), ("tech=0 meta=1", "tech=0 meta=0"),
            (disabled + " 1", disabled + " 0"),
            ("NBD_CLICK foreign", "NBD_CLICK hidden"),
        ]:
            with self.subTest(original=original), self.assertRaises(ValueError):
                data = deepcopy(self.inputs)
                data["d2"]["lines"] = [s.replace(original, wrong) for s in data["d2"]["lines"]]
                replay(data)

    def test_missing_errors_and_new_errors_both_fail(self):
        for i in range(len(self.inputs["d2"]["errors"])):
            with self.subTest(removed=i), self.assertRaises(ValueError):
                data = deepcopy(self.inputs)
                del data["d2"]["errors"][i]
                replay(data)
        for run in self.inputs:
            with self.subTest(run=run), self.assertRaises(ValueError):
                data = deepcopy(self.inputs)
                data[run]["errors"].append("unexpected error")
                replay(data)

    def test_empty_token_advisor_identity_event_totals_and_screenshots(self):
        for index, extra in [(0, "nonempty"), (1, "another"), (2, "1"), (4, "1"), (5, "1")]:
            with self.subTest(index=index), self.assertRaises(ValueError):
                data = deepcopy(self.inputs)
                data["d3"]["lines"][index] += extra
                replay(data)
        for run in self.inputs:
            with self.subTest(run=run), self.assertRaises(ValueError):
                data = deepcopy(self.inputs)
                del data[run]["screenshots"]["tech.jpg"]
                replay(data)


if __name__ == "__main__":
    unittest.main()
