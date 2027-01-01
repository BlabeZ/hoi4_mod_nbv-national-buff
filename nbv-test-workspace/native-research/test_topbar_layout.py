"""Offline tests for local topbar overlays, with no game or Workshop dependency."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import json

import build_topbar as build
import check_layout
import topbar_layout as layout


def _fixture(tno=False):
    """Small independent GUI with decoy coordinates in text and comments."""
    def place(x, y):
        return f"position = {{ x={x} y={y} }}"

    def button(name, xy, gfx, extra=""):
        return (f'buttonType = {{ name="{name}" Orientation="UPPER_RIGHT"\n'
                f'  {place(*xy)} # preserve\n  quadTextureSprite = "{gfx}" {extra} }}\n')

    drawer = (-259, 34) if tno else (-289, 39)
    opened = (-495, 34) if tno else (-450, 39)
    controls = ((-171, 8), (-141, 8), (-106, 8)) if tno else ((-195, 6), (-165, 6), (-130, 6))
    branches = ((-270, -1), (-230, -1), (-190, 0)) if tno else ((-275, 8), (-226, 8), (-180, 8))
    menu = (204, 38) if tno else (217, 36)
    top = f"""guiTypes = {{
containerWindowType = {{ name="topbar" position={{x=-4 y=-1}}
# position = {{ x=-311 y=46 }} # 这行保留
instantTextBoxType = {{ text="show_position = {{ x=-450 y=39 }}" }}
containerWindowType = {{ name="toggle_music_commands_win" Orientation=upper_right
{place(*drawer)}
show_{place(*opened)}
size={{width=228 height=42}} background={{ quadTextureSprite="GFX_playlist_bg" }}
"""
    for name, pos in zip(("music_pause_button", "music_next_button", "musicplayer_button"), controls):
        top += button(name, pos, "GFX_" + name)
    top += """}
  iconType = { name="armyoverview_buttons_bg" spriteType="GFX_armyoverview_buttons_bg"
    position={x=-399 y=-2} Orientation=upper_right alwaystransparent=yes }
"""
    top += button("playlist_button", (-343, 2) if tno else (-311, 46), "GFX_playlist_button")
    top += f'containerWindowType = {{ name="country_menu_window" {place(*menu)}\n'
    for name, pos in zip(("army", "navy", "air"), branches):
        top += button(name + "_button", pos, f"GFX_{name}overview_button")
    top += "}\n}\n"
    if tno:
        top += 'containerWindowType = { name="topbar_endo_exo" position={x=-4 y=-1}\n'
        for name in ("exonym_button", "endonym_button", "default_button"):
            top += button(name, (-311, 40), "GFX_endo_exo_" + name, "scale=0.50")
        top += "}\n"
    top += "}\n"
    alerts = ('guiTypes = {\npositionType = { name="alerticon_offset" position={x=48 y=44} }\n'
              'positionType = { name="alerticon_startposition_extended"\n'
              + place(699 if tno else 718, 40 if tno else 38) + "\n}\n"
              'positionType = { name="alerticon_endposition"\n'
              + place(600 if tno else 315, 0) + "\n}\n}\n")
    return top.replace("\n", "\r\n").encode("utf-8-sig"), alerts.encode()


def assert_overview_row(test, files, *, tno=False):
    """Measure the actual entry, player and service controls in the same topbar."""
    one, named, point = check_layout.one, check_layout.named, check_layout.point

    def root(key, node="guiTypes"):
        return one(layout.parse_script(files[key].decode("utf-8-sig")), node)

    def xy(nodes, name):
        return point(named(nodes, name))

    binding = one(root(build.GUI, "scripted_gui"), "nbv_entry")
    test.assertEqual(one(binding, "parent_window_name"), "topbar")
    entry = named(root(build.UI), one(binding, "window_name"))
    test.assertEqual(one(entry, "orientation").lower(), "upper_right")
    test.assertEqual(xy(entry, "nbv_open_button"), (0, 0))
    size = one(entry, "size")
    test.assertEqual((int(one(size, "width")), int(one(size, "height"))), (38, 38))
    stats, sy = point(entry)
    bar = named(root(layout.TOPBAR), "topbar")
    menu = named(bar, "country_menu_window")
    music, my = xy(bar, "playlist_button")
    previous = stats
    for button in ("army_button", "navy_button", "air_button"):
        x, y = xy(menu, button)
        # Only the TNO air icon sits one pixel below the other two.
        offset = int(tno and button == "air_button")
        test.assertEqual(sy + offset, point(menu)[1] + y, button)
        test.assertLess(previous + 38, x, button)
        previous = x
    test.assertLessEqual(abs(my + 16 - sy - 19), 1)
    test.assertLess(music + 33, stats)

    drawer = named(bar, "toggle_music_commands_win")
    opened = int(one(one(drawer, "show_position"), "x"))
    edge = opened + int(one(one(drawer, "size"), "width"))
    for name, width in (("music_pause_button", 33), ("music_next_button", 33), ("musicplayer_button", 32)):
        test.assertLess(edge + xy(drawer, name)[0] + width, music, name)
    if not tno:
        alerts = root(layout.ALERTS)
        right = -xy(alerts, "alerticon_endposition")[0]
        start = xy(alerts, "alerticon_startposition_extended")[0]
        pitch = xy(alerts, "alerticon_offset")[0]
        pause = edge + xy(drawer, "music_pause_button")[0]
        test.assertLess(right, pause)
        for width in (1280, 1366, 1440, 1600, 1920, 2560):
            columns = (width + right - start) // pitch
            test.assertGreaterEqual(columns, 2, width)
            last_edge = start + (columns - 1) * pitch + 43
            test.assertLess(last_edge, width + pause - 4, width)


class Topbar(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.game = self.root / "game"
        self.top, self.alerts = _fixture()
        self.put(self.game, layout.TOPBAR, self.top)
        self.put(self.game, layout.ALERTS, self.alerts)
        self.put(self.game, "launcher-settings.json", json.dumps({"rawVersion": build.target.VERSION}).encode())
        self.put(self.game, "hoi4_rev.txt", build.target.REVISION.encode())

    @staticmethod
    def put(root, relative, data):
        file = root / relative
        file.parent.mkdir(exist_ok=True, parents=True)
        file.write_bytes(data)

    def test_vanilla_preserves_every_other_byte_and_sources(self):
        out = layout.overlays(self.game)
        expected = self.top.replace(b"\nshow_position = { x=-450", b"\nshow_position = { x=-498")
        expected = expected.replace(b"\n  position = { x=-311 y=46", b"\n  position = { x=-359 y=46")
        plate = (b'  iconType = {\r\n      name = "nbv_overview_backplate"\r\n'
                 b'      spriteType = "GFX_playlist_bg"\r\n      position = { x = -360 y = 39 }\r\n'
                 b'      Orientation = "UPPER_RIGHT"\r\n      alwaystransparent = yes\r\n  }\r\n')
        expected = expected.replace(b"  iconType = {", plate + b"  iconType = {")
        self.assertEqual(out, {layout.TOPBAR: expected, layout.ALERTS: self.alerts.replace(
            b"315", b"472").replace(b"718", b"710")})
        self.assertEqual((self.game / layout.TOPBAR).read_bytes(), self.top)
        self.assertEqual((self.game / layout.ALERTS).read_bytes(), self.alerts)
        for data in out.values():
            layout.parse_script(data.decode("utf-8-sig"))

    def test_use_the_active_mod_source_and_path(self):
        vanilla = layout.overlays(self.game)
        eaw = self.root / layout.EAW
        eaw.mkdir()
        self.assertEqual(layout.overlays(self.game, eaw), vanilla)
        for profile, key in ((layout.KR, layout.TOPBAR), (layout.CW, layout.CW_TOPBAR)):
            mod = self.root / profile
            marker = f"# {profile}\n".encode()
            self.put(mod, key, self.top + marker)
            self.assertEqual(layout.overlays(self.game, mod),
                             {key: vanilla[layout.TOPBAR] + marker, layout.ALERTS: vanilla[layout.ALERTS]})

    def test_tno_only_swaps_music_and_all_three_place_name_states(self):
        mod = self.root / layout.TNO
        top, alerts = _fixture(tno=True)
        self.put(mod, layout.TOPBAR, top)
        self.put(mod, layout.ALERTS, alerts)
        expected = (top.replace(b"x=-495 y=34", b"x=-535 y=34")
                    .replace(b"x=-343 y=2", b"x=-350 y=39").replace(b"x=-311 y=40", b"x=-343 y=2"))
        self.assertEqual(layout.overlays(self.game, mod), {layout.TOPBAR: expected})
        self.assertEqual(expected.count(b"x=-343 y=2"), 3)
        self.put(mod, layout.ALERTS, alerts.replace(b"600", b"315"))
        with self.assertRaises(ValueError):
            layout.overlays(self.game, mod)

    def test_fail_closed_on_wrong_geometry_duplicate_and_prepatched_inputs(self):
        changed = layout.overlays(self.game)
        for source in (self.top.replace(b"x=-275", b"x=-280"), self.top.replace(b"x=-450", b"x=-435"),
                       self.top.replace(b"width=228", b"width=229"), changed[layout.TOPBAR],
                       self.top.replace(b'name="playlist_button"', b'name="playlist_button" name="playlist_button"')):
            self.put(self.game, layout.TOPBAR, source)
            with self.assertRaisesRegex(ValueError, "topbar.gui"):
                layout.overlays(self.game)
        self.put(self.game, layout.TOPBAR, self.top)
        self.put(self.game, layout.ALERTS, changed[layout.ALERTS])
        with self.assertRaisesRegex(ValueError, "alerts.gui"):
            layout.overlays(self.game)

    def test_unknown_and_competing_sources_are_rejected(self):
        for profile in ("0000", layout.EAW, layout.CW):
            mod = self.root / profile
            self.put(mod, layout.TOPBAR, self.top)
            with self.assertRaises(ValueError):
                layout.overlays(self.game, mod)

    def test_complete_layout_has_separate_hit_targets(self):
        for tno in (False, True):
            mod = None
            if tno:
                mod = self.root / layout.TNO
                top, alerts = _fixture(True)
                self.put(mod, layout.TOPBAR, top)
                self.put(mod, layout.ALERTS, alerts)
            _, files = build.make_payload(self.game, mod)
            assert_overview_row(self, files, tno=tno)

    def test_local_output_verifies_and_will_not_overwrite_changes(self):
        dest = self.root / "build"
        result = build.build(self.game, root=dest)
        folder = Path(result["folder"])
        player = folder / "mod/nbv-native"
        self.assertEqual(player.with_suffix(".mod").read_bytes(),
                         (player / "descriptor.mod").read_bytes() + b'path="mod/nbv-native"\n')
        self.assertIn(b"nbv_overview_backplate", (player / layout.TOPBAR).read_bytes())
        self.assertEqual(list(folder.rglob("*.exe")), [])
        self.assertEqual(build.build(self.game, root=dest, verify_only=True), result)
        (player / layout.TOPBAR).write_bytes(b"local change")
        with self.assertRaisesRegex(ValueError, "Changed UI output"):
            build.build(self.game, root=dest)
        self.assertEqual((player / layout.TOPBAR).read_bytes(), b"local change")
        self.assertEqual((self.game / layout.TOPBAR).read_bytes(), self.top)


if __name__ == "__main__":
    unittest.main()
