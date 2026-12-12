"""State regressions for explicit snapshots; these do not simulate GUI rendering."""
import json
from pathlib import Path
import unittest

from validate_mod import ScriptModel, parse_script, walk


ROOT = Path(__file__).resolve().parents[1]


class SnapshotBackendTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.effects = parse_script((ROOT / "common/scripted_effects/nbv_effects.txt").read_text(encoding="utf-8"))
        cls.triggers = parse_script((ROOT / "common/scripted_triggers/nbv_triggers.txt").read_text(encoding="utf-8"))
        cls.registry = json.loads((ROOT / "tools/data/metric-index.json").read_text(encoding="utf-8"))["records"]
        cls.layout = json.loads((ROOT / "tools/data/display-layout.json").read_text(encoding="utf-8"))["records"]

    def setUp(self):
        self.live_sources = [0.15, -0.04]
        self.capture_count = 0

        def capture_sources(model):
            self.capture_count += 1
            model.arrays["nbv_test_source_snapshot"] = list(self.live_sources)

        self.model = ScriptModel(self.effects, self.triggers,
                                 effect_hooks={"nbv_capture_source_snapshot": capture_sources})
        self.model.modifiers = {row["key"]: row["id"] / 1000 for row in self.registry}
        self.model.vars["country_leader"] = 17

    def totals(self):
        return {row["id"]: self.model.vars[f"nbv_snapshot_total_{row['id']}"] for row in self.registry}

    def display(self):
        self.model.check(self.model.triggers["nbv_prepare_view"])
        return {band: list(self.model.temp_arrays[f"nbv_{band}_entries"]) for band in ("high", "low")}

    def change_world(self):
        self.model.modifiers = {row["key"]: -row["id"] / 2000 for row in self.registry}
        self.model.vars["country_leader"] = 42
        self.live_sources[:] = [0.3]

    def test_open_captures_all_pages_once(self):
        self.model.run("nbv_open")
        self.assertEqual(len(self.totals()), 559)
        self.assertEqual(self.totals(), {row["id"]: row["id"] / 1000 for row in self.registry})
        self.assertEqual(self.capture_count, 1)
        self.assertEqual(self.model.vars["nbv_snapshot_leader"], 17)
        self.assertIn("nbv_window_open", self.model.flags)

    def test_game_changes_and_gui_reads_do_not_update_snapshot(self):
        self.model.run("nbv_open")
        before, rows = self.totals(), self.display()
        revision = self.model.vars["nbv_view_revision"]
        self.change_world()
        for _ in range(5):
            self.assertEqual(self.display(), rows)
        self.assertEqual(self.totals(), before)
        self.assertEqual(self.model.arrays["nbv_test_source_snapshot"], [0.15, -0.04])
        self.assertEqual(self.model.vars["nbv_snapshot_leader"], 17)
        self.assertEqual(self.model.vars["nbv_view_revision"], revision)
        self.assertEqual(self.capture_count, 1)

    def test_navigation_and_filter_use_one_snapshot(self):
        self.model.run("nbv_open")
        before = self.totals()
        self.change_world()
        for page in range(1, 7):
            self.model.run(f"nbv_select_page_{page}")
            self.model.run("nbv_toggle_zero_filter")
            self.display()
            self.assertEqual(self.totals(), before)
            self.assertEqual(self.model.arrays["nbv_test_source_snapshot"], [0.15, -0.04])
        self.assertEqual(self.capture_count, 1)

    def test_filter_uses_snapshot_zero_even_if_live_value_changed(self):
        first, second = self.layout[:2]
        self.model.modifiers = {first["key"]: 0.01}
        self.model.run("nbv_open")
        self.model.flags.add("nbv_debug_filter_unverified")
        self.model.modifiers = {second["key"]: 0.01}
        self.model.run("nbv_toggle_zero_filter")
        shown = self.display()
        self.assertEqual(shown["high"] + shown["low"], [first["id"]])
        self.model.run("nbv_refresh")
        shown = self.display()
        self.assertEqual(shown["high"] + shown["low"], [second["id"]])

    def test_refresh_replaces_all_totals_and_sources(self):
        self.model.run("nbv_open")
        self.change_world()
        self.model.run("nbv_refresh")
        self.assertEqual(self.totals(), {row["id"]: -row["id"] / 2000 for row in self.registry})
        self.assertEqual(self.model.arrays["nbv_test_source_snapshot"], [0.3])
        self.assertEqual(self.model.vars["nbv_snapshot_leader"], 42)
        self.assertEqual(self.capture_count, 2)

    def test_close_keeps_data_reopen_updates_it_and_remembers_page(self):
        self.model.run("nbv_open")
        self.model.run("nbv_select_page_4")
        before = self.totals()
        revision = self.model.vars["nbv_view_revision"]
        self.change_world()
        self.model.run("nbv_close")
        self.assertEqual(self.totals(), before)
        self.assertNotIn("nbv_window_open", self.model.flags)
        self.assertEqual(self.model.vars["nbv_view_revision"], revision + 1)
        self.assertEqual(self.capture_count, 1)
        self.model.run("nbv_open")
        self.assertEqual(self.model.vars["nbv_page"], 4)
        self.assertEqual(self.capture_count, 2)
        self.assertNotEqual(self.totals(), before)

    def test_prepare_without_snapshot_is_empty_and_does_not_capture(self):
        self.assertEqual(self.display(), {"high": [], "low": []})
        self.assertEqual(self.capture_count, 0)
        self.assertFalse(any(name.startswith("nbv_snapshot_total_") for name in self.model.vars))

    def test_hover_resolver_survives_expired_gui_temporaries(self):
        self.model.run("nbv_open")
        self.display()
        expected = self.model.arrays["nbv_high_entries_cache"][0]
        self.model.temp.clear()
        self.model.temp_arrays.clear()
        # The dynamic-list row supplies its own row id during tooltip lookup.
        self.model.temp["nbv_row_id"] = 1
        self.assertTrue(self.model.check(self.model.triggers["nbv_resolve_high_1"]))
        self.assertEqual(self.model.temp["nbv_entry_id"], expected)
        self.assertEqual(self.capture_count, 1)

    def test_capture_call_graph_is_restricted_to_refresh(self):
        for capture in ("nbv_capture_totals", "nbv_capture_source_snapshot"):
            callers = [effect.key for effect in self.effects if any(node.key == capture for node in walk(effect.value))]
            self.assertEqual(callers, ["nbv_refresh"])
        for effect in self.effects:
            if effect.key == "nbv_capture_totals":
                continue
            self.assertFalse(any(isinstance(node.value, str) and node.value.startswith("ROOT.modifier@")
                                 for node in walk(effect.value)), effect.key)
        self.assertFalse(any(isinstance(node.value, str) and node.value.startswith("ROOT.modifier@")
                             or isinstance(node.key, str) and node.key.startswith("ROOT.modifier@")
                             for node in walk(self.triggers)))


if __name__ == "__main__":
    unittest.main()
