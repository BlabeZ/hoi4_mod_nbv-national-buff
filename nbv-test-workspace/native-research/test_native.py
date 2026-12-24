"""Payload regressions without a game installation, playset, or source definitions."""
from io import BytesIO
import re
import unittest
from zipfile import Path as ZipPath, ZipFile

import build_native as native
from light import build_light
from validate_mod import ScriptModel, parse_script, read_loc


class NativeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows, cls.files = native.make_payload()
        cls.text = {k: data.decode("utf-8-sig") for k, data in cls.files.items() if not k.endswith(".dds")}
        cls.scripts = {k: parse_script(text, k) for k, text in cls.text.items() if not k.endswith(".yml")}

    def test_one_grid_no_gameplay_or_prebuilt_sources(self):
        text = "\n".join(self.text.values())
        self.assertEqual(text.count("ROOT.modifier@"), 528)
        self.assertEqual(self.text[native.GUI].count("entry_container ="), 1)
        self.assertEqual(self.text[native.GUI].count("array = nbn_rows"), 1)
        self.assertNotRegex(text, r"nbv_display_rows|nbvt_|nbv_snapshot_source|has_idea|has_dynamic_modifier|"
                                  r"has_tech|has_trait|force_update_dynamic_modifier|meta_effect|replace_path|"
                                  r"remote_file_id|on_startup|basic_machine_tools|schacht|nbr_")
        self.assertEqual({k.split("/")[1] for k in self.files if k.startswith("common/")},
                         {"scripted_guis", "scripted_localisation", "scripted_effects", "scripted_triggers",
                          "synchronized_dynamic_tokens"})
        self.assertLess(sum(map(len, self.files.values())), 2 * 1024**2)

    def test_discovery_only_during_manual_refresh(self):
        text = self.text[build_light.EFFECTS]
        self.assertEqual(text.count("nbn_capture = yes"), 1)
        self.assertIn("nbv_capture_totals = yes\n    nbn_capture = yes\n    nbv_rebuild_view = yes", text)
        self.assertEqual(text.count("every_character ="), 1)
        self.assertEqual(text.count("array = researched_techs"), 1)
        self.assertIn("is_hired_as_advisor = yes", text)
        self.assertEqual(text.count("nbv_refresh = yes"), 1)
        self.assertIn("nbv_open = {\n    nbv_refresh = yes", text)
        for name, _ in native.LISTS:
            self.assertIn(f"array = nbn_{name} value = nbn_item add_to_array = {{ nbn_rows = nbn_item }}", text)
            self.assertIn(f"nbn_{name}_button_click = {{ nbn_show_{name} = yes }}", self.text[native.GUI])
        self.assertIn("dirty = nbv_view_revision", self.text[native.GUI])

    def test_all_metric_rows_after_roster(self):
        # The repository's model cannot enumerate real characters or interpret else_if.
        # Stub only those two effects. The actual list data is checked in check.py.
        def select(state):
            if state.vars.get("nbn_list", 0) == 0:
                state.run("nbn_totals_layout")
            else:
                state.arrays["nbn_rows"] = [99999]

        model = ScriptModel(self.scripts[build_light.EFFECTS],
                            self.scripts["common/scripted_triggers/nbv_triggers.txt"],
                            effect_hooks={"nbn_capture": lambda s: None, "nbn_set_rows": select})
        model.run("nbv_open")
        model.run("nbv_toggle_zero_filter")
        found = []
        for page in range(1, 7):
            model.run("nbn_show_techs")
            self.assertEqual(model.arrays["nbn_rows"], [99999])
            model.run(f"nbv_select_page_{page}")
            self.assertEqual(model.vars["nbn_list"], 0)
            for row in model.arrays["nbn_rows"]:
                if row in (10000, 20000):
                    continue
                band, columns = ("high", 3) if row > 0 else ("low", 4)
                for i in range(1, columns + 1):
                    model.temp = {"nbv_row_id": row}
                    if model.check(model.triggers[f"nbv_resolve_{band}_{i}"]):
                        found.append(model.temp["nbv_entry_id"])
        self.assertEqual(found, [r["id"] for r in self.rows])
        self.assertEqual(model.effect_calls.count("nbn_capture"), 1)
        model.run("nbn_show_advisors")
        model.run("nbv_close")
        self.assertEqual(model.vars["nbn_list"], 0)
        model.run("nbv_open")
        self.assertEqual(model.vars["nbv_page"], 6)
        self.assertEqual(model.effect_calls.count("nbn_capture"), 2)

    def test_archive_and_labels(self):
        payload = build_light.archive(self.files)
        self.assertEqual(payload, build_light.archive(native.make_payload()[1]))
        with ZipFile(BytesIO(payload)) as package:
            self.assertEqual(sorted(package.namelist()), sorted(self.files))
            for language in ("simp_chinese", "english"):
                path = f"localisation/{language}/nbv_totals_l_{language}.yml"
                loc, header, bom, dup, bad = read_loc(ZipPath(package, path))
                self.assertEqual((header, bom, dup, bad), ("l_" + language, True, [], []))
                self.assertTrue(set(re.findall(r'"(nbn_\w+)"', self.text["interface/nbv.gui"])) &
                                set(loc) >= {"nbn_advisors_label", "nbn_techs_label", "nbn_hint_text", "nbn_empty"})
                self.assertIn("[?nbv_row_id.GetName]", loc["nbn_advisors_text"])
                self.assertIn("[?nbv_row_id.GetTokenLocalizedKey]", loc["nbn_techs_text"])


if __name__ == "__main__":
    unittest.main()
