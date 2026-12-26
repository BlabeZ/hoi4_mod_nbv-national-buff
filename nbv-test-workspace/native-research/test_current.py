"""Offline regression gates for the replacement build. No account or game launch."""
import hashlib
import json
from pathlib import Path
import os
import re
import shutil
import struct
import tempfile
import unittest

import build_current as current
import build_live as live
import catalog_ui as ui
import catalog_labels
import check_catalog as catalog
import check_layout
import live_image
import probe_current
import release_target as target
import test_live as old
from test_bar import scripts
from test_preview import LANG, block
from validate_mod import parse_script

HAS_GCC = os.name == "nt" and shutil.which("gcc.exe") and shutil.which("as.exe")


def localization(raw):
    assert raw.startswith(b"\xef\xbb\xbf")
    pairs = re.findall(r'^ (\w+):0 "(.*)"$', raw.decode("utf-8-sig"), re.M)
    assert len(dict(pairs)) == len(pairs)
    return dict(pairs)


class Candidate(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows, cls.files = current.make_payload()
        cls.old_rows, cls.old_files = live.make_payload()
        cls.parsed = scripts(cls.files)
        cls.gui = block(cls.parsed[live.GUI], "scripted_gui")
        cls.text = {k: data.decode("utf-8-sig") for k, data in cls.files.items() if not k.endswith(".dds")}

    # Run the exact 0.7.0 traversal on the new generated files, including blanks,
    # all 528 pins, page memory, 50 old locators and the old save's zero preference.
    totals_model = old.LiveMod.totals_model
    test_six_pages = old.LiveMod.test_scripted_gui_all_six_categories_and_return_without_recapture
    test_filter = old.LiveMod.test_existing_filtered_games_respected_and_fifty_locators_retained

    def test_no_test_hooks_or_periodic_capture(self):
        self.assertEqual(self.old_rows, self.rows)
        self.assertEqual(set(self.files), set(self.old_files))
        self.assertLess(sum(map(len, self.files.values())), sum(map(len, self.old_files.values())) * 0.9)
        for path, text in self.text.items():
            if not path.endswith(".yml"):
                parse_script(text, path)
        self.assertEqual(block(parse_script(self.text["descriptor.mod"]), "supported_version"), target.VERSION)
        self.assertNotRegex("\n".join(self.text.values()),
                            r"(?i)\b(?:on_startup|on_(?:daily|weekly|hourly|monthly)|add_ideas|add_dynamic_modifier|"
                            r"force_update_dynamic_modifier|log)\s*=|nbtest_|NBV-Extra|NBXPlus|NBL_DONE")
        self.assertEqual(self.text[live.EFFECTS].count("ROOT.modifier@"), 528)
        self.assertEqual(len(re.findall(r"\bnbv_capture_totals\s*=\s*yes\b", self.text[live.EFFECTS])), 1)
        self.assertEqual(block(self.gui, "nbx_catalogue", "dirty"), "nbv_view_revision")
        self.assertNotIn("dirty", [x.key for x in block(self.gui, "nbx_breakdown")])
        self.assertNotIn("raid_filter", self.text[live.GUI])

    def test_workshop_mount_order_in_both_descriptors(self):
        descriptor = self.files["descriptor.mod"]
        entries = block(parse_script(descriptor.decode()), "dependencies")
        self.assertEqual([e.value for e in entries], ["Kaiserreich", "Equestria at War",
                         "The New Order: Last Days of Europe", "Collapsing World: Rise of Radicalism"])
        self.assertEqual(current.player_files()[f"mod/{current.MOD}.mod"],
                         descriptor + f'path="mod/{current.MOD}"\n'.encode())
        self.assertNotIn("common/achievements.txt", self.files)
        self.assertNotIn("replace_path", self.text["descriptor.mod"])

    def test_compressed_dispatch_exact_integer_domain(self):
        model = self.totals_model()
        ids = {row["id"] for row in self.rows}
        for n in range(-2, max(ids)+4):
            model.temp = {"nbv_entry_id": n}
            self.assertEqual(model.check(model.triggers["nbq_mapped"]), n in ids, n)

    def test_exact_hover_expansion_and_two_languages(self):
        tables = []
        # Decode the shipped keys here for a field-by-field comparison with
        # the original tables. Also check the live dynamic selector strings.
        reverse = {v: k for k, v in ui.ROW_KEYS.items()}
        self.assertEqual(len(reverse), 9)
        short = re.compile(r'(?<!\w)(' + '|'.join(reverse) + r')(?=\d+\b|\[\?)')
        def expand(value):
            return short.sub(lambda m: reverse[m[1]], value)
        dispatch = self.text[live.SLOC]
        for prefix, packed in ui.ROW_KEYS.items():
            self.assertIn(f'"{packed}[?', dispatch)
            self.assertNotIn(f'"{prefix}[?', dispatch)
        self.assertEqual(ui.compact_row_keys(expand(dispatch)), dispatch)
        for path in LANG.values():
            before = localization(self.old_files[path])
            raw = localization(self.files[path])
            self.assertEqual(sum(v.endswith("$nbxh$") for v in raw.values()), len(self.rows))
            self.assertIn("nbxh", raw)
            for prefix in reverse:
                self.assertEqual({int(k[4:]) for k in raw if k.startswith(prefix) and k[4:].isdigit()},
                                 {r["id"] for r in self.rows})
            now = {expand(k): expand(v) for k, v in raw.items()}
            self.assertEqual(len(now), len(raw))
            tables.append(now)
            for r in self.rows:
                suffix = str(r["id"])
                name = "nbv_row_tooltip_" + suffix
                def titles(s):
                    return re.sub(r"\$(nbv_row_name_\d+)\$", lambda m: now[m[1]], s)
                expanded = titles(re.sub(r"\$(\w+)\$", lambda m: now[m[1]], now[name]))
                self.assertEqual(expanded, before[name], name)
                for prefix in ("nbq_selected_", "nbq_route_", "nbl_previous_", "nbl_lines_", "nbl_page_",
                               "nbl_stat_", "nbv_row_value_", "nbv_row_name_"):
                    if r["id"] in ui.INDIRECT and prefix in ("nbv_row_value_", "nbl_previous_"):
                        self.assertEqual(now[prefix + suffix], f"[?ROOT.NBVH{r['id']:03}_{r['key']}]")
                    else:
                        self.assertEqual(titles(now[prefix + suffix]), before[prefix + suffix])
            self.assertEqual(sum("ROOT.NBVH" in s for s in now.values()), 216)
            refs = set(re.findall(r'\b(?:text|pdx_tooltip|buttonText)\s*=\s*"(nbx_\w+)"', self.text[live.UI]))
            self.assertTrue(refs)
            self.assertFalse(refs - now.keys())
            self.assertEqual({k for k in now if k.startswith("nbx_group_")}, {f"nbx_group_{i}" for i in range(7)})
            for i in range(ui.SLOTS):
                self.assertEqual(now[f"nbx_name{i}"], f"[?ROOT.NBVXName{i}]")
                self.assertEqual(now[f"nbx_value{i}"], f"[?ROOT.NBVXCalc{i}]")
                self.assertIn(f"NBVXLive{i}", now[f"nbx_tip{i}"])
            self.assertEqual(now["nbx_count"], "[?ROOT.NBVXBookX]")
        self.assertEqual(tables[0].keys(), tables[1].keys())

    def test_private_labels_and_script_spacing(self):
        labels = catalog_labels.messages()
        self.assertTrue(all(k.startswith(("nbw_", "nbf_")) for k in labels))
        names = sorted(k[4:] for k in labels)
        self.assertEqual(len(names), len(set(names)))
        additional = sorted(catalog_labels.overhaul_names())
        self.assertEqual(len(additional), 57)
        self.assertEqual(hashlib.sha256("\n".join(additional).encode()).hexdigest(),
                         "efd389bf1e4bb83ad072a997f2c8fd62a023f20e31f912aa4b83d70fc5e7f538")
        self.assertTrue(set(additional) <= set(names))
        generated = sorted(catalog_labels.generated_names())
        self.assertEqual(len(generated), 575)
        self.assertEqual(hashlib.sha256("\n".join(generated).encode()).hexdigest(),
                         "9e94825780dfa12b795fff6991346e9d4df775fa230ba5c15c3a5797257cb87c")
        self.assertTrue(set(generated) <= set(names))
        self.assertTrue(set(generated).isdisjoint(additional))
        self.assertEqual(len([k for k in generated if k.endswith("_drift")]), 27)
        self.assertEqual(labels["nbf_national_socialism_1_drift"][0], "$national_socialism$（分支 1）每日支持率变化")
        plain = catalog_labels.plain_names()
        self.assertEqual({k[4:] for k in labels if k.startswith("nbf_")},
                         plain.keys() | {k for k in generated if k.endswith("_drift")})
        self.assertEqual(len(plain), 33)
        self.assertTrue(all(not set(v) & set("£§[$") for pair in plain.values() for v in pair))
        self.assertIn("实习医师", labels["nbf_MEX_ds_intern_radicalism_monthly"][0])
        self.assertEqual(labels["nbw_defense_minister_cost_factor"][1], "$defense_minister$ cost")
        self.assertEqual(max(map(len, names)), 93)
        original = sorted(set(names) - set(additional) - set(generated) - plain.keys())
        self.assertEqual(len(original), 365)
        self.assertEqual(hashlib.sha256("\n".join(original).encode()).hexdigest(),
                         "c85a87bb169603d55c8d96242d8432021ec87010c75ce8e1a7b1022a2ea2c025")
        self.assertEqual(labels["nbw_weather_magic_daily_gain"], ("每日天气魔力增长", "Daily weather magic gain"))
        self.assertTrue(all(0 < len(k[4:]) <= 96 and all(v) for k, v in labels.items()))
        for path in LANG.values():
            table = localization(self.files[path])
            self.assertFalse(set(names) & table.keys())
            for key, pair in labels.items():
                self.assertEqual(table[key], pair["english" in path])
        s = 'quoted = { x = "a = b # { }" } # keep = { }\n'
        self.assertEqual(ui.compact(s), 'quoted={x="a = b # { }"}# keep = { }\n')
        for path in (live.EFFECTS, live.UI, live.GUI, live.SLOC, live.TRIGGERS, "interface/nbv_modifier_icons.gfx"):
            source = self.old_files[path].decode("utf-8-sig")
            self.assertEqual(parse_script(source), parse_script(ui.compact(source)))

    def test_eaw_tooltip_titles_are_short_distinct_and_static(self):
        titles = catalog_labels.eaw_titles()
        self.assertEqual(len(titles), 30)
        for language in (0, 1):
            values = [pair[language] for pair in titles.values()]
            self.assertEqual(len(set(values)), len(values))
            for title in values:
                self.assertEqual(title, title.strip())
                self.assertLessEqual(len(title), (32, 68)[language])
                self.assertNotRegex(title, r"[\r\n\[\]£§$]|\\n")
        self.assertIn("Resistance target", titles["KXN_Overexpansion_Modifier"][1])
        self.assertIn("建造速度", titles["KXN_Tributary_Taxation_Modifier"][0])
        for code, threshold in zip("ABCDEF", ("<15", ">15", ">25", ">35", ">45", ">55"), strict=True):
            for title in titles["KIR_DEL_War_Limit_M3" + code]:
                self.assertIn(threshold, title)

    def test_every_catalogue_control_and_no_snapshot_recapture(self):
        m = self.totals_model()
        m.run("nbv_open")
        m.run("nbv_select_page_4")
        prior = list(m.arrays["nbn_rows"])

        def click(window, name):
            self.assertTrue(m.check(block(self.gui, window, "visible")))
            m.execute(block(self.gui, window, "effects", name + "_click"))

        listing, detail = "nbx_catalogue", "nbx_breakdown"
        click("nbv_main", "nbx_tab")
        self.assertNotIn("nbv_window_open", m.flags)
        for kind in range(7):
            click(listing, f"nbx_g{kind}")
            self.assertEqual((m.vars["nbx_kind"], m.vars["nbx_page"]), (kind, 0))
            click(listing, "nbx_prev_ten")
            self.assertEqual(m.vars["nbx_page"], -10)
            click(listing, "nbx_next_ten")
            self.assertEqual(m.vars["nbx_page"], 0)
            click(listing, "nbx_prev")
            self.assertEqual(m.vars["nbx_page"], -1)
            for slot in range(ui.SLOTS):
                click(listing, f"nbx_row{slot}")
                self.assertEqual((m.vars["nbx_slot"], m.vars["nbl_page"]), (slot, 0))
                self.assertFalse(m.check(block(self.gui, listing, "visible")))
                click(detail, "nbx_lines_next")
                self.assertEqual(m.vars["nbl_page"], 1)
                click(detail, "nbx_lines_prev")
                self.assertEqual(m.vars["nbl_page"], 0)
                click(detail, "nbx_more_back")
                self.assertEqual(m.vars["nbx_page"], -1)
            click(listing, "nbx_next")
            click(listing, "nbx_reload")
        click(listing, "nbx_back")
        self.assertIn("nbv_window_open", m.flags)
        self.assertEqual(m.vars["nbv_page"], 4)
        self.assertEqual(m.arrays["nbn_rows"], prior)
        self.assertEqual(m.effect_calls.count("nbv_capture_totals"), 1)
        click("nbv_main", "nbx_tab")
        click(listing, "nbx_row1")
        click(detail, "nbx_more_close")
        self.assertEqual(m.vars["nbx_view"], 0)
        m.run("nbv_open")
        click("nbv_main", "nbx_tab")
        click(listing, "nbx_close")
        self.assertEqual(m.vars["nbx_view"], 0)

    def test_layout_markers_are_exclusive_and_do_not_change_the_selected_metric(self):
        for kr, tno in ((False, False), (True, False), (False, True), (True, True)):
            view = check_layout.Visibility(self.files, kr=kr, tno=tno)
            m = self.totals_model()
            m.run("nbg_layout")
            metrics = set(m.arrays["nbv_high_entries_cache"])
            hidden = {250, 249, 252, 353, 251, 339, 296, 341, 345} if tno else set()
            for metric in metrics:
                frames = list(view.frames_for(metric))
                self.assertEqual(len(frames), int(metric not in hidden))
                name = view.label("NbqLocation")
                if metric in hidden:
                    self.assertEqual(name, "nbx_tno_hidden")
                elif tno and metric in (426, 439):
                    self.assertEqual(name, f"nbx_tno_{metric}")
                    self.assertEqual(frames[0], ("navy_chief", "upper_left", -6 if metric == 426 else 154, 227))
                else:
                    self.assertEqual(name, "nbvr[?nbq_metric]")
            self.assertEqual(list(view.frames_for(5))[0][2], 181 if tno else 246 if kr else 173)
            self.assertFalse(list(view.frames_for(255)))
            view.flags.clear()
            self.assertFalse(list(view.frames_for(6)))
            view.temp["nbv_row_id"] = 10003
            self.assertEqual(view.label("NbgGroup"), "nbx_tno_special" if tno else "nbg_group_[?nbv_row_id]")

    def test_click_targets_have_space_and_bindings(self):
        root = block(self.parsed[live.UI], "guiTypes")
        by_name = {block(w.value, "name"): w.value for w in root if w.key == "containerWindowType"}
        for view in ("nbx_catalogue", "nbx_breakdown"):
            content = by_name[block(self.gui, view, "window_name")]
            width = int(block(content, "size", "width"))
            height = int(block(content, "size", "height"))
            rects = []
            for w in content:
                if w.key not in {"buttonType", "instantTextboxType"}:
                    continue
                body = w.value
                name = block(body, "name")
                x, y = (int(block(body, "position", ax)) for ax in ("x","y"))
                if x < 0:
                    x += width
                if w.key == "buttonType":
                    sprite = block(body, "quadTextureSprite")
                    block(self.gui, view, "effects", name + "_click")
                    if sprite == "GFX_closebutton":
                        w1, h1 = 34, 34
                    elif sprite == "GFX_button_123x34":
                        w1, h1 = 123, 34
                    else:
                        w1, h1 = (int(block(body, "size", a)) for a in ("x", "y"))
                    for other, ox, oy, ex, ey in rects:
                        self.assertTrue(x >= ex or x+w1 <= ox or y >= ey or y+h1 <= oy, (name, other))
                    rects.append((name,x,y,x+w1,y+h1))
                else:
                    w1, h1 = (int(block(body, a)) for a in ("maxWidth", "maxHeight"))
                self.assertTrue(0 <= x < x+w1 <= width and 0 <= y < y+h1 <= height, name)
        entry = by_name["nbv_entry_window"]
        self.assertEqual(block(entry, "orientation"), "lower_right")
        self.assertLessEqual(int(block(entry, "position", "y")) + 77, -478)
        self.assertGreaterEqual(720 + int(block(entry, "position", "y")), 135)
        self.assertLess(self.text[live.UI].index('"nbx_header_bg"'), self.text[live.UI].index('"nbx_close"'))
        for width, height in ((1280,720),(1366,768),(1920,1080),(2560,1440)):
            for axis, size in (("x", width), ("y",height)):
                pos = int(block(entry,"position",axis)) + size
                self.assertTrue(0 <= pos <= size - 77)

    def test_new_probe_is_after_build_and_isolated(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            player = root / "player"
            for name, data in self.files.items():
                f = player / name
                f.parent.mkdir(parents=True, exist_ok=True)
                f.write_bytes(data)
            for lang, tag in (("english", "ENG"), ("simp_chinese", "GER")):
                folder = root / tag
                marker = probe_current.generate(folder, player, lang, tag)
                data = (folder / "fixture/events/staff.txt").read_text("utf8")
                self.assertEqual(data.count(marker), 1)
                self.assertGreaterEqual(probe_current.PAGES, 16)
                self.assertEqual(data.count("NBX ROW "), 10 * probe_current.PAGES)
                self.assertEqual(data.count("NBX ITEM "), 10 * probe_current.LIST_PAGES)
                self.assertEqual(data.count("NBX LIST "), probe_current.LIST_PAGES)
                self.assertEqual(data.count("NBL LONG "), 1)
                self.assertEqual(data.count("NBL CURSOR "), 9)
                self.assertEqual(data.count('log = "NBL BASE '), 528)
                self.assertNotIn("NBX ROW", self.text[live.GUI])
                self.assertNotIn("NBX ITEM", self.text[live.GUI])
                self.assertEqual(json.loads((folder / "profile/dlc_load.json").read_bytes())["disabled_dlcs"], [])
                for f in (folder / "fixture").rglob("*.txt"):
                    parse_script(f.read_text("utf-8-sig"), f.name)
                with self.assertRaises(FileExistsError):
                    probe_current.generate(folder, player, lang, tag)

    @unittest.skipUnless(HAS_GCC, "Requires MinGW64")
    def test_native_reader_with_unseen_modifiers(self):
        with catalog.fixture() as exe:
            words = [word for group in ui.HINT_WORDS.values() for word in group.split()]
            data = [catalog.Definition(f"Example_{word.upper()}_n", frozenset({"country"}), "number")
                    for word in words + ["air_tax", "aircrafts", "z", "a", "artilleryman"]]
            self.assertEqual(catalog.exercise(exe, self.rows, data)["custom"], len(data))
            for amount in (1, 9, 10, 11, 20, 21, 101, 521):
                data = [catalog.Definition(f"Example_{n}_GDP", frozenset({"country"}), "number")
                        for n in range(amount)]
                outcome = catalog.exercise(exe, self.rows, data)
                self.assertEqual(outcome["custom"], amount)


class Binary(unittest.TestCase):
    def test_private_output_and_changed_sources(self):
        self.assertNotEqual(live_image.ORIGINAL, target.RETAIL)
        self.assertNotEqual(live_image.DERIVED, current.PROGRAM)
        with self.assertRaises(ValueError):
            current.replacement(b"Not a game")
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / "hoi4.exe"
            source.write_bytes(b"wrong")
            with self.assertRaises(ValueError):
                current.build(source, Path(folder) / "out")
            self.assertFalse((Path(folder) / "out").exists())
            self.assertEqual(source.read_bytes(), b"wrong")
        player, manifest, expected = current.expected()
        self.assertFalse([k for k in player if k.endswith((".exe",".dll",".cmd",".py"))])
        self.assertEqual(expected["game/hoi4.exe"], current.PROGRAM)
        self.assertEqual(json.loads(manifest)["source_sha256"], target.RETAIL)
        self.assertNotIn("NBV-Setup.exe", player)

    @unittest.skipUnless(HAS_GCC, "Requires MinGW64")
    def test_binary_layout_unwind_and_localization_only(self):
        parts = current.assemble()
        self.assertEqual(hashlib.sha256(b"".join(parts)).hexdigest(), current.COMPONENT)
        code, unwind, pdata = parts
        blocks = dict(live_image.layout_parts(*parts, extra_space=current.EXTRA_SPACE))
        section = struct.unpack("<8s8I", blocks[live_image.TABLE+240])
        self.assertEqual(section[-1], 0x60000020)
        self.assertLessEqual(len(code)+len(unwind),4096)
        self.assertEqual(section[1],len(code)+len(unwind))
        self.assertGreater(len(pdata),24)
        allowed = {site - 0xc00 for site, _ in (*live_image.SITES, *live_image.DECIMALS)} | {0x5a1a61-0xc00}
        self.assertEqual({k for k in blocks if 0x400 <= k < live_image.PDATA}, allowed)
        for n,(begin,end,info) in enumerate(struct.iter_unpack("<III",pdata)):
            off=live_image.PDATA + live_image.EXTENT + 12*n
            entry=struct.unpack("<III",blocks[off])
            self.assertEqual(entry,tuple(live_image.START+v for v in (begin,end,len(code)+info)))
        for broken in (pdata[:23], pdata*10, pdata[12:24]+pdata[:12]):
            self.assertRaises(ValueError,live_image.layout_parts,code,unwind,broken,extra_space=current.EXTRA_SPACE)
