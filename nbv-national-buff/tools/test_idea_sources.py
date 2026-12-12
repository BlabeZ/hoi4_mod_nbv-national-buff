"""Regressions for source loss caused by vanilla idea-file EOF wrappers.

Run: python tools/test_idea_sources.py
Tests use small fixtures; no installed game files are written.
"""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import build_source_bindings as source
from build_mod import source_label
from mod_source_overlay import OverlayRoot


class IndustrialConcernTests(unittest.TestCase):
    def fixture(self, ideas, *, other="", traits="", overlay=False):
        with tempfile.TemporaryDirectory() as directory:
            game = Path(directory)
            files = {
                "common/ideas/SOV.txt": "ideas={industrial_concern={" + ideas + "}}",
                "common/ideas/other.txt": "ideas={industrial_concern={" + other + "}}",
                "common/country_leader/traits.txt": "leader_traits={construction_company={"
                    "random=no railway_speed=.1 ai_will_do={factor=1}} " + traits + "}",
                "localisation/simp_chinese/companies.yml": 'l_simp_chinese:\n bureau: "国家建筑设计局"\n',
                "index.json": json.dumps({"records": [{"key": key} for key in ("speed", "railway_speed")]}),
            }
            for name, text in files.items():
                path = game / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(text, encoding="utf-8")
            root = OverlayRoot("mod", [game]) if overlay else game
            return source.build(root, game / "index.json")

    def test_variants_share_name_but_not_activation_or_trait_values(self):
        result = self.fixture(
            "bureau={traits={construction_company} modifier={speed=.05 custom_modifier_tooltip=more}} "
            "bureau_2={name=bureau traits={construction_company} research_bonus={industry=.2} "
            "targeted_modifier={tag=ABC speed=2} modifier={speed=.1}}",
            other="foreign={name=bureau modifier={speed=99}}")
        self.assertFalse(result["by_modifier"]["railway_speed"])
        rows = result["by_modifier"]["speed"]
        self.assertEqual([(r["name_loc_key"], r["activation_script"], r["value"]) for r in rows],
                         [("bureau", "has_idea = bureau", .05), ("bureau", "has_idea = bureau_2", .1)])
        self.assertEqual(source_label(rows[0]), ("工业企业", "Industrial concern"))
        self.assertEqual(result["statistics"]["excluded_by_reason"], {"category_not_adapted": 1})

    def test_conflicting_unknown_and_conditional_companies_are_rejected(self):
        for body in ("traits={construction_company} modifier={railway_speed=.2}",
                     "traits={unverified} modifier={speed=.1}",
                     "traits={construction_company construction_company} modifier={speed=.1}",
                     "traits={construction_company} traits={} modifier={speed=.1}",
                     "do_effect={always=yes} modifier={speed=.1}",
                     "modifier={speed=.1 conditional_modifier={speed=.2}}",
                     "modifier={speed=.1 SPEED=.2}", "modifier={speed=.1} modifier={speed=.2}",
                     "modifier={speed=variable}", "modifier={speed=0}"):
            with self.subTest(body=body):
                self.assertEqual(self.fixture("bureau={" + body + "}")["statistics"]["binding_count"], 0)

    def test_disputed_id_trait_and_overlay_are_not_imported(self):
        company = "bureau={traits={construction_company} modifier={speed=.05}}"
        for options in (dict(other="BUREAU={}"), dict(traits="Construction_Company={}"), dict(overlay=True)):
            with self.subTest(options=options):
                self.assertEqual(self.fixture(company, **options)["statistics"]["binding_count"], 0)


class IdeaSourceRecoveryTests(unittest.TestCase):
    filename = "common/ideas/SOV.txt"
    fixture = """ideas = {
 country = {
  trotskyite_plot_nsb = {
   name = trotskyite_plot
   allowed = { always = no }
   modifier = { stability_factor = -0.2 political_power_factor = -0.15 }
  }
  SOV_politicized_military = {
   modifier = { army_core_defence_factor = 0.03 command_abilities_cost_factor = 0.1 }
  }
 }
"""

    @staticmethod
    def digest(text):
        return hashlib.sha256(text.encode("utf-8")).hexdigest()

    def recover(self, text, approved=None, filename=None):
        sha = self.digest(text)
        allowlist = {self.filename: {self.digest(approved if approved is not None else text)}}
        with patch.dict(source.VERIFIED_OUTER_IDEAS_EOF, allowlist, clear=True):
            return source.parse_idea_file(text, filename or self.filename, sha)

    def test_exact_audited_outer_eof_recovers_and_reports(self):
        tree, recovery = self.recover(self.fixture)
        self.assertEqual(tree[0].key, "ideas")
        self.assertEqual([idea.key for idea in tree[0].value[0].value],
                         ["trotskyite_plot_nsb", "SOV_politicized_military"])
        self.assertEqual(recovery["appended_closing_braces"], 1)
        self.assertFalse(recovery["source_files_modified"])

    def test_correctly_closed_file_stays_strict_and_unmodified(self):
        tree, recovery = self.recover(self.fixture + "}\n")
        self.assertEqual(tree[0].key, "ideas")
        self.assertIsNone(recovery)

    def test_unknown_file_and_changed_content_fail_closed(self):
        with self.assertRaises(source.ParseError):
            self.recover(self.fixture, filename="common/ideas/third_party.txt")
        with self.assertRaises(source.ParseError):
            self.recover(self.fixture + "# changed\n", approved=self.fixture)

    def test_unclosed_inner_block_is_not_repaired(self):
        # Even with a test-approved hash, two unmatched wrappers are refused.
        with self.assertRaises(source.ParseError):
            self.recover("ideas = { country = { test = { modifier = {} }")

    def test_other_syntax_errors_are_not_repaired(self):
        for text in ("ideas = { country = { test = { modifier = } }",
                     "ideas = { country = {} }}", "other = { country = {}"):
            with self.subTest(text=text), self.assertRaises(source.ParseError):
                self.recover(text)

    def test_recovered_ideas_reach_bindings_without_changing_values(self):
        with tempfile.TemporaryDirectory() as directory:
            game = Path(directory)
            idea = game / self.filename
            idea.parent.mkdir(parents=True)
            idea.write_text(self.fixture, encoding="utf-8")
            loc = game / "localisation/simp_chinese/fixture.yml"
            loc.parent.mkdir(parents=True)
            loc.write_text('l_simp_chinese:\n trotskyite_plot: "托洛茨基的阴谋？"\n'
                           ' SOV_politicized_military: "政治化的军队"\n', encoding="utf-8")
            index = game / "index.json"
            keys = {"stability_factor": -0.2, "political_power_factor": -0.15,
                    "army_core_defence_factor": 0.03, "command_abilities_cost_factor": 0.1}
            index.write_text(json.dumps({"records": [{"key": key} for key in keys]}),
                             encoding="utf-8")
            before = idea.read_bytes()
            with patch.dict(source.VERIFIED_OUTER_IDEAS_EOF,
                            {self.filename: {source.digest(idea)}}, clear=True):
                result = source.build(game, index)
            self.assertEqual(result["statistics"]["parse_failure_count"], 0)
            self.assertEqual(result["statistics"]["verified_eof_recovery_count"], 1)
            self.assertEqual(result["statistics"]["binding_count"], 4)
            for key, value in keys.items():
                binding, = result["by_modifier"][key]
                self.assertEqual(binding["value"], value)
                self.assertEqual(binding["activation_script"], f'has_idea = {binding["source_id"]}')
                self.assertNotIn("领袖", binding["name_zh"])
            self.assertEqual(idea.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
