"""Read-only regression tests. Negative controls modify parsed objects in memory."""
from pathlib import Path
import unittest
from unittest.mock import patch

import check_achievement_rules as rules

STEAMAPPS = Path(r"E:\Steam\steamapps")
BASE = STEAMAPPS / "common/Hearts of Iron IV/common/achievements.txt"
ENABLED = STEAMAPPS / "workshop/content/394360/3854830857/common/achievements.txt"


@unittest.skipUnless(BASE.is_file() and ENABLED.is_file(), "Local achievement scripts unavailable")
class AchievementRules(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base, cls.enabled = BASE.read_bytes(), ENABLED.read_bytes()
        cls.original, cls.candidate = [rules.parse_script(data.decode("utf-8-sig"))
                                       for data in (cls.base, cls.enabled)]

    def test_local_pair(self):
        self.assertEqual(rules.verify_rules(self.base, self.enabled),
                         dict(achievements=298, unchanged_happened=298, removed_start_checks=1192,
                              date_gated=296, dlc_gated=20, empty_possible=1))

    def reject(self, rows):
        with patch.object(rules, "parse_script", side_effect=[self.original, rows]):
            self.assertRaises(ValueError, rules.verify_rules, self.base, self.enabled)

    def test_missing_duplicate_and_wrong_baseline(self):
        self.reject(self.candidate[:-1])
        self.reject(self.candidate[:1] + self.candidate[:-1])
        self.assertRaises(ValueError, rules.verify_rules, self.enabled, self.enabled)

    def test_id_happened_hidden_and_nested_dlc(self):
        for key in ("id", "happened", "hidden", "has_dlc", "has_start_date"):
            node = next(e for e in rules.walk(self.candidate) if e.key == key)
            with self.subTest(key=key), patch.object(node, "value", []):
                self.reject(self.candidate)

    def test_each_start_check_and_duplicate_possible(self):
        original = rules.one(self.original[0].value, "possible")
        row = self.candidate[0]
        after = rules.one(row.value, "possible")
        for key, _, _ in rules.START_CHECKS:
            extra = rules.one(original.value, key)
            with self.subTest(key=key), patch.object(after, "value", after.value + [extra]):
                self.reject(self.candidate)
        with patch.object(row, "value", row.value + [after]):
            self.reject(self.candidate)
