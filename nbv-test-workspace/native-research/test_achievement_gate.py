"""Inspect the actual integrated scripts without starting the game."""
from pathlib import Path
import unittest

import achievement_gate as gate
import build_integrated as package
from check_achievement_rules import parse_script, one, script_signature

GAME = Path("E:/Steam/steamapps/common/Hearts of Iron IV")


class CampaignSwitch(unittest.TestCase):
    def test_gate_reports_the_loaded_file_and_has_no_global_campaign_limits(self):
        root, = parse_script(gate.TRIGGER.decode())
        self.assertEqual(script_signature(root), ("nbv_ae_rules_091", "=", (("always","=","yes"),)))
        action = one(parse_script(gate.LOG.decode()), "on_actions")
        effect = one(one(action.value, "on_startup").value, "effect")
        scoped = one(effect.value, "every_country")
        self.assertEqual(script_signature(one(scoped.value, "limit")), ("limit","=",(("is_ai","=","no"),)))
        self.assertIn(b"NBV_ACHIEVEMENTS [?ROOT.NBVXGateX]", gate.LOG)
        self.assertEqual(gate.RULE_PATH, "common/nbv_achieves.txt")

    @unittest.skipUnless((GAME / "common/achievements.txt").is_file(), "Needs the reviewed game")
    def test_both_phases_and_all_298_rule_bodies(self):
        rules = package.verified_rules(GAME)
        result = gate.guard(rules)
        self.assertEqual(result.count(b"nbv_ae_rules_091 = yes"),596)
        self.assertEqual(result.count(b"else = { always = no }"),596)
        self.assertEqual(result.count(b"meta_trigger = { text = {"),596)
        for old, new in [(b"always = no",b"always = yes"),(b"ae_rules_091 = yes",b"ae_rules_091 = no"),
                         (b"achievement_has_joined_faction",b"other_flag"),(b"id = 3", b"id = 5")]:
            with self.subTest(change=old), self.assertRaises(ValueError):
                gate.verify_guard(rules, result.replace(old, new, 1))
        self.assertNotIn(b"set_global_flag", gate.LOG)
        self.assertNotIn(b"set_variable", gate.LOG)


if __name__ == "__main__":
    unittest.main()
