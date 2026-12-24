"""Offline package and click-path checks for the six top-bar links."""
from hashlib import sha256
import re
import unittest

import build_bar as bar
import build_science
from light.build_light import archive
from test_preview import LANG, WINDOW, assignments, block
from test_science import tree
from validate_mod import ScriptModel, children, parse_script


SCIENCE_SHA256 = "90476b9b04bdcf10ab5fbab52d99f1dc6b77702e7af8f350409bf344cda89e16"
# An independent mapping catches a swap between flat and percentage rows.
EXPECTED = {
    3: ("political_power_factor", "pol_power", "百分比", "percentage"),
    4: ("political_power_gain", "pol_power", "固定", "flat"),
    5: ("stability_factor", "stability", "基础", "base"),
    6: ("war_support_factor", "war_support", "基础", "base"),
    229: ("command_power_gain", "cp", "固定", "flat"),
    230: ("command_power_gain_mult", "cp", "百分比", "percentage"),
}
TARGETS = {"pol_power": ("政治点数", "Political Power"), "stability": ("稳定度", "Stability"),
           "war_support": ("战争支持度", "War Support"), "cp": ("指挥点数", "Command Power")}


def scripts(files):
    return {path: parse_script(files[path].decode("utf-8-sig"), path)
            for path in (bar.GUI, WINDOW, bar.EFFECTS, bar.TRIGGERS)}


class BarTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.before_rows, cls.before = build_science.make_payload()
        cls.rows, cls.files = bar.make_payload()
        cls.prior, cls.now = scripts(cls.before), scripts(cls.files)
        cls.text = {k: data.decode("utf-8-sig") for k, data in cls.files.items() if not k.endswith(".dds")}

    def test_science_unchanged_and_no_fixture_payload(self):
        self.assertEqual(sha256(archive(self.before)).hexdigest(), SCIENCE_SHA256)
        self.assertEqual(self.rows, self.before_rows)
        self.assertEqual(len(self.rows), 528)
        self.assertEqual(self.files.keys(), self.before.keys())
        self.assertEqual({p for p, value in self.files.items() if value != self.before[p]},
                         {"descriptor.mod", WINDOW, bar.GUI, bar.EFFECTS, bar.TRIGGERS, *LANG.values()})
        self.assertEqual(self.files["descriptor.mod"],
                         self.before["descriptor.mod"].replace(b'version="0.5.0"', b'version="0.6.0"'))
        source = "\n".join(self.text.values())
        self.assertNotRegex(source, r"(?i)\b(?:probe[-_]|fixture\b|nb[drstuz]_|token:|sp:|tech:|"
                                    r"(?:log|on_startup|set_technology|has_idea|add_ideas|add_dynamic_modifier|"
                                    r"force_update_dynamic_modifier)\s*=)")
        self.assertEqual(source.count("ROOT.modifier@"), 528)
        self.assertEqual(len(re.findall(r"\bnbn_capture\s*=\s*yes\b", source)), 1)
        self.assertEqual(len(re.findall(r"\bnbv_refresh\s*=\s*yes\b", source)), 3)

    def test_only_index_layout_and_mapping_change(self):
        for path, key in ((bar.EFFECTS, "nbg_layout"), (bar.TRIGGERS, "nbq_mapped")):
            with self.subTest(path=path):
                self.assertEqual(tree([e for e in self.now[path] if e.key != key]),
                                 tree([e for e in self.prior[path] if e.key != key]))
        ids = {row["id"]: row["key"] for row in self.rows}
        self.assertEqual({i: ids[i] for i in EXPECTED}, {i: item[0] for i, item in EXPECTED.items()})
        self.assertEqual(bar.bar_navigation(self.rows),
                         {i: ("topbar", item[1], item[0]) for i, item in EXPECTED.items()})
        mapped = block(self.now[bar.TRIGGERS], "nbq_mapped", "OR")
        self.assertCountEqual([int(block(e.value, "nbv_entry_id")) for e in mapped],
                              [*EXPECTED, *bar.navigation(self.rows)])

    def test_all_fifty_clicks_preserve_previous_group_order_without_capture(self):
        model = ScriptModel(self.now[bar.EFFECTS], self.now[bar.TRIGGERS], effect_hooks={"nbn_capture": lambda _: None})
        old = ScriptModel(self.prior[bar.EFFECTS], self.prior[bar.TRIGGERS])
        old.run("nbg_layout")
        actions = block(self.now[bar.GUI], "scripted_gui", "nbv_main", "effects")
        model.execute(block(actions, "nbg_index_button_click"))
        metrics = list(model.arrays["nbv_high_entries_cache"])
        offsets = list(model.arrays["nbn_rows"])
        self.assertEqual(metrics, [*EXPECTED, *old.arrays["nbv_high_entries_cache"]])
        self.assertEqual(len(set(metrics)), 50)
        self.assertEqual(offsets, [10005, 1, 4] + [k if k > 10000 else k+6 for k in old.arrays["nbn_rows"]])
        self.assertFalse(model.arrays["nbv_low_entries_cache"])
        for offset in offsets:
            for col in (1, 2, 3):
                model.temp = {"nbv_row_id": offset}
                model.execute(block(actions, f"nbv_high_hitbox_{col}_click"))
                idx = offset + col - 2
                if idx >= len(metrics):  # Heading or trailing empty cell.
                    self.assertNotIn("nbq_active", model.flags)
                else:
                    self.assertIn("nbq_active", model.flags)
                    self.assertEqual(model.vars["nbq_metric"], metrics[idx])
                    model.run("nbq_return")
        self.assertNotIn("nbn_capture", model.effect_calls)
        self.assertNotIn("nbv_refresh", model.effect_calls)

    def test_four_transparent_frames_cover_six_metrics(self):
        def appended(path, key):
            prior = block(self.prior[path], key)
            now = block(self.now[path], key)
            if path == WINDOW:
                anchor = 'name = "nbq_companion"\n        orientation = '
                old = self.before[WINDOW].decode("utf-8-sig")
                expected = old.replace(anchor + "upper_right\n        position = { x = -524 y = 164 }",
                                       anchor + "lower_right\n        position = { x = -524 y = -284 }")
                self.assertNotEqual(old, expected)
                prior = block(parse_script(expected, path), key)
            self.assertEqual(tree(now[:len(prior)]), tree(prior))
            self.assertEqual(len(now)-len(prior), 4)
            return now[len(prior):]

        pins = appended(bar.GUI, "scripted_gui")
        windows = appended(WINDOW, "guiTypes")
        frames = {block(e.value, "name"): e.value for e in windows if e.key == "containerWindowType"}
        self.assertEqual(len(frames), 4)
        pinned = []
        for pin in pins:
            name = block(pin.value, "window_name")
            frame = frames.pop(name)
            self.assertEqual(block(pin.value, "parent_window_name"), "topbar")
            self.assertEqual(block(pin.value, "dirty"), "nbv_view_revision")
            self.assertFalse(children(pin.value, "effects"))
            self.assertEqual(block(frame, "iconType", "alwaystransparent"), "yes")
            self.assertEqual(block(frame, "clipping"), "no")
            visible = block(pin.value, "visible")
            self.assertEqual(block(visible, "has_country_flag"), "nbq_active")
            conditions = block(visible, "OR") if children(visible, "OR") else visible
            ids = [int(block(e.value, "nbq_metric")) for e in children(conditions, "check_variable")]
            spot = EXPECTED[ids[0]][1]
            self.assertCountEqual(ids, [i for i, row in EXPECTED.items() if row[1] == spot])
            self.assertEqual(assignments(block(frame, "position")), {"x": str(bar.SPOTS[spot][0]), "y": "2"})
            pinned.extend(ids)
        self.assertCountEqual(pinned, EXPECTED.keys())

    def test_bilingual_hints_and_snapshot_labels(self):
        for lang, path in LANG.items():
            en = lang == "english"
            self.assertTrue(self.files[path].startswith(b"\xef\xbb\xbf" + f"l_{lang}:".encode()))
            pairs = re.findall(r'^ (\w+):0 "(.*)"$', self.text[path], re.M)
            labels = dict(pairs)
            self.assertEqual(len(labels), len(pairs))
            self.assertRegex(labels["nbg_index_label"], r"\b50$")
            self.assertIn("Top bar" if en else "顶栏", labels["nbg_group_10005"])
            for prefix in ("nbq_route_", "nbq_selected_"):
                self.assertEqual({int(k[len(prefix):]) for k in labels if k.startswith(prefix) and k[len(prefix):].isdigit()},
                                 set(EXPECTED) | set(bar.navigation(self.rows)))
            for i, (_, spot, zh_hint, en_hint) in EXPECTED.items():
                with self.subTest(lang=lang, metric=i):
                    hint = labels[f"nbq_route_{i}"]
                    target = TARGETS[spot][en]
                    self.assertIn(target, hint)
                    self.assertIn(target, labels[f"nbv_row_tooltip_{i}"])
                    self.assertIn(en_hint if en else zh_hint, hint.lower())
                    self.assertIn("live" if en else "实时", hint.lower())
                    self.assertIn("*", labels[f"nbv_row_name_{i}"])
                    self.assertIn(f"[?nbv_snapshot_total_{i}|", labels[f"nbq_selected_{i}"])


if __name__ == "__main__":
    unittest.main()
