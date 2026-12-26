"""Offline 0.7 checks. No installed game, running processes or raw logs needed."""
from decimal import Decimal
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shutil
import struct
import tempfile
import unittest
from zipfile import ZipFile

import build_bar
import build_live as live
from check_live import as_value, check_pages, keyed
import live_image as image
import package_live as package
import probe_live
from test_bar import scripts
from test_preview import LANG, block, assignments
from validate_mod import ScriptModel

BASE = Path(__file__).resolve().parent
EV = BASE / "evidence"
DIST = BASE.parents[1] / "dist"
COUNTS = [86, 99, 160, 89, 48, 46]


class LiveMod(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows, cls.files = live.make_payload()
        cls.parsed = scripts(cls.files)
        cls.all_text = "\n".join(v.decode("utf-8-sig") for k, v in cls.files.items() if not k.endswith(".dds"))

    def test_no_test_mod_or_state_changes_in_player_build(self):
        _, old = build_bar.make_payload()
        self.assertEqual(set(self.files) - set(old), {"interface/nbl_sources.gfx"})
        self.assertFalse(set(old) - set(self.files))
        self.assertEqual({k for k in old if old[k] != self.files[k]},
                         {live.EFFECTS, live.GUI, live.UI, live.SLOC, live.TRIGGERS,
                          *LANG.values(), "descriptor.mod"})
        self.assertEqual(self.all_text.count("ROOT.modifier@"), 528)
        self.assertNotRegex(self.all_text, r"\b(?:nbtest_|nbt_|NBL_DONE|NBV-[AB]\d\d|add_ideas\s*=|"
                            r"add_dynamic_modifier\s*=|force_update_dynamic_modifier\s*=|on_startup\s*=|log\s*=)")
        self.assertNotIn("unused_unknown_test_key", self.all_text)
        for label in probe_live.LABELS.values():
            for name in label:
                self.assertNotIn(name, self.all_text)
        pin = assignments(block(self.parsed[live.EFFECTS], "nbq_pin")[0].value)
        self.assertEqual(pin, {"nbl_page": "0"})

    def totals_model(self):
        # The legacy offline interpreter does not implement else_if. Exercise
        # the real totals branch only after checking the active list selector.
        def layout(model):
            self.assertEqual(model.vars.get("nbn_list", 0), 0)
            model.run("nbn_totals_layout")

        self.assertEqual(block(self.parsed[live.EFFECTS], "nbn_set_rows", "else", "nbn_totals_layout"), "yes")
        return ScriptModel(self.parsed[live.EFFECTS], self.parsed[live.TRIGGERS],
                           effect_hooks={"nbn_capture": lambda _: None, "nbn_set_rows": layout})

    def test_scripted_gui_all_six_categories_and_return_without_recapture(self):
        model = self.totals_model()
        model.run("nbv_open")
        self.assertIn("nbv_show_zero", model.flags)
        events = block(self.parsed[live.GUI], "scripted_gui", "nbv_main", "effects")
        calls = list(model.effect_calls)
        opened = []
        for page, expected in enumerate(COUNTS, 1):
            model.run(f"nbv_select_page_{page}")
            seen = []
            for offset in list(model.arrays["nbn_rows"]):
                band = "high" if offset > 0 else "low"
                limit = 3 if band == "high" else 4
                cache = model.arrays[f"nbv_{band}_entries_cache"]
                for column in range(1, limit+1):
                    model.temp = {"nbv_row_id": offset}
                    model.vars["nbl_page"] = -3
                    model.execute(block(events, f"nbv_{band}_hitbox_{column}_click"))
                    index = abs(offset) + column - 2
                    if index >= len(cache):
                        self.assertNotIn("nbq_active", model.flags)
                        continue
                    self.assertIn("nbq_active", model.flags)
                    self.assertNotIn("nbv_window_open", model.flags)
                    self.assertEqual(model.vars["nbq_metric"], cache[index])
                    self.assertEqual(model.vars["nbl_page"], 0)
                    seen.append(cache[index])
                    model.run("nbq_return")
                    self.assertEqual(model.vars["nbv_page"], page)
                    self.assertIn("nbv_window_open", model.flags)
            self.assertEqual(len(seen), expected)
            opened.extend(seen)
        self.assertCountEqual(opened, [r["id"] for r in self.rows])
        for name in ("nbn_capture", "nbv_refresh", "nbv_capture_totals"):
            self.assertEqual(list(model.effect_calls).count(name), calls.count(name))

    def test_existing_filtered_games_respected_and_fifty_locators_retained(self):
        model = self.totals_model()
        model.flags.add("nbv_light_filter_initialized")
        model.run("nbv_open")
        self.assertNotIn("nbv_show_zero", model.flags)
        model.run("nbg_layout")
        old_ids = set(model.arrays["nbv_high_entries_cache"])
        self.assertEqual(len(old_ids), 50)
        self.assertNotIn(255, old_ids)
        self.assertIn(3, old_ids)
        self.assertEqual(next(r["key"] for r in self.rows if r["id"] == 255), probe_live.TARGET)

    def test_two_locales_and_every_selection_route(self):
        for path in LANG.values():
            raw = self.files[path]
            self.assertTrue(raw.startswith(b"\xef\xbb\xbf"))
            pairs = re.findall(r'^ (\w+):0 "([^"\n]*)"$', raw.decode("utf-8-sig"), re.M)
            table = dict(pairs)
            self.assertEqual(len(table), len(pairs))
            for row in self.rows:
                i, key = row["id"], row["key"]
                with self.subTest(i=i, file=path):
                    self.assertIn(f"[?ROOT.NBVCalc_{key}]", table[f"nbq_selected_{i}"])
                    self.assertIn(f"[?ROOT.NBVLive_{key}]", table[f"nbv_row_tooltip_{i}"])
                    for stem, mode in (("lines", "Live"), ("page", "Page"), ("stat", "Stat")):
                        self.assertEqual(table[f"nbl_{stem}_{i}"], f"[?ROOT.NBV{mode}_{key}]")
                    self.assertIn(f"nbv_snapshot_total_{i}|", table[f"nbl_previous_{i}"])
                    self.assertIn(f"nbv_snapshot_total_{i}|", table[f"nbv_row_value_{i}"])
                    self.assertIn(f"nbq_route_{i}", table)
        self.assertEqual(len(live.SNAPSHOT_UNITS), 8)
        for mode in ("Live", "Page", "Calc", "Stat"):
            self.assertEqual(live.view("custom_effect_1", mode), f"[?ROOT.NBV{mode}_custom_effect_1]")
        for key in ("", "invalid]name", "a.b", "x"*256):
            with self.assertRaises(ValueError):
                live.view(key)
        with self.assertRaises(ValueError):
            live.view("test", "Other")

    def test_probe_is_separate_and_does_not_reuse_prior_directories(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "run"
            player = Path(tmp) / "player"
            for key, content in self.files.items():
                f = player / key
                f.parent.mkdir(parents=True, exist_ok=True)
                f.write_bytes(content)
            marker = probe_live.prepare(root, player)
            script = (root / "fixture/events/staff.txt").read_text(encoding="utf8")
            self.assertEqual(script.count(marker), 1)
            self.assertEqual(script.count("NBL CHECK "), 528)
            self.assertEqual(script.count("NBL AFTER "), 528)
            self.assertIn("NBL LONG", script)
            self.assertIn("NBL EXTRA added", script)
            with self.assertRaises(FileExistsError):
                probe_live.prepare(root, player)
            with self.assertRaises(ValueError):
                probe_live.prepare(root / "bad", player, tag="bad tag")
            with self.assertRaises(ValueError):
                probe_live.prepare(player / "fixture", player)
            self.assertFalse((player / "fixture").exists())


class Release(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.result = json.loads((EV / f"live-{live.VERSION}.json").read_bytes())
        cls.zipfile = DIST / package.NAME

    def test_release_matches_code_and_recorded_installer(self):
        record = self.result["build"]
        self.assertEqual(sha256(self.zipfile.read_bytes()).hexdigest(), record["package_sha256"])
        with ZipFile(self.zipfile) as z:
            setup = z.read(package.SETUP)
            self.assertEqual(sha256(setup).hexdigest(), record["setup_sha256"])
            expected = package.player_files(setup)
            self.assertCountEqual(z.namelist(), expected.keys())
            self.assertEqual(z.testzip(), None)
            self.assertEqual(len(expected), 362)
            self.assertEqual([p for p in expected if p.endswith(".exe")], [package.SETUP])
            self.assertEqual(expected["mod/nbv-live.mod"].count(b'path="mod/nbv-live"'), 1)
            for name, data in expected.items():
                self.assertEqual(z.read(name), data, name)
            self.assertEqual(package.archive(expected), self.zipfile.read_bytes())

    def test_only_exact_build_and_component_supported(self):
        self.assertRaises(ValueError, image.derive, b"other game version", b"")
        self.assertRaises(ValueError, image.layout, b"unexpected")
        self.assertRaises(ValueError, package.archive, {"../test": b"bad"})
        record = self.result["build"]
        self.assertEqual((record["input_sha256"], record["output_sha256"], record["component_sha256"]),
                         (image.ORIGINAL, image.DERIVED, image.COMPONENT))
        self.assertEqual(len(self.result["installer"]["checks"]), 18)
        self.assertTrue(self.result["installer"]["restored_identical"])
        self.assertTrue(self.result["installer"]["temporary_directory_removed"])

    @unittest.skipUnless(os.name == "nt" and shutil.which("as.exe"), "Requires GNU as for Windows x64")
    def test_assembly_is_pinned_rx_and_has_unwind_records(self):
        component = image.assemble()
        self.assertEqual(sha256(component).hexdigest(), image.COMPONENT)
        blocks = dict(image.layout(component))
        name, size, start, span, raw, _, _, _, flags = struct.unpack("<8s8I", blocks[image.TABLE+240])
        self.assertEqual(name.rstrip(b"\0"), b".nbv")
        self.assertEqual((start, raw, flags), (image.START, image.END, 0x60000020))
        self.assertEqual(len(blocks[raw]), span)
        self.assertLessEqual(size, span)
        for i, (site, _) in enumerate(image.SITES):
            begin, end, info = struct.unpack("<III", blocks[image.PDATA+image.EXTENT+12*i])
            self.assertTrue(start <= begin < end < info < start+size)
            op, disp = struct.unpack("<Bi", blocks[site-0xC00])
            self.assertEqual((op, site+5+disp), (0xE8, begin))
        self.assertRaises(ValueError, image.layout, component[:-1] + bytes([component[-1] ^ 1]))

    def test_recorded_launch_order_and_evidence_hashes(self):
        normal = self.result["two_normal_starts"]
        self.assertEqual(normal["program"].lower(), image.DERIVED)
        self.assertEqual(normal["arguments"], [])
        self.assertEqual(normal["mods"], ["mod/nbv-live.mod"])
        first, second = normal["attempts"]
        self.assertNotEqual(first["pid"], second["pid"])
        self.assertTrue(first["start"] < first["end"] < second["start"] < second["end"])
        self.assertTrue(normal["restored"] and normal["daily_unchanged"])
        for run in (first, second):
            self.assertTrue(run["unchanged"] and run["profile_logs"] and run["stopped"])
            self.assertEqual(run["exit_code"], 0)
        self.assertEqual(len(self.result["screenshots_sha256"]), 4)
        for name, digest in self.result["screenshots_sha256"].items():
            self.assertEqual(sha256((EV / name).read_bytes()).hexdigest(), digest)
        env = self.result["environment"]
        self.assertEqual(env["daily_files_changed"], 0)
        self.assertEqual(env["daily_hashes"]["hoi4.exe"], image.ORIGINAL)
        self.assertEqual(env["duplicate_declared_ids"], 0)
        self.assertTrue(env["temporary_copy_cleanup"]["removed"])
        self.assertEqual(env["temporary_copy_cleanup"]["remaining_bytes"], 0)

    def test_real_game_coverage_and_cancellation(self):
        runs = self.result["debug_runs"]
        self.assertEqual({(r["country"], r["language"]) for r in runs},
                         {("GER", "simp_chinese"), ("ENG", "english")})
        for run in runs:
            data, sample = run["registry"], run["sample"]
            self.assertTrue(run["no_agency"] and run["stopped"] and run["launcher_restored"])
            self.assertEqual([data["categories"][str(i)] for i in range(1, 7)], COUNTS)
            for key in ("rows", "matched_signed_pairs", "viewed_unchanged", "restored", "natural_totals_checked"):
                self.assertEqual(data[key], 528)
            self.assertEqual(data["checked_totals_and_snapshots"], 1056)
            self.assertEqual(sample["before"], sample["removed"])
            self.assertEqual(sample["pair"], sample["repeat"])
            self.assertEqual(sample["four"], sample["unsettled"])
            self.assertEqual([len(sample[k]["lines"]) for k in ("pair", "four", "settled")], [2, 4, 4])
            for key in ("pair", "four", "settled"):
                amounts = [int(line.split(": ")[-1].strip("%")) for line in sample[key]["lines"]]
                self.assertEqual(Decimal(sample[key]["total"]), Decimal(sum(amounts)) / 100)
            self.assertEqual(run["custom_keys"], {"rate": "NBV-Extra: +0.001%", "flat": "NBV-Extra: -0.00017"})
            self.assertTrue(run["paging"]["short_after_long"])
            if run["country"] == "GER":
                self.assertEqual(data["natural_cancellations"]["civilian_intel_to_others"],
                                 ["有限出口: +10%", "法西斯主义: +15%", "梅福券: -25%"])

    def test_checks_reject_wrong_units_duplicate_and_stale_pages(self):
        self.assertEqual(as_value("\x11G+1%\x11!", "+=%2"), Decimal("0.01"))
        self.assertEqual(as_value("-0.01%", "-=%%2"), Decimal("-0.01"))
        self.assertEqual(as_value("+0.01", "+=2"), Decimal("0.01"))
        with self.assertRaises(ValueError):
            as_value("1%", "+=2")
        with self.assertRaises(ValueError):
            keyed([("3", "a"), ("3", "b")], ["3"], "sample")
        with self.assertRaises(ValueError):
            check_pages("NBL LONG <—> ENDLONG")


if __name__ == "__main__":
    unittest.main()
