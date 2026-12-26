"""End-to-end tests with local, disposable mod directories. No running game."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import build_trace_patch as builder
from build_backend import PAGES
from validate_mod import parse_script


class TraceBuildTest(unittest.TestCase):
    def test_cross_file_balance_duplicates_rejected_even_without_a_matching_modifier(self):
        original = "balance = { range = { id = tier min = 0 max = 1 modifier = { stability_factor = 0.1 } } }"
        self.put(self.game / "common/bop/base.txt", original)
        for i, other in enumerate(("", "balance = { }", "other = { range = { id = tier } }")):
            with self.subTest(other=other):
                self.put(self.source / "common/bop/more.txt", other)
                dest = self.root / f"balance-{i}"
                result = builder.build(*self.args, dest)
                rows = [r for r in result["rows"] if r["source_type"] == "power_balance"]
                self.assertEqual([r["source_id"] for r in rows], [] if other else ["tier"])
                self.assertEqual((dest / "common/bop/base.txt").exists(), not other)
                self.assertEqual(result, builder.verify(*self.args, dest))

    def test_additional_metrics_use_separate_ids_units_and_pages(self):
        registry = builder.catalog({}, [])
        keys = ("naval_morale_factor", "experience_gain_air", "unit_artillery_brigade_design_cost_factor")
        self.assertEqual([registry[k]["fmt"] for k in keys], ["+=%1", "+=2", "-=%2"])
        self.assertEqual(len({r["id"] for r in registry.values()}), len(registry))
        layout = builder.viewer_layout([], registry, [registry[k] for k in keys])
        self.assertEqual({r["category"] for r in layout}, {"海军", "空军", "陆军"})
        self.assertTrue(all(r["grid_columns"] == 4 for r in layout))

    def test_priority_is_rank_only_and_part_of_the_input_receipt(self):
        self.put(self.source / 'common/ideas/more.txt',
                 'ideas={country={ unprefixed={ modifier={ stability_factor=0.1 } } } }')
        history = self.put(self.source / 'history/countries/EQS - Equestria.txt',
                           'add_ideas = { unprefixed } # abc\n')
        result = builder.build(*self.args, self.dest, limit=1, country='eqs')
        self.assertEqual([r['source_id'] for r in result['rows']], ['unprefixed'])
        self.assertEqual(result['country'], 'EQS')
        self.assertEqual(result['selection']['over_budget'], 3)
        self.assertFalse((self.dest / 'history').exists())
        self.assertEqual(result, builder.verify(*self.args, self.dest))
        self.put(history, 'add_ideas = { abc }')
        with self.assertRaisesRegex(ValueError, '重建'):
            builder.verify(*self.args, self.dest)
        with self.assertRaisesRegex(ValueError, '国家代码'):
            builder.build(*self.args, self.root / 'other-priority', limit=1, country='../')

    def put(self, file, text):
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(text.encode("utf8"))
        return file

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.profile = self.root / "profile"
        self.source = self.root / "other"
        self.game = self.root / "game"
        self.dest = self.root / "patch"
        self.order = self.put(self.profile / "dlc_load.json", '{"enabled_mods":["mod/first.mod"]}')
        self.put(self.profile / "mod/first.mod", f'name="First"\npath="{self.source.as_posix()}"')
        self.put(self.game / "common/ideas/overwritten.txt",
                 "ideas = { country = { ignored = { modifier = { stability_factor = 0.95 } } } }")
        self.put(self.game / "common/modifier_definitions/extra.txt",
                 "new_metric={ value_type=percentage precision=1 category=country }")
        self.file = self.put(self.source / "common/ideas/overwritten.txt",
                             "\ufeffideas = { new_slot = { law=yes abc={ modifier={ stability_factor=0.07 "
                             "new_metric=0.24 } } } }\r\n")
        self.put(self.source / "common/dynamic_modifiers/d.txt",
                 "policy={ enable={ always=yes } new_metric=policy_score }")
        self.put(self.source / "localisation/english/names.yml",
                 '\ufeffl_english:\n abc:0 "Sample law"\n policy:0 "[UntrustedFunction]"\n')
        self.args = (self.game, self.profile, self.order)

    def test_discovery_preserves_inputs_and_tracks_engine_values(self):
        before = self.file.read_bytes()
        result = builder.build(*self.args, self.dest)
        self.assertEqual(len(result["rows"]), 3)
        self.assertEqual({r["key"] for r in result["metrics"]}, {"new_metric", "stability_factor"})
        self.assertEqual(before, self.file.read_bytes())
        self.assertEqual(result, builder.verify(*self.args, self.dest))
        self.assertIn('"First"', (self.dest / "descriptor.mod").read_text())
        self.assertNotIn("remote_file_id", (self.dest / "descriptor.mod").read_text())
        names = (self.dest / "localisation/english/nbvt_trace_l_english.yml").read_text("utf-8-sig")
        self.assertIn("Sample law", names)
        self.assertIn("Law · Sample law", names)
        self.assertIn("Tracking 2 / 2 candidates", names)
        self.assertIn("Nonzero total. No active source identified.", names)
        self.assertIn("Zero total with active sources.", names)
        triggers = (self.dest / "common/scripted_triggers/nbv_triggers.txt").read_text()
        for metric in result["metrics"]:
            self.assertIn(f"nbvt_active_{metric['id']} = {{", triggers)
        effects = (self.dest / "common/scripted_effects/nbv_effects.txt").read_text()
        script = (self.dest / "common/scripted_localisation/nbvt_trace.txt").read_text()
        self.assertNotIn("ROOT.modifier@", triggers + names + script)
        for row in result["rows"]:
            self.assertEqual(effects.count(f"{row['snapshot']} = ROOT.modifier@{row['mirror']} }}"), 1)
        self.assertIn("Dynamic modifier · policy", names)
        self.assertIn("Tracking only, not added · New metric", names)
        self.assertIn("hidden_modifier = {", (self.dest / "common/ideas/overwritten.txt").read_text())
        self.assertNotIn("[UntrustedFunction]", names)
        self.assertNotIn("ignored", names)
        for row in result["rows"]:
            self.assertIn(row["snapshot"] + " = 0", script)
            self.assertIn(row["mirror"], (self.dest / row["file"]).read_text())
        for path in self.dest.rglob("*"):
            if path.suffix.lower() in (".txt", ".gui", ".mod") and "synchronized_dynamic_tokens" not in path.parts:
                parse_script(path.read_text("utf-8-sig"), str(path))
        self.assertFalse((self.profile / "mod/nbv_trace_patch.mod").exists())
        with self.assertRaises(FileExistsError):
            builder.build(*self.args, self.dest)
        self.put(self.file, "# revised")
        with self.assertRaisesRegex(ValueError, "重建"):
            builder.verify(*self.args, self.dest)

    def test_zero_literals_do_not_use_space_or_count_as_recurring_sources(self):
        literals = ["0.", ".00", "-00.000", "+0", "0e4", "-.0e-2", "0.010"]
        self.put(self.source / "common/ideas/zero.txt", "ideas = { country = { " + " ".join(
            f"case_{i} = {{ modifier = {{ stability_factor = {v} }} }}" for i, v in enumerate(literals)
        ) + " } }")
        manifest = builder.build(*self.args, self.dest)
        self.assertEqual(manifest["candidate_counts"]["stability_factor"], 2)
        self.assertEqual({r["value"] for r in manifest["rows"]},
                         {"0.07", "0.010", "0.24", "policy_score"})

    def test_tech_uses_current_research_without_overwriting_scripts_or_using_budget(self):
        source = self.put(self.source / "common/technologies/industry.txt",
                          "technologies = { instant_construction = { production_speed_buildings_factor = 0.05 } }")
        result = builder.build(*self.args, self.dest, limit=1)
        self.assertEqual(result["selection"]["technology_checks"], 1)
        self.assertEqual(result["selection"]["passive_keys"], 1)
        self.assertFalse((self.dest / "common/technologies").exists())
        tech, = [r for r in result["rows"] if r["source_type"] == "technology"]
        self.assertEqual(len({r["function"] for r in result["rows"]}), len(result["rows"]))
        for path in ("common/modifier_definitions/nbvt_trace.txt", "common/synchronized_dynamic_tokens/nbvt_trace.txt"):
            self.assertNotIn(tech["mirror"], (self.dest / path).read_text())
        self.assertIn("instant_construction",
                      (self.dest / "common/synchronized_dynamic_tokens/nbvt_trace.txt").read_text().splitlines())
        for path in ("common/scripted_triggers/nbv_triggers.txt", "common/scripted_localisation/nbvt_trace.txt"):
            text = (self.dest / path).read_text()
            parse_script(text)
            self.assertNotIn("has_tech", text)
            self.assertNotIn("researched_techs", text)
        capture = (self.dest / "common/scripted_effects/nbv_effects.txt").read_text()
        self.assertIn("has_tech = instant_construction", capture)
        self.assertIn("researched_techs", capture)
        names = (self.dest / "localisation/simp_chinese/nbvt_trace_l_simp_chinese.yml").read_text("utf-8-sig")
        self.assertIn("科技 · instant_construction §G+5.00%§!", names)
        self.put(source, "technologies = {}")
        with self.assertRaisesRegex(ValueError, "重建"):
            builder.verify(*self.args, self.dest)

    def test_filtered_mirrors_and_output_tampering(self):
        manifest = builder.build(*self.args, self.dest, ["new_metric"], 1, ["policy"])
        self.assertEqual(manifest["rows"][0]["source_id"], "policy")
        self.assertFalse((self.dest / "common/ideas/overwritten.txt").exists())
        self.put(self.dest / "common/unexpected.txt", "test")
        with self.assertRaisesRegex(ValueError, "补丁文件"):
            builder.verify(*self.args, self.dest)

    def test_full_grid_with_partial_tracking_and_custom_categories(self):
        self.put(self.source / "common/modifier_definitions/extra_metrics.txt",
                 "air_from_sea={ category=country category=naval } "
                 "annual_gdp_growth_factor={ category=country }")
        self.put(self.source / "common/ideas/extras.txt",
                 "ideas={ my_laws={ extra={ modifier={ air_from_sea=1 annual_gdp_growth_factor=0.02 } } } }")
        report = builder.build(*self.args, self.dest, all_metrics=True)
        layout = report["layout"]
        self.assertEqual(list(dict.fromkeys(r["category"] for r in layout)), PAGES)
        self.assertEqual(len({r["id"] for r in layout}), 531)
        fields = ("id", "key", "category", "display_priority_band", "grid_columns")
        def signature(rows):
            return [tuple(r[k] for k in fields) for r in rows]
        base = [r for r in layout if r["placement"] == "layout"]
        self.assertEqual(signature(base), signature(builder.load_display_records()))
        self.assertEqual(sum(r["grid_columns"] == 3 for r in base), 176)
        self.assertEqual(sum(r["grid_columns"] == 4 for r in base), 352)
        for key, page, reason in (("air_from_sea", "海军", "category"),
                                  ("annual_gdp_growth_factor", "工业", "key"),
                                  ("new_metric", "政治", "fallback")):
            last = [r for r in layout if r["category"] == page][-1]
            self.assertEqual((last["key"], last["placement"], last["display_priority_band"],
                              last["grid_columns"]), (key, reason, "low", 4))
        names = (self.dest / "localisation/simp_chinese/nbvt_trace_l_simp_chinese.yml").read_text("utf-8-sig")
        for band, cols in (("high", 3), ("low", 4)):
            for col in range(1, cols + 1):
                self.assertIn(f'nbv_{band}_tooltip_{col}:0 "[NBV{band.title()}Tooltip{col}]"', names)
        self.assertNotIn("ROOT.modifier@", names)
        self.assertIn("此项尚未接入来源明细", names)
        self.assertIn("[NBVTSource", names)
        for row in layout:
            self.assertIn(f'nbv_row_value_{row["id"]}:0 "[?nbv_snapshot_total_{row["id"]}|{row["fmt"]}]"', names)

    def test_old_standalone_view_requires_rebuilding(self):
        self.put(self.dest / builder.MANIFEST, '{"schema":1}')
        with self.assertRaisesRegex(ValueError, "重建"):
            builder.verify(*self.args, self.dest)

    def test_slim_view_keeps_common_and_meaningful_sources_before_applying_limit(self):
        other = next(r["key"] for r in builder.load_display_records() if r["display_priority_band"] == "low")
        self.put(self.source / "common/ideas/unused.txt",
                 "ideas={rare_slot={ rare_one={ modifier={ " + other + "=0.25 } } } }")
        result = builder.build(*self.args, self.dest, limit=3)
        self.assertEqual(result["selection"]["omitted"][other], "rare")
        self.assertEqual(result["selection"]["raw_candidates"], 4)
        self.assertEqual(result["selection"]["eligible_candidates"], 3)
        self.assertEqual(result["selection"]["fully_traced"], 2)
        self.assertNotIn(other, {r["key"] for r in result["layout"]})
        self.assertEqual(sum(r["grid_columns"] == 3 for r in result["layout"]), 176)
        self.assertFalse((self.dest / "common/ideas/unused.txt").exists())
        self.assertIn("new_metric", {r["key"] for r in result["layout"]})
        explicit = builder.build(*self.args, self.root / "targeted", keys=[other])
        self.assertEqual(explicit["selection"]["included"][other], "requested")
        self.assertEqual(explicit["rows"][0]["source_id"], "rare_one")

    def test_no_matching_secondary_entry_still_builds_a_snapshot_view(self):
        self.put(self.file, "ideas={ rare={ n={ modifier={ new_metric=0.0001 } } } }")
        self.put(self.source / "common/dynamic_modifiers/d.txt", "")
        result = builder.build(*self.args, self.dest)
        self.assertEqual(result["selection"]["omitted"]["new_metric"], "small_percent")
        self.assertEqual(result["rows"], [])
        self.assertTrue(result["layout"])
        self.assertEqual(result, builder.verify(*self.args, self.dest))

    def test_cross_file_collision_and_partial_file(self):
        self.put(self.source / "common/ideas/second.txt",
                 "ideas={other_slot={abc={modifier={stability_factor=0.02}}}}")
        manifest = builder.build(*self.args, self.dest)
        self.assertEqual(manifest["skipped"]["duplicate_definition"], 3)
        self.assertEqual({row["key"] for row in manifest["rows"]}, {"new_metric"})
        self.assertFalse((self.dest / "common/ideas/overwritten.txt").exists())

    def test_duplicate_without_selected_key_is_also_skipped(self):
        self.put(self.source / "common/ideas/second.txt", "ideas={other_slot={ABC={cost=20}}}")
        manifest = builder.build(*self.args, self.dest, ["new_metric"])
        self.assertEqual(manifest["skipped"]["duplicate_definition"], 1)
        self.assertEqual([r["source_id"] for r in manifest["rows"]], ["policy"])

    def test_never_copies_a_disputed_file(self):
        other = self.root / "second"
        self.put(self.profile / "mod/second.mod", f'name="Second"\npath="{other.as_posix()}"')
        self.put(self.order, '{"enabled_mods":["mod/first.mod","mod/second.mod"]}')
        self.put(other / "common/ideas/overwritten.txt",
                 "ideas={slot={test_law={modifier={stability_factor=0.17}}}}")
        manifest = builder.build(*self.args, self.dest)
        self.assertEqual(manifest["skipped"]["ambiguous_source_file"], 1)
        self.assertFalse((self.dest / "common/ideas/overwritten.txt").exists())
        self.assertEqual([r["source_id"] for r in manifest["rows"]], ["policy"])

    def test_builtins_and_custom_tokens_are_case_insensitive(self):
        self.put(self.source / "common/modifier_definitions/other.txt",
                 "STABILITY_FACTOR={ value_type=percentage category=country }")
        manifest = builder.build(*self.args, self.dest)
        self.assertEqual({r["key"] for r in manifest["rows"]}, {"new_metric", "stability_factor"})

    def test_default_portfolio_includes_traits_dynamics_and_decisions(self):
        self.put(self.source / "common/ideas/laws.txt", "ideas={laws={law=yes " +
                 " ".join(f"law{i}={{modifier={{new_metric=0.2}}}}" for i in range(100)) + "}}")
        self.put(self.source / "common/country_leader/minister.txt",
                 "leader_traits={minister={new_metric=0.35}}")
        self.put(self.source / "common/decisions/choice.txt",
                 "slot={choice={modifier={new_metric=0.10}}}")
        manifest = builder.build(*self.args, self.dest, limit=16)
        self.assertEqual({r["source_type"] for r in manifest["rows"]}, {"trait", "idea", "decision", "dynamic"})
        self.assertEqual(len(manifest["rows"]), 16)

    def test_rejects_protected_and_stale_destinations(self):
        for root in (self.source, self.profile, self.game):
            with self.assertRaises(ValueError):
                builder.build(*self.args, root / "new_patch")
            self.assertFalse((root / "new_patch").exists())
        with self.assertRaises(ValueError):
            builder.build(*self.args, self.dest, ["nonexistent"])
        first = builder.scan_playset(*self.args)
        with patch.object(builder, "scan_playset", side_effect=[first, ({}, {}, {"sha256":"changed"})]):
            with self.assertRaisesRegex(ValueError, "输入变动"):
                builder.build(*self.args, self.dest)
        self.assertFalse(self.dest.exists())


if __name__ == "__main__":
    unittest.main()
