"""Regression checks for source queries against replaced total-conversion data.

These checks prove that invalid vanilla identifiers stay in deferred text and
that every entry point has a rejecting gate. They do not emulate Clausewitz;
the ideology array and the deferred trigger still require engine smoke tests.
"""
from pathlib import Path
import re
import unittest

from build_mod import source_trigger, SOURCE_GATES, source_compatibility_script
from validate_mod import children, one, parse_script, script_signature


ROOT = Path(__file__).resolve().parents[1]
VANILLA_IDEOLOGIES = {"fascism", "democratic", "communism", "neutrality"}
GATE = "nbv_vanilla_sources_available"


def protected_payload(trigger):
    """Reject eager source evaluation, missing gates and an implicit true skip."""
    if not isinstance(trigger.value, list):
        raise ValueError("source trigger must be a block")
    if [entry.key for entry in trigger.value] != ["if", "else"]:
        raise ValueError("every source trigger requires an explicit if/else")
    conditional, fallback = trigger.value
    if [entry.key for entry in conditional.value] != ["limit", "meta_trigger"]:
        raise ValueError("only a gate and deferred source may be inside if")
    limit, deferred = conditional.value
    if len(limit.value) != 1 or limit.value[0].key not in SOURCE_GATES.values() or limit.value[0].value != "yes":
        raise ValueError("source gate must be the safe dataset check")
    if len(fallback.value) != 1 or fallback.value[0].key != "always" or fallback.value[0].value != "no":
        raise ValueError("unavailable dataset must reject the source")
    if len(deferred.value) != 1 or deferred.value[0].key != "text":
        raise ValueError("source predicate must stay within deferred text")
    payload = deferred.value[0].value
    if isinstance(payload, str):
        payload = parse_script(payload)
    if not isinstance(payload, list) or not payload:
        raise ValueError("source payload is empty")
    return payload


class SourceCompatibilityTests(unittest.TestCase):
    def test_generator_wraps_original_runtime_calculations_without_changing_them(self):
        body = ("AND = { has_dynamic_modifier = removed_dynamic check_variable = { ROOT.example > 0 } }\n"
                "set_temp_variable = { nbv_source_value_1 = ROOT.example }\n"
                "multiply_temp_variable = { nbv_source_value_1 = 0.1 }\n"
                "OR = { check_variable = { nbv_source_value_1 > 0 } check_variable = { nbv_source_value_1 < 0 } }")
        payload = protected_payload(parse_script("trigger = { " + source_trigger(body) + " }")[0])
        self.assertEqual([script_signature(entry) for entry in payload],
                         [script_signature(entry) for entry in parse_script(body)])

    def test_guard_rejects_eager_and_incomplete_forms(self):
        # These represent the original crash path, a leaf-only fix, and an
        # unsafe reliance on implicit AND short circuit or skipped-if success.
        for body in (
            "has_country_leader_with_trait = adventurous_daredevil",
            "OR = { has_idea = removed_idea has_country_leader_with_trait = removed_trait }",
            f"{GATE} = yes has_country_leader_with_trait = removed_trait",
            f"if = {{ limit = {{ {GATE} = yes }} meta_trigger = {{ text = {{ has_idea = removed_idea }} }} }}",
            f"if = {{ limit = {{ {GATE} = yes has_idea = removed_idea }} meta_trigger = {{ text = {{ always = yes }} }} }} else = {{ always = no }}",
        ):
            with self.subTest(body=body), self.assertRaises(ValueError):
                protected_payload(parse_script("trigger = { " + body + " }")[0])

    def test_guard_preserves_leaf_and_group_payloads(self):
        for predicate in (
            "has_country_leader_with_trait = adventurous_daredevil",
            "OR = { has_idea = removed_idea has_dynamic_modifier = removed_dynamic }",
        ):
            body = (f"trigger = {{ if = {{ limit = {{ {GATE} = yes }} "
                    "meta_trigger = { text = { " + predicate + " } } } else = { always = no } }")
            payload = protected_payload(parse_script(body)[0])
            self.assertEqual(payload[0].key, parse_script(predicate)[0].key)

    def test_every_generated_source_entry_point_is_guarded(self):
        path = ROOT / "common/scripted_localisation/nbv_source_localisation.txt"
        text = path.read_text(encoding="utf-8-sig")
        leaf_count = group_count = branch_count = 0
        # Parse each definition independently to avoid retaining the very large
        # source tree alongside the validator's own tree during a test run.
        starts = list(re.finditer(r"(?m)^defined_text\s*=\s*\{", text))
        self.assertTrue(starts, "missing generated source definitions")
        for index, match in enumerate(starts):
            end = starts[index + 1].start() if index + 1 < len(starts) else len(text)
            block = parse_script(text[match.start():end])[0]
            name = one(block.value, "name").value
            if re.fullmatch(r"NBVSource\d+", name):
                leaf_count += 1
            elif name.startswith("NBVSourceGroup"):
                group_count += 1
            else:
                continue
            branches = children(block.value, "text")
            self.assertGreaterEqual(len(branches), 2, name)
            self.assertEqual(one(branches[-1].value, "localization_key").value, "nbv_empty_text", name)
            self.assertFalse(children(branches[-1].value, "trigger"), name)
            for branch in branches[:-1]:
                try:
                    protected_payload(one(branch.value, "trigger"))
                except ValueError as error:
                    self.fail(f"{name}: {error}")
                branch_count += 1
        self.assertGreater(leaf_count, 0)
        self.assertGreater(group_count, 0, "group predicates must be covered as well as leaves")
        self.assertGreaterEqual(branch_count, leaf_count + group_count)

    def test_dataset_gate_uses_registered_array_tokens_only(self):
        gates = []
        for path in (ROOT / "common/scripted_triggers").glob("*.txt"):
            gates.extend(entry for entry in parse_script(path.read_text(encoding="utf-8-sig"))
                         if entry.key == GATE)
        self.assertEqual(len(gates), 1)
        gate = gates[0]
        # No direct has_government or ideology-database dereference is allowed:
        # the queried vanilla ideology objects do not exist in Kaiserreich.
        self.assertTrue(all(entry.key == "is_in_array" for entry in gate.value[:4]))
        found = set()
        for entry in gate.value[:4]:
            self.assertEqual(one(entry.value, "array").value, "global.ideology_groups")
            token = one(entry.value, "value").value
            self.assertTrue(token.startswith("token:"))
            found.add(token[len("token:"):])
        self.assertEqual(found, VANILLA_IDEOLOGIES)
        self.assertEqual(len(gate.value), len(VANILLA_IDEOLOGIES) + 1)
        self.assertEqual(gate.value[-1].key, 'NOT')
        tokens = (ROOT / "common/synchronized_dynamic_tokens/nbv_tokens.txt").read_text(encoding="utf-8-sig")
        registered = {line.split("#", 1)[0].strip() for line in tokens.splitlines()}
        self.assertTrue(VANILLA_IDEOLOGIES.issubset(registered))

    def test_profiles_are_exclusive_and_unknown_or_mixed_markers_fail_closed(self):
        from major_mod_profiles import MARKERS
        gates = {node.key: node.value for node in parse_script(source_compatibility_script())}
        def evaluate(nodes, tech, ideology):
            def node_value(node):
                if node.key == 'is_in_array':
                    group = ideology if one(node.value, 'array').value == 'global.ideology_groups' else tech
                    return one(node.value, 'value').value.removeprefix('token:') in group
                if node.key == 'OR':
                    return any(node_value(child) for child in node.value)
                if node.key == 'NOT':
                    return not evaluate(node.value, tech, ideology)
                return evaluate(gates[node.key], tech, ideology) == (node.value == 'yes')
            return all(node_value(node) for node in nodes)
        cases = [(set(), VANILLA_IDEOLOGIES, {'vanilla'}),
                 (set(MARKERS['kr']), set(), {'kr', 'kr_shared'}),
                 (set(MARKERS['kr'] + MARKERS['lkmt']), set(), {'kr_lkmt', 'kr_shared'}),
                 (set(MARKERS['kx']), set(), {'kx', 'kx_shared'}),
                 (set(MARKERS['kx'] + MARKERS['kxx']), set(), {'kx_kxx', 'kx_shared'}),
                 (set(MARKERS['kx']) | {MARKERS['kxx'][0]}, set(), set()),
                 (set(MARKERS['kr']) | {MARKERS['lkmt'][0]}, set(), set()),
                 (set(MARKERS['kx']) | {MARKERS['kr'][0]}, set(), set()),
                 (set(MARKERS['eaw']), VANILLA_IDEOLOGIES, set()),
                 (set(MARKERS['kr'] + MARKERS['kx']), set(), set()),
                 ({MARKERS['kr'][0]}, VANILLA_IDEOLOGIES, set())]
        for tech, ideology, expected in cases:
            self.assertEqual({name for name, gate in SOURCE_GATES.items() if evaluate(gates[gate], tech, ideology)}, expected)

    def test_totals_snapshot_engine_reads_without_summing_sources(self):
        import json
        registry = json.loads((ROOT / 'tools/data/metric-index.json').read_text(encoding='utf-8'))['records']
        effects = parse_script((ROOT / 'common/scripted_effects/nbv_effects.txt').read_text(encoding='utf-8'))
        capture = next(node for node in effects if node.key == 'nbv_capture_totals')
        assignments = {node.value[0].key: node.value[0].value for node in capture.value if node.key == 'set_variable'}
        for row in registry:
            self.assertEqual(assignments[f"nbv_snapshot_total_{row['id']}"], f"ROOT.modifier@{row['key']}")
        for language in ("simp_chinese", "english"):
            text = (ROOT / f"localisation/{language}/nbv_l_{language}.yml").read_text(encoding="utf-8-sig")
            totals = re.findall(r'^ nbv_row_value_(\d+):\d+ "([^"\r\n]*)"$', text, re.MULTILINE)
            self.assertEqual(len(totals), 559, language)
            for ident, value in totals:
                self.assertRegex(value, r"^\[\?nbv_snapshot_total_" + ident + r"\|[^\]]+\]$", f"{language}:{ident}")


if __name__ == "__main__":
    unittest.main()
