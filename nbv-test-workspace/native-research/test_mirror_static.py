"""Cross-check captured evidence only. No installed game, disassembler or live profile."""
import json
from pathlib import Path
import unittest


def evidence(name):
    return json.loads((Path(__file__).parent / "evidence" / (name + ".json")).read_bytes())


def calls(trace):
    """Compare direct call sites and destinations, ignoring instruction layout and comments."""
    result = {}
    for pc, text in trace.items():
        parts = text.partition("#")[0].lower().split()
        if len(parts) == 2 and parts[0] == "call" and parts[1].startswith("0x"):
            result[int(pc, 16)] = int(parts[1], 16)
    return result


class MirrorStatic(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.roster = evidence("roster_lookup")
        cls.grid = evidence("grid_extension")
        cls.operations = evidence("operation_checks")

    def test_same_engine_build(self):
        digest = self.roster["executable_sha256"]
        self.assertRegex(digest, r"^[0-9a-f]{64}$")
        self.assertEqual(digest, self.grid["executable_sha256"])
        self.assertEqual(digest, self.operations["sha256"])

    def test_country_arrays_and_trigger_inventory(self):
        country = self.roster["country_variables"]
        self.assertEqual(country["documented"], country["explicit"] + country["trigger_generated"]
                         + sum(country["other_name_families"].values()))
        arrays = set(country["indexed"])
        self.assertEqual(len(arrays), 20)
        self.assertTrue({"researched_techs", "political_advisor", "high_command"} <= arrays)
        self.assertTrue(set(country["indexed_without_array_in_description"]) <= arrays)
        self.assertTrue(arrays.isdisjoint(country["index_read_without_count_test"]))
        excluded = self.roster["triggers"]["without_registration"]
        self.assertEqual(len(set(excluded.values())), 6)
        for trigger in ("CHasIdeaTrigger", "CAmountTakenIdeasTrigger", "CHasDynamicModifierTrigger"):
            self.assertTrue(any(trigger in name for name in excluded), trigger)

    def test_collection_count_and_iteration_cover_same_types(self):
        groups = self.roster["collections"]
        scopes = groups["scope_diagnostics"]
        sizes = scopes["GetSize"]["functions_by_type"]
        loops = scopes["[Parallel]ForEach"]["functions_by_type"]
        self.assertEqual(set(sizes), set(loops))
        self.assertEqual(len(sizes), 13)
        self.assertTrue({"country", "character", "project"} <= set(sizes))
        self.assertTrue(all(sizes[k] and loops[k] for k in sizes))
        operators = groups["country_size_cases"]
        self.assertEqual(set(operators), {"owned_states", "controlled_states", "country_and_all_subjects",
                                          "faction_members", "limit", "is_core_of", "is_not_core_of"})
        self.assertEqual(len({op["entry"] for op in operators.values()}), len(operators))

    def test_operation_lists_share_formatter_but_not_fields(self):
        routes = self.grid["routes"]
        checks = self.grid["checks"]
        zero = calls(self.operations["checks"]["tooltip_zero_values"])
        merged = calls(checks["country_and_assigned_operatives"])
        self.assertEqual(set(routes), {"risk_modifiers", "outcome_modifiers"})
        for key in ("token", "field", "handler"):
            self.assertEqual(len({r[key] for r in routes.values()}), 2, key)
        formatter = set(merged.items()) & set(zero.items())
        self.assertEqual(len(formatter), 1)
        _, target = formatter.pop()
        for key, route in routes.items():
            self.assertEqual(route["header"], "OPERATION_" + key.split("_")[0].upper() + "_HEADER")
            hits = {pc for pc, dest in calls(route["instructions"]).items() if dest == target}
            self.assertEqual(len(hits), 1, key)
            self.assertEqual(zero.get(hits.pop()), target, key)
        self.assertNotIn(target, calls(checks["occupation_law_only"]).values())

    def test_visibility_and_network_checks_remain_distinct(self):
        checks = self.operations["checks"]
        preview = calls(self.grid["checks"]["list_visibility_and_preview"])
        visible = calls(checks["visible_then_available"])
        self.assertTrue(visible and visible.items() <= preview.items())
        missing = set(checks["network_object_missing"].values())
        present = set(checks["network_present"].values())
        self.assertIn("OPERATION_VIEW_ERROR_INSUFFICIENT_NETWORK_STRENGTH", missing & present)
        self.assertIn("OPERATION_VIEW_ERROR_NO_OPERATIVE_ON_NETWORK", present - missing)
        self.assertIn("OPERATION_VIEW_ERROR_INSUFFICIENT_REQUIREMENTS", present - missing)
