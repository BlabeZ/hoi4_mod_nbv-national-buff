"""Static checks for the actual totals-only payload. These do not run HOI4."""
from io import BytesIO
from pathlib import Path
import re
from tempfile import TemporaryDirectory
import unittest
from zipfile import Path as ZipPath, ZipFile

import build_light as light
from validate_mod import PAGES, ScriptModel, parse_script, read_loc

GUI = "common/scripted_guis/nbv_scripted_gui.txt"
TRIGGERS = "common/scripted_triggers/nbv_triggers.txt"


class TotalsOnly(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows, cls.files = light.make_payload()
        cls.text = {k: data.decode("utf-8-sig") for k, data in cls.files.items() if not k.endswith(".dds")}
        cls.scripts = {k: parse_script(v, k) for k, v in cls.text.items() if not k.endswith(".yml")}

    def setUp(self):
        self.state = ScriptModel(self.scripts[light.EFFECTS], self.scripts[TRIGGERS])

    def test_runtime_has_only_totals_and_ui(self):
        self.assertEqual(len(self.rows), 528)
        self.assertEqual({path for path in self.text if path.startswith("common/")}, {
            GUI, light.EFFECTS, TRIGGERS, light.TOKENS,
            "common/scripted_localisation/nbv_scripted_localisation.txt"})
        tokens = sorted(row["key"] for row in self.rows)
        self.assertEqual(self.text[light.TOKENS].splitlines(), tokens)
        text = "\n".join(self.text.values())
        self.assertNotRegex(text, r"(?i)nbvt_|nbv_?source|snapshot_sources|has_idea|has_tech|has_trait|"
                                  r"has_dynamic_modifier|has_decision|remote_file_id|replace_path|@@")
        self.assertEqual(sorted(re.findall(r"ROOT\.modifier@(\w+)", text)), tokens)
        self.assertIn("dirty = nbv_view_revision", self.text[GUI])
        self.assertIn("nbv_refresh_button_click = { nbv_refresh = yes }", self.text[GUI])
        self.assertEqual(self.text[light.EFFECTS].count("ROOT.modifier@"), len(tokens))
        self.assertLess(sum(map(len, self.files.values())), 2 * 1024**2)

    def test_open_freeze_refresh_reopen(self):
        state = self.state
        state.modifiers = {row["key"]: -row["id"] for row in self.rows}
        state.run("nbv_toggle")
        state.modifiers.clear()
        for page in range(1, 7):
            state.run(f"nbv_select_page_{page}")
            self.assertTrue(state.check(state.triggers["nbv_prepare_view"]))
            for band in ("high", "low"):
                expected = [row["id"] for row in self.rows
                            if row["category"] == PAGES[page - 1] and row["display_priority_band"] == band]
                self.assertEqual(state.arrays[f"nbv_{band}_entries_cache"], expected)
        for row in self.rows:
            self.assertEqual(state.vars[f"nbv_snapshot_total_{row['id']}"], -row["id"])
        self.assertEqual(state.effect_calls.count("nbv_capture_totals"), 1)
        state.run("nbv_refresh")
        self.assertTrue(all(state.vars[f"nbv_snapshot_total_{row['id']}"] == 0 for row in self.rows))
        self.assertEqual(state.arrays, {"nbv_high_entries_cache": [], "nbv_low_entries_cache": []})
        state.run("nbv_toggle_zero_filter")
        self.assertTrue(state.arrays["nbv_low_entries_cache"])
        state.run("nbv_close")
        self.assertEqual(state.effect_calls.count("nbv_capture_totals"), 2)
        state.modifiers["political_power_factor"] = .125
        state.run("nbv_open")
        self.assertEqual(state.vars["nbv_page"], 6)
        self.assertEqual(state.vars["nbv_snapshot_total_3"], .125)
        self.assertEqual(state.effect_calls.count("nbv_capture_totals"), 3)

    def test_all_visible_slots_resolve_from_cached_rows_on_hover(self):
        state = self.state
        state.run("nbv_open")
        state.run("nbv_toggle_zero_filter")
        found = []
        for page in range(1, 7):
            state.run(f"nbv_select_page_{page}")
            self.assertTrue(state.check(state.triggers["nbv_prepare_view"]))
            for row in state.temp_arrays["nbv_display_rows"]:
                if row in (10000, 20000):
                    continue
                band, columns = ("high", 3) if row > 0 else ("low", 4)
                for slot in range(1, columns + 1):
                    state.temp_arrays.clear()
                    state.temp = {"nbv_row_id": row}
                    if state.check(state.triggers[f"nbv_resolve_{band}_{slot}"]):
                        found.append(state.temp["nbv_entry_id"])
        self.assertEqual(found, [r["id"] for r in self.rows])
        self.assertEqual(state.effect_calls.count("nbv_capture_totals"), 1)

    def test_localisation_and_icons(self):
        gfx = self.text["interface/nbv_modifier_icons.gfx"]
        for path in re.findall(r'texturefile = "(gfx/nbv_modifier_icons/[^"]+)"', gfx):
            self.assertTrue(self.files[path].startswith(b"DDS "), path)
        for lang in ("simp_chinese", "english"):
            path = f"localisation/{lang}/nbv_totals_l_{lang}.yml"
            with ZipFile(BytesIO(light.archive(self.files))) as package:
                loc, header, bom, dup, bad = read_loc(ZipPath(package, path))
            self.assertEqual((header, bom, dup, bad), ("l_" + lang, True, [], []))
            self.assertTrue(loc["nbv_totals_note"])
            for row in self.rows:
                ident = row["id"]
                name, value = loc[f"nbv_row_name_{ident}"], loc[f"nbv_row_value_{ident}"]
                self.assertTrue(name)
                self.assertEqual(value, f"[?nbv_snapshot_total_{ident}|{row['fmt']}]")
                tooltip = loc[f"nbv_row_tooltip_{ident}"]
                for field in (name, value, "$nbv_totals_note$"):
                    self.assertIn(field, tooltip)

    def test_clean_package_rebuild_and_stale_file_rejection(self):
        with TemporaryDirectory(dir=light.HERE) as tmp:
            output = Path(tmp)
            light.write_output(self.rows, self.files, output)
            payload = (output / (light.MOD + ".zip")).read_bytes()
            self.assertEqual(payload, light.archive(light.make_payload()[1]))
            with ZipFile(BytesIO(payload)) as package:
                self.assertEqual(sorted(self.files), package.namelist())
                for name in package.namelist():
                    self.assertEqual(package.read(name), (output / light.MOD / name).read_bytes())
            stale = output / light.MOD / "stale.txt"
            stale.write_bytes(b"preserve")
            with self.assertRaisesRegex(ValueError, "stale.txt"):
                light.write_output(self.rows, self.files, output)
            self.assertEqual(stale.read_bytes(), b"preserve")


if __name__ == "__main__":
    unittest.main()
