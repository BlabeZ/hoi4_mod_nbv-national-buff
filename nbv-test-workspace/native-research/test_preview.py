"""Offline checks of 0.4.0. Build both payloads in memory, with no game, run logs or ZIP."""
import re
import unittest

import build_guide as guide
import build_preview as preview
from validate_mod import children, one, parse_script


WINDOW = "interface/nbv.gui"
EVENT = "events/nbp_preview.txt"
LANG = {lang: f"localisation/{lang}/nbv_totals_l_{lang}.yml" for lang in ("simp_chinese", "english")}


def block(entries, *path):
    for key in path:
        entries = one(entries, key).value
    return entries


def assignments(entries):
    """Require a plain assignment tree. Never let duplicate keys hide a second effect."""
    result = {}
    for entry in entries:
        if entry.op != "=" or entry.key in result:
            raise ValueError(f"Unexpected operator or duplicate key at line {entry.line}")
        result[entry.key] = assignments(entry.value) if isinstance(entry.value, list) else entry.value
    return result


class PreviewTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base_rows, cls.base = guide.make_payload()
        cls.rows, cls.files = preview.make_payload()
        cls.text = {p: data.decode("utf-8-sig") for p, data in cls.files.items() if not p.endswith(".dds")}
        cls.scripts = {p: parse_script(text, p) for p, text in cls.text.items() if not p.endswith(".yml")}
        cls.gui = block(cls.scripts[guide.GUI], "scripted_gui")
        cls.main = block(cls.gui, "nbv_main")
        cls.effects = cls.scripts[guide.EFFECTS]

    def test_only_preview_changes(self):
        self.assertEqual(self.rows, self.base_rows)
        self.assertEqual(set(self.files), set(self.base) | {EVENT})
        self.assertEqual({p for p, data in self.files.items() if self.base.get(p) != data},
                         {"descriptor.mod", WINDOW, guide.GUI, EVENT, *LANG.values()})
        self.assertEqual(self.files["descriptor.mod"], self.base["descriptor.mod"].replace(
            b'version="0.3.0"', b'version="0.4.0"'))
        self.assertEqual(block(self.scripts["descriptor.mod"], "version"), "0.4.0")
        self.assertEqual(set(self.text) - set(self.scripts), set(LANG.values()))
        self.assertEqual(self.files[guide.EFFECTS], self.base[guide.EFFECTS])
        # Removing only the added button and handler must restore every previous GUI definition.
        self.assertEqual([e.key for e in parse_script(preview.CLICK)], ["nbp_view_click"])
        self.assertEqual([e.key for e in parse_script(preview.BUTTON)], ["buttonType"])
        self.assertEqual(self.text[guide.GUI].replace(preview.CLICK, "", 1),
                         self.base[guide.GUI].decode("utf-8-sig"))
        original = self.text[WINDOW].replace(preview.BUTTON, "", 1).replace("maxWidth = 782", "maxWidth = 920", 1)
        self.assertEqual(original, self.base[WINDOW].decode("utf-8-sig"))

    def test_totals_refresh_and_guide_slots(self):
        self.assertEqual(len(self.rows), 528)
        capture = block(self.effects, "nbv_capture_totals")
        self.assertCountEqual([assignments(item.value) for item in capture if item.key == "set_variable"],
                              [{"nbv_snapshot_total_"+str(row["id"]): "ROOT.modifier@"+row["key"]}
                               for row in self.rows])
        self.assertEqual(len(capture), 528)
        text = "\n".join(self.text.values())
        self.assertEqual(text.count("ROOT.modifier@"), 528)
        self.assertEqual([e.key for e in block(self.effects, "nbv_refresh")][-3:],
                         ["nbv_capture_totals", "nbn_capture", "nbv_rebuild_view"])
        for action in ("nbv_capture_totals", "nbn_capture"):
            self.assertEqual(text.count(action+" = yes"), 1)
        self.assertEqual(block(self.effects, "nbv_open", "nbv_refresh"), "yes")
        self.assertEqual(block(self.main, "effects", "nbv_refresh_button_click", "nbv_refresh"), "yes")
        self.assertEqual(text.count("nbv_refresh = yes"), 3)  # Open, main refresh, pinned refresh.
        nav = guide.navigation(self.base_rows)
        self.assertEqual(len(nav), 44)
        pins = [pin for pin in self.gui if re.fullmatch("nbg_slot_[0-9]+_pin", pin.key)]
        self.assertEqual(len(pins), 43)
        actual = []
        for pin in pins:
            for condition in block(pin.value, "visible"):
                if condition.key == "has_country_flag":
                    continue
                checks = condition.value if condition.key == "OR" else [condition]
                actual.extend(int(block(check.value, "nbq_metric")) for check in checks)
        self.assertCountEqual(actual, nav.keys())

    def test_no_source_catalog_or_probe(self):
        text = "\n".join(self.text.values())
        self.assertEqual({p for p in self.files if p.startswith("events/")}, {EVENT})
        self.assertFalse(any(p.startswith(("common/ideas/", "common/technologies/",
                                           "common/dynamic_modifiers/", "common/on_actions/"))
                             for p in self.files))
        token_file, = [p for p in self.files if p.startswith("common/synchronized_dynamic_tokens/")]
        self.assertEqual(self.text[token_file].splitlines(), sorted(row["key"] for row in self.rows))
        self.assertNotRegex(text, r"(?i)\b(?:token:|tech:|idea_desc\||basic_machine_tools\b|hjalmar_schacht\b"
                                  r"|nb(?:band|d|r|t|u|z)_|probe_|(?:log|has_idea|has_dynamic_modifier|has_tech"
                                  r"|add_ideas|remove_ideas|set_technology|add_dynamic_modifier"
                                  r"|remove_dynamic_modifier|force_update_dynamic_modifier|on_startup)\s*=)")
        self.assertEqual(text.count("tech_effect|"), 1)
        self.assertEqual(text.count("meta_effect ="), 1)

    def test_click_requires_free_choice_and_cached_research(self):
        capture = block(self.effects, "nbn_capture", "for_each_loop")
        self.assertEqual(assignments(capture), {
            "array": "researched_techs", "value": "nbn_tech", "add_to_array": {"nbn_techs": "nbn_tech"}})
        view, = [e.value for e in children(block(self.effects, "nbn_set_rows"), "else_if")
                 if block(e.value, "limit", "check_variable", "nbn_list") == "2"]
        self.assertEqual(assignments(block(view, "for_each_loop")), {
            "array": "nbn_techs", "value": "nbn_item", "add_to_array": {"nbn_rows": "nbn_item"}})
        grid = block(self.main, "dynamic_lists", "nbv_rows_grid")
        self.assertEqual((block(grid, "array"), block(grid, "value")), ("nbn_rows", "nbv_row_id"))
        click = block(self.main, "effects", "nbp_view_click")
        self.assertEqual(assignments(click), {"if": {
            "limit": {"check_variable": {"nbn_list": "2"}, "NOT": {"has_variable": "nbp_choice"},
                      "is_in_array": {"array": "nbn_techs", "value": "nbv_row_id"}},
            "set_variable": {"nbp_choice": "nbv_row_id"}, "country_event": {"id": "nbp_preview.1"}}})
        self.assertEqual([e.key for e in block(click, "if")], ["limit", "set_variable", "country_event"])

    def test_event_preview_and_return_only(self):
        # Check the entire event, including the two nested tooltip contexts. No extra effects or options.
        self.assertEqual(assignments(self.scripts[EVENT]), {
            "add_namespace": "nbp_preview",
            "country_event": {
                "id": "nbp_preview.1", "is_triggered_only": "yes", "title": "nbp_title", "desc": "nbp_desc",
                "option": {
                    "name": "nbp_return",
                    "effect_tooltip": {"meta_effect": {
                        "text": {"custom_effect_tooltip": {"localization_key": "tech_effect|[TECH]"}},
                        "TECH": "[?nbp_choice.GetTokenKey]"}},
                    "hidden_effect": {"clear_variable": "nbp_choice"}}}})

    def test_technology_button_and_bilingual_labels(self):
        containers = children(block(self.scripts[WINDOW], "guiTypes"), "containerWindowType")
        row, = [e.value for e in containers if block(e.value, "name") == "nbn_techs_row"]
        title = block(row, "instantTextboxType")
        button = block(row, "buttonType")
        self.assertEqual(self.text[WINDOW].count('name = "nbp_view"'), 1)
        self.assertEqual(block(button, "name"), "nbp_view")
        self.assertEqual(block(button, "buttonText"), "nbp_label")
        self.assertEqual(block(button, "pdx_tooltip"), "nbp_help")
        self.assertCountEqual(assignments(button).keys(), ["name", "position", "quadTextureSprite",
                                                           "buttonText", "buttonFont", "pdx_tooltip", "clicksound"])
        self.assertLessEqual(int(block(title, "position", "x")) + int(block(title, "maxWidth")),
                             int(block(button, "position", "x")))
        for lang, path in LANG.items():
            with self.subTest(lang=lang):
                self.assertTrue(self.files[path].startswith(b"\xef\xbb\xbf" + ("l_"+lang+":").encode()))
                self.assertTrue(self.files[path].startswith(self.base[path]))
                extra = self.files[path][len(self.base[path]):].decode("utf-8").splitlines()
                labels = []
                for line in extra:
                    match = re.fullmatch(r' (nbp_\w+):0 "([^"]+)"', line)
                    self.assertIsNotNone(match, line)
                    labels.append(match[1])
                    # Only the selected token can provide the preview's technology name.
                    self.assertNotRegex(match[2].replace("[?nbp_choice.GetTokenLocalizedKey]", ""),
                                        r"\[|\]|\$|\b[a-zA-Z0-9]+_\w+")
                self.assertCountEqual(labels, ["nbp_label", "nbp_help", "nbp_title", "nbp_desc", "nbp_return"])
                self.assertIn("[?nbp_choice.GetTokenLocalizedKey]", extra[labels.index("nbp_desc")])


if __name__ == "__main__":
    unittest.main()
