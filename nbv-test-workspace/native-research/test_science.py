"""Structural tests for the science UI. Build both versions in memory, with no local game."""
import re
import unittest

import build_guide
import build_preview
import build_science as mod
from test_preview import EVENT, LANG, WINDOW, assignments, block
from validate_mod import children, parse_script


HOOK = "common/on_actions/nbc_projects.txt"


def tree(entries):
    """Compare script syntax independent of whitespace and line numbers. Keep duplicate keys."""
    return [(e.key, e.op, tree(e.value) if isinstance(e.value, list) else e.value) for e in entries]


class ScienceTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.old_rows, cls.old = build_preview.make_payload()
        cls.rows, cls.files = mod.make_payload()
        cls.text = {p: data.decode("utf-8-sig") for p, data in cls.files.items() if not p.endswith(".dds")}
        cls.scripts = {p: parse_script(text, p) for p, text in cls.text.items() if not p.endswith(".yml")}
        cls.source = "\n".join(cls.text.values())
        cls.effects = cls.scripts[mod.EFFECTS]
        cls.gui = block(cls.scripts[mod.GUI], "scripted_gui")
        cls.main = block(cls.gui, "nbv_main")
        cls.actions = block(cls.main, "effects")

    def test_in_memory_payload_and_no_presets(self):
        self.assertEqual(self.rows, self.old_rows)
        self.assertEqual(set(self.files), set(self.old) | {HOOK})
        self.assertEqual({p for p, v in self.files.items() if self.old.get(p) != v}, {
            HOOK, WINDOW, mod.GUI, mod.SLOC, mod.EFFECTS, "descriptor.mod", *LANG.values()})
        self.assertEqual(set(self.text) - set(self.scripts), set(LANG.values()))
        self.assertEqual(self.files["descriptor.mod"], self.old["descriptor.mod"].replace(
            b'version="0.4.0"', b'version="0.5.0"'))
        self.assertEqual({p for p in self.files if p.startswith("events/")}, {EVENT})
        self.assertFalse(any(p.startswith(("common/technologies/", "common/ideas/",
                                           "common/dynamic_modifiers/", "common/special_projects/"))
                             for p in self.files))
        token_path, = [p for p in self.files if p.startswith("common/synchronized_dynamic_tokens/")]
        self.assertEqual(self.text[token_path].splitlines(), sorted(r["key"] for r in self.rows))
        self.assertNotRegex(self.source, r"(?i)\b(?:token:|sp:|tech:|basic_machine_tools\b|nb[drstuz]_|probe_|"
                                         r"(?:log|on_startup|has_tech|has_idea|add_ideas|remove_ideas|set_technology|"
                                         r"add_dynamic_modifier|remove_dynamic_modifier|force_update_dynamic_modifier|"
                                         r"add_project_progress_ratio|complete_prototype_reward_option)\s*=)")
        self.assertEqual(re.findall(r"tech_effect\|([^\" ]+)", self.source), ["[TECH]", "[TECH]"])

    def test_completion_only_appends_from_to_country_record(self):
        self.assertEqual({p for p in self.files if p.startswith("common/on_actions/")}, {HOOK})
        # Country is the on_action scope. FROM is the completed project, not a global store.
        self.assertEqual(assignments(self.scripts[HOOK]), {
            "on_actions": {"on_project_completion": {"effect": {"add_to_array": {"nbc_records": "FROM"}}}}})
        self.assertEqual(self.source.count("nbc_records"), 2)  # Sole writer and refresh reader.
        self.assertNotIn("global.nbc_", self.source)

    def test_refresh_filters_completed_owned_unique_projects(self):
        capture = block(self.effects, "nbn_capture")
        self.assertEqual([e.key for e in capture[:2]], ["clear_array", "for_each_loop"])
        self.assertEqual(assignments(capture[:2]), {
            "clear_array": "nbc_projects",
            "for_each_loop": {"array": "nbc_records", "value": "nbc_project", "if": {
                "limit": {"is_special_project_completed": "var:nbc_project",
                          "var:nbc_project": {"owner": {"tag": "ROOT"}},
                          "NOT": {"is_in_array": {"array": "nbc_projects", "value": "nbc_project"}}},
                "add_to_array": {"nbc_projects": "nbc_project"}}}})
        self.assertEqual([e.key for e in block(capture[1].value, "if")], ["limit", "add_to_array"])
        self.assertEqual(self.source.count("is_special_project_completed"), 1)
        prior = parse_script(self.old[mod.EFFECTS].decode("utf-8-sig"), mod.EFFECTS)
        self.assertEqual(tree(capture[2:]), tree(block(prior, "nbn_capture")))
        changed = {"nbn_capture", "nbn_set_rows", "nbc_list"}
        self.assertEqual(tree([e for e in self.effects if e.key not in changed]),
                         tree([e for e in prior if e.key not in changed]))
        self.assertEqual(block(self.effects, "nbv_open", "nbv_refresh"), "yes")
        self.assertEqual(block(self.actions, "nbv_refresh_button_click", "nbv_refresh"), "yes")
        self.assertEqual(block(self.gui, "nbq_compare", "effects", "nbq_refresh_click", "nbv_refresh"), "yes")
        self.assertEqual(block(self.effects, "nbv_refresh", "nbn_capture"), "yes")
        self.assertEqual(len(re.findall(r"\bnbn_capture\s*=\s*yes\b", self.source)), 1)
        self.assertEqual(len(re.findall(r"\bnbv_refresh\s*=\s*yes\b", self.source)), 3)

    def test_tab_reuses_cache_instead_of_rescanning(self):
        self.assertEqual(assignments(block(self.actions, "nbc_tab_click")), {"nbc_list": "yes"})
        listing = block(self.effects, "nbc_list")
        self.assertEqual([e.key for e in listing], ["set_variable", "nbn_set_rows", "add_to_variable"])
        self.assertEqual(assignments(listing), {"set_variable": {"nbn_list": "4"}, "nbn_set_rows": "yes",
                                              "add_to_variable": {"nbv_view_revision": "1"}})
        rows = block(self.effects, "nbn_set_rows")
        extra, = [e for e in children(rows, "else_if") if
                  block(e.value, "limit", "check_variable", "nbn_list") == "4"]
        self.assertEqual([e.key for e in extra.value], ["limit", "clear_array", "for_each_loop"])
        self.assertEqual(assignments(extra.value), {
            "limit": {"check_variable": {"nbn_list": "4"}}, "clear_array": "nbn_rows",
            "for_each_loop": {"array": "nbc_projects", "value": "nbn_item",
                              "add_to_array": {"nbn_rows": "nbn_item"}}})
        prior = parse_script(self.old[mod.EFFECTS].decode("utf-8-sig"), mod.EFFECTS)
        self.assertEqual(tree([e for e in rows if e is not extra]), tree(block(prior, "nbn_set_rows")))

    def test_row_preview_is_scoped_and_inert(self):
        self.assertEqual(block(self.main, "context_type"), "player_context")
        self.assertEqual(block(self.main, "dirty"), "nbv_view_revision")
        self.assertEqual(assignments(block(self.main, "dynamic_lists", "nbv_rows_grid")), {
            "array": "nbn_rows", "value": "nbv_row_id", "index": "nbv_row_index", "change_scope": "no",
            "entry_container": "[NBVRowContainer]"})
        self.assertEqual(assignments(block(self.actions, "nbp_inline")), {
            "effect_tooltip": {"meta_effect": {
                "text": {"custom_effect_tooltip": {"localization_key": "tech_effect|[TECH]"}},
                "TECH": "[?nbv_row_id.GetTokenKey]"}}})
        self.assertEqual(assignments(block(self.actions, "nbc_reward_click")), {
            "effect_tooltip": {"complete_special_project": "var:nbv_row_id"}})
        self.assertEqual(self.source.count("complete_special_project"), 1)
        self.assertEqual(self.source.count("meta_effect"), 2)
        old = parse_script(self.old[mod.GUI].decode("utf-8-sig"), mod.GUI)
        extra = {"nbp_inline", "nbc_reward_click", "nbc_tab_click"}
        self.assertEqual(tree([e for e in self.actions if e.key not in extra]),
                         tree(block(old, "scripted_gui", "nbv_main", "effects")))

    def test_rows_and_localized_hover_bindings(self):
        dispatch, = [e.value for e in children(self.scripts[mod.SLOC], "defined_text")
                     if block(e.value, "name") == "NBVRowContainer"]
        self.assertEqual(assignments(children(dispatch, "text")[0].value), {
            "trigger": {"check_variable": {"nbn_list": "4"}}, "localization_key": "nbc_project_row"})
        containers = children(block(self.scripts[WINDOW], "guiTypes"), "containerWindowType")
        for name, control, tooltip in [("nbn_techs_row", "nbp_view", "nbp_help"),
                                       ("nbc_project_row", "nbc_reward", "nbc_details")]:
            row, = [e.value for e in containers if block(e.value, "name") == name]
            self.assertEqual(block(row, "buttonType", "name"), control)
            self.assertEqual(block(row, "buttonType", "pdx_tooltip"), tooltip)
        for lang, p in LANG.items():
            with self.subTest(lang=lang):
                self.assertTrue(self.files[p].startswith(b"\xef\xbb\xbf" + ("l_"+lang+":").encode()))
                for key, marker in [("nbp_help", "[!nbp_inline]"), ("nbc_details", "[!nbc_reward_click]"),
                                    ("nbc_project_name", "[?nbv_row_id.GetName]"),
                                    ("nbc_label", "[?nbc_projects^num|0]")]:
                    label, = re.findall(rf'^ {key}:0 "([^"]+)"$', self.text[p], re.M)
                    self.assertEqual(label.count(marker), 1)
                self.assertCountEqual(re.findall(r"\[!(\w+)\]", self.text[p]), ["nbp_inline", "nbc_reward_click"])

    def test_country_totals_and_navigation(self):
        self.assertEqual(len(self.rows), 528)
        capture = block(self.effects, "nbv_capture_totals")
        self.assertEqual(len(capture), 528)
        self.assertCountEqual([assignments(e.value) for e in capture if e.key == "set_variable"],
                              [{"nbv_snapshot_total_"+str(r["id"]): "ROOT.modifier@"+r["key"]}
                               for r in self.rows])
        nav = build_guide.navigation(self.rows)
        self.assertEqual(len(nav), 44)
        pins = [entry for entry in self.gui if re.fullmatch("nbg_slot_[0-9]+_pin", entry.key)]
        self.assertEqual(len(pins), 43)
        metrics = []
        for pin in pins:
            for check in block(pin.value, "visible"):
                if check.key != "has_country_flag":
                    for item in (check.value if check.key == "OR" else [check]):
                        metrics.append(int(block(item.value, "nbq_metric")))
        self.assertCountEqual(metrics, nav.keys())


if __name__ == "__main__":
    unittest.main()
