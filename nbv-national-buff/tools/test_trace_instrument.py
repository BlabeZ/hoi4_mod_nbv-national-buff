"""In-memory trace tests. Run with python -B tools/test_trace_instrument.py."""
import hashlib
import re
import unittest
from unittest.mock import patch

from build_source_bindings import VERIFIED_OUTER_IDEAS_EOF
from trace_instrument import instrument_file
from validate_mod import parse_script


IDEAS = "common/ideas/my_laws.txt"
TRAITS = "common/country_leader/my_cabinet.txt"
DYNAMIC = "common/dynamic_modifiers/my_policy.txt"
DECISIONS = "common/decisions/my_actions.txt"
KEY = "stability_factor"


class InstrumentTests(unittest.TestCase):
    def test_country_status_coefficients_use_engine_scaling(self):
        path = "common/modifiers/overhaul.txt"
        text = ("stability_good_modifier={ political_power_factor=0.145 } "
                "country_is_at_war={ political_power_factor=-0.05 } "
                "weather_rain_heavy={ political_power_factor=1 } "
                "war_support_bad_modifier={ valid_relation_trigger={always=yes} political_power_factor=5 }")
        patched, rows, issues = instrument_file(path, text, {"political_power_factor"})
        self.assertEqual([(r["source_type"], r["source_id"], r["value"]) for r in rows],
                         [("status", "stability_good_modifier", "0.145"),
                          ("status", "country_is_at_war", "-0.05")])
        self.assertEqual([r["reason"] for r in issues], ["conditional_status"])
        self.assertEqual(patched.count("hidden_modifier = {"), 2)
        self.assertTrue(patched.endswith(text[text.index("weather_"):]))
        self.assertIn(f'{rows[0]["mirror"]} = 0.145', patched)
        parse_script(patched)

    def check_unchanged(self, relative, text, reason=None):
        result, rows, issues = instrument_file(relative, text, {KEY})
        self.assertEqual(result, text)
        self.assertEqual(rows, [])
        if reason:
            self.assertIn(reason, {d["reason"] for d in issues})
        return issues

    def test_verified_vanilla_outer_eof_preserves_original_and_replays_budget(self):
        name = "common/ideas/SOV.txt"
        text = ("\ufeffideas = {\r\n country = {\r\n"
                "  law_a = { modifier = { stability_factor = -0.17 extra = 1 } }\r\n"
                "  other = { picture = pic }\r\n } # no outer closure")
        sha = hashlib.sha256(text.encode()).hexdigest()
        definitions = []
        with patch.dict(VERIFIED_OUTER_IDEAS_EOF, {name: {sha}}, clear=True):
            result, rows, issues = instrument_file(name, text, {KEY, "extra"}, definitions=definitions)
            self.assertEqual(issues, [])
            self.assertEqual(len(rows), 2)
            self.assertEqual([r["source_id"] for r in definitions], ["law_a", "other"])
            self.assertEqual({r["source_recovery"] for r in rows}, {"verified_vanilla_outer_ideas_eof_closure"})
            self.assertEqual({r["line"] for r in rows}, {3})
            parse_script(result[1:])
            self.assertTrue(result.startswith("\ufeffideas = {\r\n"))
            self.assertTrue(result.endswith("} # no outer closure\n}\n"))
            partial, kept, _ = instrument_file(name, text, {KEY, "extra"}, exclude_mirrors={rows[0]["mirror"]})
            self.assertEqual(kept, rows[1:])
            self.assertNotIn(rows[0]["mirror"], partial)
            parse_script(partial[1:])
            original, omitted, _ = instrument_file(name, text, {KEY, "extra"},
                                                   exclude_mirrors={r["mirror"] for r in rows})
            self.assertEqual((original, omitted), (text, []))
            definitions.clear()
            self.assertEqual(instrument_file(name, text, set(), definitions=definitions), (text, [], []))
            self.assertEqual(len(definitions), 2)
            for changed in [text + " ", text[1:], text.replace("\r\n", "\n")]:
                self.check_unchanged(name, changed, "parse_error")
            self.check_unchanged(IDEAS, text, "parse_error")
            _, normal, _ = instrument_file(name, text + "\n}", {KEY})
            self.assertNotIn("source_recovery", normal[0])

    def test_eof_allowlist_does_not_override_shape_check(self):
        name = "common/ideas/persia.txt"
        for text in ("ideas={country={bad={modifier={stability_factor=1}}",
                     "wrong={country={bad={modifier={stability_factor=1}}}",
                     "ideas={country={bad={modifier={stability_factor=}}}"):
            with self.subTest(text=text), patch.dict(
                    VERIFIED_OUTER_IDEAS_EOF, {name: {hashlib.sha256(text.encode()).hexdigest()}}, clear=True):
                definitions = []
                result, rows, issues = instrument_file(name, text, {KEY}, definitions=definitions)
                self.assertEqual((result, rows, definitions), (text, [], []))
                self.assertEqual(issues[0]["reason"], "parse_error")

    def test_preserves_bom_comments_quotes_lists_and_crlf(self):
        original = (
            '\ufeff# stability_factor = 11\r\nideas = {\r\n'
            '\tmy_special_law = { law = yes\r\n'
            '\t\tlaw_A = { name = visible_name\r\n'
            '\t\t\toptional_assets = { { icon = "} # stability_factor = 42 {" } }\r\n'
            '\t\t\tmodifier = {\r\n'
            '\t\t\t\tstability_factor = -0.010 # note\r\n'
            '\t\t\t}\r\n\t\t}\r\n\t}\r\n}\r\n')
        result, rows, issues = instrument_file(IDEAS, original, {KEY})
        self.assertEqual(issues, [])
        row, = rows
        self.assertRegex(row["mirror"], r"^nbv_trace_[a-f0-9]{20}$")
        self.assertEqual(row, dict(file=IDEAS, line=7, source_type="idea", source_id="law_A",
                                   name_loc_key="visible_name", value="-0.010", law=True,
                                   key=KEY, mirror=row["mirror"]))
        insertion = "\t\t\t\thidden_modifier = { " + row["mirror"] + " = -0.010 }\r\n"
        self.assertEqual(result.replace(insertion, ""), original)
        self.assertEqual(result.count(insertion), 1)
        parse_script(result[1:])
        self.check_unchanged(IDEAS, result, "existing_mirror")

    def test_same_line_only_direct_modifiers_get_mirrors(self):
        text = ('ideas={new_slot={a={available={stability_factor>0.1} '
                'modifier={stability_factor=0.1} on_add={set_variable={stability_factor=0.1}}} '
                'b={modifier={stability_factor=0.1}}}}')
        result, rows, issues = instrument_file(IDEAS, text, {KEY})
        self.assertEqual([r["source_id"] for r in rows], ["a", "b"])
        self.assertNotEqual(rows[0]["mirror"], rows[1]["mirror"])
        self.assertEqual(len(issues), 2)
        self.assertEqual(result.count("modifier={hidden_modifier = { nbv_trace_"), 2)
        self.assertEqual(re.sub(r"hidden_modifier = \{ nbv_trace_[a-f0-9]+ = 0\.1 \} ", "", result), text)
        parse_script(result)

    def test_trait_identity_stable_across_files_and_values(self):
        text = "@bonus = -.07 leader_traits = { special = { stability_factor = @bonus extra = +3 } }"
        result, rows, issues = instrument_file(TRAITS, text, {KEY, "extra"})
        self.assertFalse(issues)
        self.assertEqual([r["source_type"] for r in rows], ["trait", "trait"])
        self.assertEqual([r["value"] for r in rows], ["@bonus", "+3"])
        self.assertNotEqual(rows[0]["mirror"], rows[1]["mirror"])
        self.assertEqual(result.count("hidden_modifier"), 1)
        self.assertEqual(len(parse_script(result)[1].value[0].value[0].value), 2)
        self.assertIn(rows[0]["mirror"] + " = @bonus ", result)
        shifted = "\nleader_traits = { SPECIAL = { STABILITY_FACTOR = 0.2 } }"
        _, others, _ = instrument_file(r"common\country_leader\other.txt", shifted, {KEY})
        self.assertEqual(rows[0]["mirror"], others[0]["mirror"])
        _, dynamic, _ = instrument_file(DYNAMIC, "special={stability_factor=.1}", {KEY})
        self.assertNotEqual(rows[0]["mirror"], dynamic[0]["mirror"])

    def test_dynamic_retains_enable_and_native_values(self):
        text = ("custom_law = { enable = { has_idea = active_law } "
                "stability_factor = actual_effectiveness my_custom_gdp = global.last_year "
                "factory_output = -0.15 }")
        result, rows, issues = instrument_file(DYNAMIC, text, {KEY, "my_custom_gdp", "factory_output"})
        self.assertFalse(issues)
        self.assertEqual([r["value"] for r in rows], ["actual_effectiveness", "global.last_year", "-0.15"])
        self.assertEqual([r["source_type"] for r in rows], ["dynamic"] * 3)
        self.assertIn("enable = { has_idea = active_law }", result)
        self.assertNotIn("hidden_modifier", result)
        fields = {n.key: n.value for n in parse_script(result)[0].value}
        for row in rows:
            self.assertEqual(fields[row["mirror"]], fields[row["key"]])

    def test_only_literal_local_array_indices_are_copied_in_dynamics(self):
        for raw in ("MEX_effects_array^0", "MEX_effects_array^11"):
            text = f"trade={{ enable={{always=yes}} stability_factor={raw} }}"
            result, rows, issues = instrument_file(DYNAMIC, text, {KEY})
            row, = rows
            self.assertEqual(issues, [])
            self.assertEqual(row["value"], raw)
            self.assertEqual(result.replace(f'{row["mirror"]} = {raw} ', ""), text)
            parse_script(result)
            self.check_unchanged(TRAITS, f"leader_traits={{t={{stability_factor={raw}}}}}", "unsupported_value")
        for raw in ("arr^index", "arr^-1", "arr^+2", "arr^", "arr^0^1", "arr^1?0",
                    "FROM.arr^1", "arr^1.0", "arr^01", "yes^2", "event_target:who.arr^0"):
            with self.subTest(raw=raw):
                self.check_unchanged(DYNAMIC, f"trade={{stability_factor={raw}}}", "unsupported_value")

    def test_supported_decision_and_targeted_decision(self):
        direct = "modifier={stability_factor=0.01}"
        text = "category={normal={" + direct + "} target={state_target=yes " + direct + "}}"
        result, rows, issues = instrument_file(DECISIONS, text, {KEY})
        self.assertEqual([(r["source_type"], r["source_id"]) for r in rows], [("decision", "normal")])
        self.assertIn("target={state_target=yes " + direct, result)
        self.assertEqual(result.count("hidden_modifier"), 1)
        self.assertEqual(issues[0]["reason"], "targeted_decision")

    def test_preserves_single_hidden_block_and_rejects_ambiguous_blocks(self):
        body = "stability_factor=.1 goods=-2 hidden_modifier={ # } comment\n existing = .25 }"
        original = "ideas={slot={law_a={modifier={" + body + "}}}}"
        result, rows, issues = instrument_file(IDEAS, original, {KEY, "goods"})
        self.assertFalse(issues)
        self.assertEqual(result.count("hidden_modifier"), 1)
        self.assertEqual(len(rows), 2)
        group = "".join(f" {row['mirror']} = {row['value']}" for row in rows)
        self.assertEqual(result.replace(group, ""), original)
        self.assertIn("hidden_modifier={" + group, result)
        parse_script(result)
        self.check_unchanged(IDEAS, result, "existing_mirror")
        for suffix in ["hidden_modifier={} hidden_modifier={}", "hidden_modifier=no",
                       "hidden_modifier={ if={limit={always=no}} }"]:
            self.check_unchanged(TRAITS, "leader_traits={t={stability_factor=1 " + suffix + "}}",
                                 "ambiguous_hidden_modifier")

    def test_flat_hidden_direct_contributions_use_the_same_hidden_block(self):
        for relative, opening, closing in [
            (TRAITS, "leader_traits={t={", "}}"),
            (IDEAS, "ideas={laws={law=yes t={modifier={", "}}}}"),
            (DECISIONS, "category={t={modifier={", "}}}"),
        ]:
            with self.subTest(relative=relative):
                text = opening + "hidden_modifier={\n stability_factor=-.15# existing\n} goods=2 " + closing
                result, rows, issues = instrument_file(relative, text, {KEY, "goods"})
                self.assertFalse(issues)
                self.assertEqual(result.count("hidden_modifier"), 1)
                self.assertEqual({r["key"] for r in rows}, {KEY, "goods"})
                hidden, = [r for r in rows if r["key"] == KEY]
                self.assertEqual(hidden["line"], 2)
                self.assertEqual(hidden.get("law", False), relative == IDEAS)
                mirror = hidden["mirror"]
                self.assertIn(f"{mirror} = -.15", result)
                self.assertEqual(re.sub(r" nbv_trace_[a-f0-9]+ = [^ \r\n]+", "", result), text)
                parse_script(result)
                only, selected, _ = instrument_file(relative, text, {KEY})
                self.assertEqual(selected, [hidden])
                self.assertEqual(only.replace(f" {mirror} = -.15", ""), text)
                self.check_unchanged(relative, only, "existing_mirror")
                duplicate = opening + "STABILITY_FACTOR=1 hidden_modifier={stability_factor=2}" + closing
                self.check_unchanged(relative, duplicate, "duplicate_modifier_key")
                for block in ["if={always=yes} stability_factor=.15", "stability_factor=.15 x=unexpected value",
                              "stability_factor=.15 trigger={always=yes}"]:
                    self.check_unchanged(relative, opening + "hidden_modifier={" + block + "}" + closing)
        self.check_unchanged(DYNAMIC, "trade={hidden_modifier={stability_factor=1}}",
                             "outside_supported_direct_modifier")

    def test_unsupported_or_ambiguous_never_patches(self):
        direct = "modifier = { stability_factor = .1 }"
        fixtures = [
            (IDEAS, "ideas={slot={bad:id={" + direct + "}}}", "invalid_source_id"),
            (IDEAS, "ideas={slot={a={" + direct * 2 + "}}}", "ambiguous_modifier_block"),
            (IDEAS, "ideas={slot={a={" + direct + "} A={}}}", "duplicate_source_id"),
            (IDEAS, "ideas={slot={a={do_effect={always=yes}" + direct + "}}}",
             "conditional_or_malformed_source"),
            (IDEAS, "ideas={slot={a={targeted_modifier={stability_factor=.1}}}}",
             "ambiguous_modifier_block"),
            (TRAITS, 'leader_traits={a={stability_factor=".1"}}', "unsupported_assignment"),
            (TRAITS, "leader_traits={a={stability_factor=unknown}}", "unsupported_value"),
            (TRAITS, "@v=1 @v=2 leader_traits={a={stability_factor=@v}}", "unsupported_value"),
            (DYNAMIC, "x={stability_factor=0.1 STABILITY_FACTOR=0.2}", "duplicate_modifier_key"),
            (DYNAMIC, "x={stability_factor=FROM.unsupported}", "unsupported_value"),
            (DYNAMIC, "x={stability_factor=var?0}", "unsupported_value"),
            (DYNAMIC, "x={stability_factor=foo + 3}", "conditional_or_malformed_source"),
            (DYNAMIC, "x={stability_factor={base=3}}", "unsupported_assignment"),
            (DYNAMIC, "x={enable={stability_factor>0}}", "outside_supported_direct_modifier"),
            (DYNAMIC, "x={stability_factor=2} y={", "parse_error"),
            ("common/decisions/categories/a.txt", "category={a={" + direct + "}}", "unsupported_path"),
        ]
        for relative, text, reason in fixtures:
            with self.subTest(text=text):
                self.check_unchanged(relative, text, reason)

    def test_exclusion_rebuild_only_uses_requested_subset(self):
        text = "x={stability_factor=1 goods=2} y={stability_factor=3}"
        keys = {KEY, "goods"}
        _, initial, _ = instrument_file(DYNAMIC, text, keys)
        excluded = {initial[0]["mirror"], initial[-1]["mirror"]}
        result, rows, issues = instrument_file(DYNAMIC, text, keys, exclude_mirrors=excluded)
        self.assertEqual(rows, initial[1:2])
        self.assertEqual({r["mirror"] for r in issues if r["reason"] == "excluded_mirror"}, excluded)
        self.assertEqual(result, text.replace("goods=2", rows[0]["mirror"] + " = 2 goods=2"))

    def test_no_matches_and_invalid_keys(self):
        self.assertFalse(self.check_unchanged(DYNAMIC, "x={other=1} # stability_factor=2"))
        self.assertFalse(self.check_unchanged(IDEAS, "irrelevant = {"))
        text = "x={stability_factor=1}"
        for keys in [{KEY, KEY.upper()}, {KEY, "malformed id"}, {KEY, "nbv_trace_bad"}]:
            result, rows, issues = instrument_file(DYNAMIC, text, keys)
            self.assertEqual((result, rows), (text, []))
            self.assertEqual(issues[0]["reason"], "invalid_or_ambiguous_target_keys")

    def test_definitions_collect_objects_not_modifiers_or_only_successes(self):
        definitions = []
        first = ("ideas={slot={ law=yes A={modifier={stability_factor=.1 goods=1}} "
                 "B={modifier={stability_factor=0}} C={traits={special}} "
                 "D={do_effect={always=no} modifier={stability_factor=.02}} }}")
        keys = {KEY, "goods"}
        original = instrument_file(IDEAS, first, keys)
        self.assertEqual(instrument_file(IDEAS, first, keys, definitions=definitions), original)
        second = "ideas={some_other_slot={a={} A={modifier={other=1}}}}"
        self.assertEqual(instrument_file("common/ideas/b.txt", second, keys, definitions=definitions),
                         (second, [], []))
        self.assertEqual(definitions, [dict(source_type="idea", source_id=k) for k in "ABCDaA"])

    def test_definition_only_scan_handles_all_shapes_and_rejects_partial_parse(self):
        definitions = []
        for relative, text in [
            (TRAITS, "@bonus=.05 leader_traits={a={other=@bonus}}"),
            (DYNAMIC, "a={enable={always=yes} other=var}"),
            (DECISIONS, "category={a={available={always=no}}}"),
        ]:
            self.assertEqual(instrument_file(relative, text, set(), definitions=definitions),
                             (text, [], []))
        _, _, errors = instrument_file(DYNAMIC, "x={} y={", {KEY}, definitions=definitions)
        self.assertEqual(errors[0]["reason"], "parse_error")
        self.assertEqual(definitions, [dict(source_type=k, source_id="a") for k in
                                       ("trait", "dynamic", "decision")])


if __name__ == "__main__":
    unittest.main()
