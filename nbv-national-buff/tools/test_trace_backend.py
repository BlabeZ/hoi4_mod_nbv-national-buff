"""Model tests for manual playset captures, independent of HOI4 rendering."""
import unittest

import build_backend as backend
from validate_mod import ScriptModel, parse_script


GUI = "common/scripted_guis/nbv_scripted_gui.txt"
EFFECTS = "common/scripted_effects/nbv_effects.txt"
TRIGGERS = "common/scripted_triggers/nbv_triggers.txt"


def metric(ident, page, band, validated=True):
    return dict(id=ident, key=f"custom_key_{ident}", category=backend.PAGES[page - 1],
                display_priority_band=band, priority="P0" if band == "high" else "P2",
                runtime_read_validated=validated)


def model(files):
    return ScriptModel(parse_script(files[EFFECTS]), parse_script(files[TRIGGERS]))


class PlaysetBackendTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = ([metric(i, 1, "high") for i in range(1, 5)] +
                    [metric(i, 1, "low", i != 564) for i in range(560, 565)] +
                    [metric(565, 6, "low")])
        cls.files = backend.outputs(cls.rows, playset=True)

    def setUp(self):
        self.state = model(self.files)

    def layout(self):
        self.assertTrue(self.state.check(self.state.triggers["nbv_prepare_view"]))
        return self.state.temp_arrays["nbv_display_rows"]

    def resolve(self, row, band, column):
        # During hover the grid supplies the row ID, but calculator temporaries
        # from the layout pass may have expired.
        self.state.temp.clear()
        self.state.temp_arrays.clear()
        self.state.temp["nbv_row_id"] = row
        visible = self.state.check(self.state.triggers[f"nbv_resolve_{band}_{column}"])
        ident = self.state.temp["nbv_entry_id"]
        self.assertEqual(visible, ident > 0)
        return ident

    def test_shipped_backend_is_byte_identical(self):
        records = backend.load_records()
        files = backend.outputs(records)
        self.assertEqual(files, backend.outputs(records, playset=False))
        for rel, content in files.items():
            self.assertEqual(content.encode("utf-8"), (backend.ROOT / rel).read_bytes(), rel)
        self.assertIn("dirty = nbv_view_revision", files[GUI])
        self.assertIn("nbv_capture_source_snapshot = yes", files[EFFECTS])

    def test_playset_gui_only_reads_game_at_capture(self):
        self.assertEqual(set(self.files), {GUI, EFFECTS, TRIGGERS})
        parse_script(self.files[GUI])
        for token in ("@@", "nbv_capture_source_snapshot", "country_leader", "nbv_debug_filter_unverified"):
            self.assertNotIn(token, "".join(self.files.values()))
        self.assertIn("dirty = nbv_view_revision", self.files[GUI])
        self.assertEqual(self.files[EFFECTS].count("nbvt_capture = yes"), 1)
        self.assertIn("array = nbv_display_rows", self.files[GUI])
        self.assertIn("nbv_refresh_button_click = { nbv_refresh = yes }", self.files[GUI])
        self.assertNotIn("ROOT.modifier@", self.files[TRIGGERS])
        self.assertEqual(self.files[EFFECTS].count("ROOT.modifier@"), len(self.rows))
        for row in self.rows:
            self.assertIn(f"nbv_snapshot_total_{row['id']} = ROOT.modifier@{row['key']} }}", self.files[EFFECTS])

    def test_single_scroll_grid_and_partial_final_rows_survive_hover(self):
        self.assertEqual(self.layout(), [])
        self.state.run("nbv_open")
        self.assertEqual(self.layout(), [])
        self.state.run("nbv_toggle_zero_filter")
        self.assertEqual(self.layout(), [10000, 1, 4, 20000, -1, -5])
        self.assertEqual(set(self.state.temp_arrays), {"nbv_display_rows"})
        for row, band, slots in [(1, "high", [1, 2, 3]), (4, "high", [4, 0, 0]),
                                 (-1, "low", [560, 561, 562, 563]), (-5, "low", [564, 0, 0, 0])]:
            self.assertEqual([self.resolve(row, band, i + 1) for i in range(len(slots))], slots)
        for row in (10000, 20000):
            for band in ("high", "low"):
                self.assertEqual(self.resolve(row, band, 1), 0)

    def test_filter_and_refresh_read_current_values_but_idle_keeps_positions(self):
        self.state.modifiers = {"custom_key_2": -.2, "custom_key_564": .1}
        self.state.run("nbv_open")
        self.assertNotIn("nbv_show_zero", self.state.flags)
        self.assertEqual(self.layout(), [10000, 1, 20000, -1])
        # Both positive and negative modifiers appear, even an unverified custom one.
        self.assertEqual(self.resolve(-1, "low", 1), 564)
        self.state.modifiers = {"custom_key_560": .02}
        self.assertEqual(self.layout(), [10000, 1, 20000, -1])
        self.assertEqual(self.resolve(1, "high", 1), 2)
        self.assertEqual(self.resolve(-1, "low", 1), 564)
        self.state.run("nbv_refresh")
        self.assertEqual(self.layout(), [20000, -1])
        self.assertEqual(self.state.arrays["nbv_low_entries_cache"], [560])
        self.assertEqual(self.state.vars["nbv_snapshot_total_560"], .02)
        self.assertEqual(self.state.vars["nbv_snapshot_total_2"], 0)

    def test_active_filter_keeps_offsetting_sources_and_unmatched_engine_values(self):
        def active(key, n):
            return dict(source_type="idea", mirror=key, snapshot=f"nbvt_values^{n}")
        files = backend.outputs(self.rows, playset=True, sources={
            "custom_key_2": [active("positive", 1), active("negative", 2)], "custom_key_560": [active("other", 3)]})
        self.state = model(files)
        self.state.modifiers = {"positive": .1, "negative": -.1, "custom_key_560": .07}
        self.state.run("nbv_open")
        self.assertEqual(self.state.arrays["nbv_high_entries_cache"], [2])
        self.assertEqual(self.state.arrays["nbv_low_entries_cache"], [560])
        self.assertTrue(self.state.check(self.state.triggers["nbvt_active_2"]))
        self.assertFalse(self.state.check(self.state.triggers["nbvt_active_560"]))
        self.state.modifiers.clear()
        for action in ("nbv_select_page_6", "nbv_toggle_zero_filter", "nbv_toggle_zero_filter", "nbv_select_page_1"):
            self.state.run(action)
        self.assertEqual(self.state.effect_calls.count("nbvt_capture"), 1)
        self.assertEqual(self.state.arrays["nbvt_values"], [0, .1, -.1, 0])
        self.assertEqual(self.state.vars["nbv_snapshot_total_560"], .07)
        self.assertEqual(self.layout(), [10000, 1, 20000, -1])
        self.state.run("nbv_refresh")
        self.assertEqual(self.state.arrays["nbvt_values"], [0, 0, 0, 0])
        self.assertEqual(self.layout(), [])
        self.state.modifiers = {"negative": -.1}
        self.state.run("nbv_refresh")
        self.assertEqual(self.layout(), [10000, 1])
        self.assertNotIn("nbvt_active_", files[TRIGGERS].split("nbvt_active_2 = {")[0])

    def test_default_or_show_all_is_applied_only_once_per_country(self):
        for show_all in (False, True):
            with self.subTest(show_all=show_all):
                self.state = model(backend.outputs(self.rows, playset=True, show_all=show_all))
                # Old saves can already have a page and the opposite visibility flag.
                self.state.vars["nbv_page"] = 6
                if not show_all:
                    self.state.flags.add("nbv_show_zero")
                self.state.run("nbv_open")
                self.assertEqual(self.layout(), [20000, -1] if show_all else [])
                self.assertEqual("nbv_show_zero" in self.state.flags, show_all)
                self.state.run("nbv_toggle_zero_filter")
                for action in ("nbv_refresh", "nbv_select_page_1", "nbv_close", "nbv_open"):
                    self.state.run(action)
                    self.assertEqual("nbv_show_zero" in self.state.flags, not show_all)
                self.assertEqual(self.layout(), [] if show_all else [10000, 1, 4, 20000, -1, -5])
                self.state.run("nbv_toggle_zero_filter")
                self.assertEqual("nbv_show_zero" in self.state.flags, show_all)

    def test_navigation_reopen_and_empty_pages(self):
        self.state.run("nbv_toggle")
        self.state.modifiers = {"custom_key_565": 1}
        for page in range(2, 6):
            self.state.run(f"nbv_select_page_{page}")
            self.assertEqual(self.layout(), [])
        self.state.run("nbv_select_page_6")
        self.assertEqual(self.layout(), [])
        self.state.run("nbv_refresh")
        self.assertEqual(self.layout(), [20000, -1])
        self.state.run("nbv_close")
        self.assertNotIn("nbv_window_open", self.state.flags)
        self.state.modifiers.clear()
        self.state.run("nbv_toggle")
        self.assertEqual(self.state.vars["nbv_page"], 6)
        self.assertEqual(self.layout(), [])
        self.state.run("nbv_toggle_zero_filter")
        self.assertEqual(self.layout(), [20000, -1])

    def test_extended_page_exceeds_vanilla_capacity_without_losing_last_slot(self):
        records = backend.load_records()
        extra = [metric(i, 3, "low") for i in range(560, 571)]
        self.state = model(backend.outputs(records + extra, playset=True, show_all=True))
        self.state.run("nbv_open")
        self.state.run("nbv_select_page_3")
        expected = [r["id"] for r in records + extra
                    if r["category"] == backend.PAGES[2] and r["display_priority_band"] == "low"]
        self.assertEqual(self.state.arrays["nbv_low_entries_cache"], expected)
        last = self.layout()[-1]
        self.assertEqual(last, -1 - 4 * ((len(expected) - 1) // 4))
        self.assertEqual(self.resolve(last, "low", (len(expected) - 1) % 4 + 1), 570)


if __name__ == "__main__":
    unittest.main()
