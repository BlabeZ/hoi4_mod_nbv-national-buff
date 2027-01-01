"""Test the generated panel and native classification without running HOI4."""
from contextlib import contextmanager
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest

import build_topbar
import check_catalog
import extra_fixture
import seven_panel as panel
import seven_runtime as runtime
from validate_mod import parse_script


@contextmanager
def classifier():
    with tempfile.TemporaryDirectory(prefix="nbv-tab-test-") as tmp:
        root = Path(tmp)
        (root/"tables.s").write_text(""".intel_syntax noprefix
.text
.global nbx_base_keys,nbx_words
nbx_base_keys: lea rax,[rip+.Lkeys]
ret
nbx_words: lea rax,[rip+.Ltags]
ret
""" + runtime.tables(), "ascii")
        exe = root/"classifier.exe"
        subprocess.run(["gcc.exe", "-std=c11", "-m64", "-Wall", "-Wextra", "-Werror", "-O2",
                        str(runtime.HERE/"seven_fixture.c"), "tables.s", "-o", str(exe)],
                       cwd=root, check=True)

        def classify(entries):
            raw = "".join(f"{mask} {key}\n" for key, mask in entries)
            output = subprocess.run([str(exe)], cwd=root, input=raw, text=True,
                                    capture_output=True, check=True, timeout=20).stdout
            return [(key, int(group)) for group, key in (s.split() for s in output.splitlines())]
        yield classify


class SevenPanel(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows, files = build_topbar.core()
        cls.before = files[panel.EFFECTS].decode("utf-8-sig")
        panel.apply(files, "")
        cls.text = {k: v.decode("utf-8-sig") for k,v in files.items()
                    if k.endswith((".gui", ".txt", ".yml", ".gfx"))}

    def test_seven_tabs_and_only_original_controls(self):
        for path in (panel.UI, panel.GUI, panel.EFFECTS, panel.TRIGGERS, panel.SLOC, "interface/nbv.gfx"):
            self.assertTrue(parse_script(self.text[path], path))
        ui = self.text[panel.UI]
        buttons = ui[ui.index('name="nbv_tab_1"'):ui.index('name="nbv_scroll_area"')]
        self.assertEqual(re.findall(r'name="(\w+)"', buttons),
                         [f"nbv_tab_{i}" for i in range(1,8)]+["nbv_filter_button","nbv_refresh_button"])
        for i in range(1,8):
            self.assertIn(f"nbv_tab_{i}_click={{nbv_select_page_{i}=yes}}", self.text[panel.GUI])
            self.assertIn(f"name=nbv_tab_{i}_sprite", self.text[panel.SLOC])
        for name in ("nbn_advisors", "nbn_techs", "nbc_project", "nbp_preview", "nbg_index", "nbx_table"):
            self.assertFalse(any(name in s for s in self.text.values()), name)

    def test_keep_fixed_rows_and_only_append_visible_entries(self):
        effects = self.text[panel.EFFECTS]
        for start, stop in (("nbv_capture_totals={","nbv_rebuild_view={"),
                            ("nbv_rebuild_cached_lists={","nbn_capture={")):
            self.assertIn(self.before[self.before.index(start):self.before.index(stop)], effects)
        self.assertEqual(len(self.rows),528)
        self.assertIn("nbn_totals_layout=yes\nnbx_append=yes",effects)
        self.assertEqual(effects.count("[?ROOT.NBVXNextX]"), 1)
        self.assertEqual(effects.count("nbx_capture=yes"),1)
        self.assertIn("limit={check_variable={nbx_visible^num > 0}}\n if={limit={check_variable={nbv_page < 7}}",effects)
        self.assertIn("nbx_more_back_click={nbx_return=yes}",self.text[panel.GUI])
        for lang in ("simp_chinese", "english"):
            loc = self.text[f"localisation/{lang}/nbv_totals_l_{lang}.yml"]
            keys = re.findall(r"^ (\w+):0 ",loc,re.M)
            self.assertEqual(len(set(keys)),len(keys))
            self.assertEqual(sum(bool(re.fullmatch(r"nbvn\d+",k)) for k in keys),528)
            self.assertFalse(set(re.findall(r"\$(nb\w+)\$", loc))-set(keys))
            for name in ("nbv_page_7", "nbx_title", "nbx_no_other", "nbx_filtered",
                         "nbx_item_name", "nbx_item_value", "nbx_item_tooltip"):
                self.assertIn(name, keys)

    @unittest.skipUnless(shutil.which("gcc.exe"), "Windows development compiler")
    def test_native_scan_and_row_queries(self):
        with classifier() as classify:
            self.assertEqual(classify([(key,8) for key in runtime.excluded()]), [])
            examples = extra_fixture.payload()["common/modifier_definitions/nbtest_extra.txt"]
            defs = list(check_catalog.definitions(examples,"fixture"))
            expected = [("nbtest_"+s.key,int(s.key[0])) for s in extra_fixture.SAMPLES if s.key[0] != "8"]
            self.assertEqual(classify([(d.key,d.flags) for d in defs]), expected)
            self.assertEqual(classify([("chair_factory",0),("repair",8),("army_air",8),
                                       ("m_politics",0xffffff),("S_foo",0x8080),("m_spy",0x20),
                                       ("state_factory",16),("general",8),("intel2",8)]),
                             [("chair_factory",2),("repair",7),("army_air",7),("m_politics",1),
                              ("S_foo",1),("m_spy",3),("general",7),("intel2",7)])
            self.assertEqual(classify([(f"m_{i}_navy",8) for i in range(2000)]),
                             [(f"m_{i}_navy",4) for i in range(2000)])
