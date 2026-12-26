"""Offline checks for the topbar entry, independent of playset-specific overlays."""
import struct
import unittest

import build_current
import build_live as live
import build_topbar
import check_layout
import test_live
from test_bar import scripts
from test_current import localization
from test_preview import LANG, block
from validate_mod import parse_script, walk


ART = {
    "GFX_nbv_overview": "gfx/interface/nbv/overview.dds",
    "GFX_nbv_overview_selected": "gfx/interface/nbv/overview_selected.dds",
}
SOCKET = "gfx/interface/nbv/overview_socket.dds"


class TopbarEntry(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows, cls.files = build_topbar.core()
        cls.parsed = scripts(cls.files)
        cls.gui = block(cls.parsed[live.GUI], "scripted_gui")
        cls.binding = block(cls.gui, "nbv_entry")
        cls.windows = block(cls.parsed[live.UI], "guiTypes")
        cls.entry = check_layout.named(cls.windows, "nbv_entry_window")
        cls.button = block(cls.entry, "buttonType")

    totals_model = test_live.LiveMod.totals_model

    def test_core_keeps_previous_contents_and_size_budget(self):
        previous_rows, previous = build_current.make_payload()
        old_rows, old = live.make_payload()
        self.assertEqual(self.rows, previous_rows)
        self.assertEqual(self.rows, old_rows)
        # The same 0.7 size baseline as test_current, including the two new textures.
        self.assertLess(sum(map(len, self.files.values())), sum(map(len, old.values())) * 0.9)
        self.assertEqual(set(self.files), set(previous) | set(ART.values()) | {SOCKET})
        self.assertEqual(set(previous), set(old))
        editable = {live.UI, live.GUI, live.SLOC, "interface/nbv.gfx", "descriptor.mod", *LANG.values()}
        for path in previous.keys() - editable:
            self.assertEqual(self.files[path], previous[path], path)
        self.assertEqual(self.files["descriptor.mod"],
                         previous["descriptor.mod"].replace(b'version="0.8.7"', b'version="0.8.9"'))
        for lang, title in (("simp_chinese", "国家修正统计"), ("english", "National modifiers")):
            path = LANG[lang]
            expected = localization(previous[path]) | {"nbv_entry_tooltip": title}
            self.assertEqual(localization(self.files[path]), expected)
        self.assertNotIn(b"raid_filter", self.files[live.GUI])

    def test_only_one_button_in_the_overview_row(self):
        self.assertEqual(block(self.binding, "window_name"), "nbv_entry_window")
        self.assertEqual(block(self.binding, "parent_window_name"), "topbar")
        self.assertEqual(block(self.entry, "orientation"), "upper_right")
        names = [e.value for e in walk(self.windows) if e.key == "name"]
        self.assertEqual(names.count("nbv_open_button"), 1)
        self.assertNotIn("nbv_entry_icon", names)
        self.assertNotIn(b"GFX_ledger_button", self.files[live.UI])
        self.assertEqual(block(self.button, "name"), "nbv_open_button")
        self.assertEqual(check_layout.point(self.button), (0, 0))
        self.assertEqual(block(self.button, "quadTextureSprite"), "GFX_nbv_overview")
        x, y = check_layout.point(self.entry)
        w, h = (int(block(self.entry, "size", axis)) for axis in ("width", "height"))
        self.assertEqual((x, y, w, h), (-323, 44, 38, 38))
        if any(e.key == "size" for e in self.button):
            self.assertEqual(tuple(int(block(self.button, "size", a)) for a in ("x", "y")), (w, h))
        for width, height in ((1280, 720), (1366, 768), (1600, 900), (1920, 1080), (2560, 1440)):
            self.assertTrue(0 <= width + x < width + x + w <= width)
            self.assertTrue(0 <= y < y + h <= height)

    def test_both_overview_textures_are_shipped(self):
        sprites = block(parse_script(self.files["interface/nbv.gfx"].decode("utf-8-sig")), "spriteTypes")
        rim = block(self.entry, "iconType")
        self.assertEqual(block(rim, "alwaystransparent"), "yes")
        self.assertEqual(block(check_layout.named(sprites, block(rim, "spriteType")), "texturefile"), SOCKET)
        self.assertEqual(struct.unpack_from("<4sI4xII", self.files[SOCKET]), (b"DDS ", 124, 48, 48))
        for name, path in ART.items():
            with self.subTest(sprite=name):
                self.assertEqual(block(check_layout.named(sprites, name), "texturefile"), path)
                dds = self.files[path]
                self.assertEqual(len(dds), 128 + 38 * 38 * 4)
                self.assertEqual(struct.unpack_from("<4sI4xII", dds), (b"DDS ", 124, 38, 38))
                alpha = dds[131::4]
                self.assertEqual([alpha[i] for i in (0, 37, -38, -1)], [0] * 4)
                self.assertEqual(alpha[19 * 38 + 19], 255)
        normal, selected = ART.values()
        self.assertNotEqual(self.files[normal], self.files[selected])

    def test_tno_entry_only_changes_position_and_art(self):
        rows, files = build_topbar.core(tno=True)
        self.assertEqual(rows, self.rows)
        self.assertEqual(files.keys(), self.files.keys())
        for path in files.keys() - {live.UI, *ART.values()}:
            self.assertEqual(files[path], self.files[path], path)
        root = block(parse_script(files[live.UI].decode("utf-8-sig")), "guiTypes")
        self.assertEqual(check_layout.point(check_layout.named(root, "nbv_entry_window")), (-310, 37))
        self.assertEqual(files[live.UI], self.files[live.UI].replace(b"x=-323 y=44", b"x=-310 y=37", 1))
        for path in ART.values():
            self.assertEqual(files[path][:128], self.files[path][:128])
            self.assertEqual(len(files[path]), len(self.files[path]))
            self.assertNotEqual(files[path][128:], self.files[path][128:])
        normal, selected = ART.values()
        self.assertNotEqual(files[normal], files[selected])

    def test_click_toggles_panel_and_selected_texture(self):
        self.assertEqual(block(self.button, "pdx_tooltip"), "nbv_entry_tooltip")
        click = block(self.binding, "effects", "nbv_open_button_click")
        self.assertEqual(block(click, "nbv_toggle"), "yes")
        image = block(self.binding, "properties", "nbv_open_button", "image")
        self.assertEqual(image, "[nbv_overview_sprite]")
        dirty = block(self.binding, "dirty")
        self.assertEqual(dirty, "nbv_view_revision")
        labels = parse_script(self.files[live.SLOC].decode("utf-8-sig"))
        selector = check_layout.named([e for e in labels if e.key == "defined_text"], image[1:-1])
        choices = [e.value for e in selector if e.key == "text"]
        self.assertEqual(block(choices[0], "trigger", "has_country_flag"), "nbv_window_open")
        model = self.totals_model()

        def active_texture():
            for choice in choices:
                if not any(e.key == "trigger" for e in choice) or model.check(block(choice, "trigger")):
                    return block(choice, "localization_key")
            self.fail("No matching overview texture")

        self.assertEqual(active_texture(), "GFX_nbv_overview")
        for opened in (True, False):
            self.assertTrue(model.check(block(self.binding, "visible")))
            revision = model.vars.get(dirty, 0)
            model.execute(click)
            self.assertNotEqual(model.vars.get(dirty, 0), revision)
            self.assertEqual(model.check(block(self.gui, "nbv_main", "visible")), opened)
            self.assertEqual(active_texture(), "GFX_nbv_overview_selected" if opened else "GFX_nbv_overview")
