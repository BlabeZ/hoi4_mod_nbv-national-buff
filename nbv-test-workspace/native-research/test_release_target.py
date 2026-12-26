"""Negative controls for release inventory, real-host evidence and mod layers."""
from pathlib import Path
import json
import tempfile
import unittest
from unittest.mock import patch

import check_catalog as catalog
import check_metrics
import probe_current as probe
import release_target as target


class Target(unittest.TestCase):
    def setUp(self):
        self.names = {k: "Description " + k for k in target.APPIDS}
        self.active = (f"Version: Operation Postern v{target.VERSION}.{target.REVISION[:4]} (local)\n"
                       f"Active DLC Count: {len(self.names)}\n" +
                       "".join(f"Active DLC: {name}\n" for name in self.names.values()))

    def test_steam_failure_or_partial_results_are_not_accepted(self):
        self.assertEqual(len(target.APPIDS),44)
        self.assertNotIn("dlc004", target.APPIDS)
        self.assertEqual(target.APPIDS["dlc054"],4758610)
        ids = {k: True for k, app in target.APPIDS.items() if app}
        self.assertEqual(len(ids),44)
        target.check_installed(dict(build=target.BUILD, installed=ids))
        self.assertRaises(ValueError,target.check_installed,dict(build=target.BUILD+1,installed=ids))
        self.assertRaises(ValueError,target.check_installed,dict(build=target.BUILD,installed={}))
        for key in ids:
            with self.subTest(key=key),self.assertRaises(ValueError):
                target.check_installed(dict(build=target.BUILD,installed={**ids,key:False}))
        with tempfile.TemporaryDirectory() as tmp:
            dll=Path(tmp)/"steam_api64.dll"
            dll.write_bytes(b"not the target library")
            self.assertRaises(ValueError,target.steam_inventory,dll)

    def test_active_set_checks_names_repeated_logs_and_checksum(self):
        self.assertEqual(target.check_activation(self.names,self.active,""),44)
        for log in (self.active+self.active,self.active.replace("dlc003","dlc005"),
                    self.active.replace("Count: 44","Count: 45"),self.active.replace("0f3f","invalid"),
                    self.active.replace("Active DLC: Description dlc054\n","")):
            self.assertRaises(ValueError,target.check_activation,self.names,log,"")
        for msg in ("incorrect checksum for DLC","DLC validation failed","DLC ownership"):
            self.assertRaises(ValueError,target.check_activation,self.names,self.active,msg)

    def test_battleship_descriptor_does_not_replace_or_double_count_the_base_assets(self):
        legacy = {**self.names, "dlc004": target.BATTLESHIPS}
        extra = f"Active DLC: {target.BATTLESHIPS}\n"
        self.assertEqual(target.check_activation(legacy, self.active, ""), 44)
        self.assertEqual(target.check_activation(legacy, self.active.replace("Count: 44", "Count: 45")+extra, ""), 45)
        for key in target.APPIDS:
            replacement = self.active.replace(f"Active DLC: {self.names[key]}\n", extra)
            self.assertRaises(ValueError, target.check_activation, legacy, replacement, "")
        self.assertRaises(ValueError, target.check_activation, legacy, self.active, "incorrect checksum for DLC")
        self.assertRaises(ValueError, target.check_activation, legacy,
                          self.active.replace("Count: 44", "Count: 46")+extra*2, "")

    @staticmethod
    def make_battleships(game):
        for name in target.battleship_files():
            file = game / name
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_bytes(b"sample")
        return target.battleship_digest(game)

    def test_disappearing_directory_does_not_change_baseline(self):
        with tempfile.TemporaryDirectory() as tmp:
            game=Path(tmp)
            self.assertEqual(len(set(target.battleship_files())), 76)
            fake = self.make_battleships(game)
            self.enterContext(patch.object(target, "BATTLESHIPS_DIGEST", fake))
            for key in target.INTEGRATED:
                base=game/"integrated_dlc"/key
                base.mkdir(parents=True)
                (base/"sample").write_bytes(b"test")
            for key,app in target.APPIDS.items():
                base=game/"dlc"/key
                base.mkdir(parents=True)
                (base/"example").write_bytes(b"test")
                label=f'steam_id = "{app}"'
                (base/f"{key}.dlc").write_text(
                    f'name = "Description {key}"\n{label}\npath = "dlc/{key}"\n',encoding="utf-8")
            self.assertEqual(target.inventory(game),self.names)
            legacy = game/"dlc/dlc004"
            legacy.mkdir()
            (legacy/"dlc004.dlc").write_text(f'name = "{target.BATTLESHIPS}"\npdx_id = "hoi4_0001"\n'
                                            'path = "dlc/dlc004"\n', encoding="utf-8")
            (legacy/"example").write_bytes(b"test")
            self.assertEqual(target.inventory(game), {**self.names, "dlc004": target.BATTLESHIPS})
            file = game / next(target.battleship_files())
            file.write_bytes(b"changed")
            self.assertRaisesRegex(ValueError, "battleship assets", target.inventory, game)
            file.unlink()
            self.assertRaisesRegex(ValueError, "Missing base game content", target.inventory, game)
            file.write_bytes(b"sample")
            (base/"example").unlink()
            self.assertRaises(ValueError,target.inventory,game)
            (base/f"{key}.dlc").unlink()
            self.assertRaises(ValueError,target.inventory,game)

    def test_scope_filters_and_categories(self):
        data = catalog.definitions("""
          eco_GDP = { category = country value_type = percentage }
          ignore = { category = state }
          air_army = { category = country }
          Army_duty = { category = naval category = country }
          daily_aircraft_gain = { category = all }
          tax = { category = politics }
          repairs = { category = government_in_exile }
        ""","memory")
        self.assertEqual([x.group for x in data],[2,0,1,4,5,1,1])
        for bad in ("bad@key = { }","bad = { category = unknown }","a = { value_type = raw }"):
            with self.assertRaises(ValueError):
                list(catalog.definitions(bad,"invalid"))

    def test_effective_load_order(self):
        with tempfile.TemporaryDirectory() as tmp:
            game=Path(tmp)/"game"
            mod=Path(tmp)/"mod"
            for root,name in ((game,"base"),(mod,"extra")):
                folder=root/catalog.DEFINITIONS
                folder.mkdir(parents=True)
                (folder/(name+".txt")).write_text(name+" = { category = country }",encoding="utf-8")
            desc=mod/"descriptor.mod"
            text='name="Test"\nsupported_version="1.20.*"\n'
            desc.write_text(text,encoding="utf-8")
            self.assertEqual(set(catalog.profile(game,mod)[2]),{"base","extra"})
            desc.write_text(text+'replace_path="common/modifier_definitions"\n',encoding="utf-8")
            self.assertEqual(set(catalog.profile(game,mod)[2]),{"extra"})
            desc.write_text(text.replace("1.20.*","other"),encoding="utf-8")
            self.assertRaises(ValueError,catalog.profile,game,mod)

    def test_missing_data_is_flagged_and_unrelated_text_is_ignored(self):
        docs = ('## fixed\n\n##  <span id="_acceptance"></span><Ideology>_acceptance\n'
                '* **Modified types**: test, sample\n')
        rows = [{"key": "fixed"}, {"key": "test_acceptance"}]
        index = check_metrics.index(docs, rows)
        self.assertEqual(index["test_acceptance"], ("Ideology", "test"))
        self.assertRaises(ValueError, check_metrics.index, docs, [{"key":"missing"}])
        with tempfile.TemporaryDirectory() as tmp:
            game = Path(tmp)
            root = game / "common/ideologies"
            root.mkdir(parents=True)
            (root / "a.txt").write_text("ideologies = { test = { } }", encoding="utf8")
            self.assertEqual(check_metrics.inspect(game, None, [], index, {})["review"], {})
            mod = game / "92"
            review = check_metrics.inspect(game, mod, ["common/ideologies"], index, {})["review"]
            self.assertEqual(review, {"Ideology": ["test_acceptance"]})
            lang = mod / "localisation/english"
            lang.mkdir(parents=True)
            (lang / "demo_l_english.yml").write_text(
                'l_english:\n #a:0 "Ignore"\n a:0 "One"\n a: "Two"\n unrelated:0 "b"\n', encoding="utf-8-sig")
            entries = list(catalog.definitions("a = { } b = { }", "memory"))
            self.assertEqual(catalog.translations(mod,"english",entries),
                             dict(workshop=92, matches=1, repeated=1, fallback=0, unresolved=["b"]))
            entries.extend(catalog.definitions("weather_magic_daily_gain = { }", "memory"))
            self.assertEqual(catalog.translations(mod, "english", entries),
                             dict(workshop=92, matches=1, repeated=1, fallback=1, unresolved=["b"]))
            (lang / "new_l_english.yml").write_text(
                'l_english:\n weather_magic_daily_gain:0 "Existing label"\n', encoding="utf-8-sig")
            self.assertEqual(catalog.translations(mod, "english", entries),
                             dict(workshop=92, matches=2, repeated=1, fallback=0, unresolved=["b"]))


class CatalogueEvidence(unittest.TestCase):
    def test_unfiltered_inventory_rejects_gaps_duplicates_and_unresolved_names(self):
        sample = [f"test_x{i:02}" for i in range(probe.COUNT)] + ["test_rate", "test_flat"]
        rows = [(f"m{i}", f"Name {i}") for i in range(probe.BASE_ROWS)]
        rows.extend((s, s) for s in sample)
        total = (len(rows) + 9) // 10
        lines = []
        for p in range(total + 2):
            lines.append(f"NBX LIST {p} {p % total + 1} / {total} ENDLIST")
            for s in range(10):
                i = p % total * 10 + s
                key, label = rows[i] if i < len(rows) else ("", "")
                lines.append(f"NBX ITEM {p} {s} <{key}> <{label}> ENDITEM")
        log = "\n".join(lines)
        self.assertEqual(probe.check_inventory(log, "test")["rows"], 597)
        for before, after in [("ITEM 0 1", "ITEM 0 2"), ("<m47>", "<m48>"),
                              ("<Name 39>", "<m39>"), ("<Name 39>", "<>"),
                              ("<Name 39>", "<\x11eTitle\x11!>"), ("<Name 39>", "<£GFX_DoctorsStrike_intern >"),
                              ("<Name 39>", "<[?slot.GetTokenLocalizedKey]>"), ("<Name 39>", "<nbf_test>"),
                              ("<Name 39>", "<$missing$>"), ("<test_flat>", "<flat>"),
                              ("<> <>", "<> <stale>"), ("<Name 1>", "<changed>"),
                              ("LIST 1 2", "LIST 1 1")]:
            with self.subTest(after=after):
                self.assertRaises(ValueError, probe.check_inventory, log.replace(before, after, 1), "test")

    def test_real_reviews_require_the_same_preflight(self):
        names = {k: "Entry " + k for k in target.APPIDS}
        steam = dict(build=target.BUILD, installed={k: True for k, v in target.APPIDS.items() if v})
        data = dict(steam=steam, game_program=probe.build_current.PROGRAM, names=names,
                    marker="one_run", language="english", tag="ENG")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "marker.txt").write_text("one_run", encoding="utf8")
            def check():
                (root/"preflight.json").write_text(json.dumps(data), encoding="utf8")
                return probe.require_preflight(root, names, "english")
            self.assertEqual(check(), "ENG")
            for field in ("marker", "language", "game_program", "names"):
                before = data[field]
                data[field] = "different"
                self.assertRaises(ValueError, check)
                data[field] = before
            steam["installed"]["dlc054"] = False
            self.assertRaises(ValueError, check)

    def test_complete_unique_localized_balanced_rows(self):
        lines=[]
        for p in range(probe.PAGES):
            lines.append(f"NBX BOOK {p} {p%2+1} / 2 ENDBOOK")
            for s in range(10):
                i=(p%2)*10+s
                name = f"test_x{i:02}"
                pair=f"NBXPlus: +{i+1}%\nNBXMinus: -{i+1}%"
                fields=f"<{name}> <NBX-{i:02}> <{name}> <0%> <1 / 1> <{pair}>" if i<probe.COUNT else "<> <> <> <> <> <>"
                lines.append(f"NBX ROW {p} {s} {fields} ENDNBX")
        log="\n".join(lines)
        self.assertEqual(probe.check_catalogue(log,"test")["paired"],13)
        for pair in [("NBX-05","Missing"),("NBXMinus: -7%","NBXMinus: -6%"),("0%>","1%>"),
                     ("NBX ROW 1 3","NBX ROW 1 2"),("1 / 2 ENDBOOK","1 / 1 ENDBOOK"),
                     ("test_x02","test_x03"), ("<> <> <> <> <> <>", "<> <stale> <> <> <> <>")]:
            self.assertRaises(ValueError,probe.check_catalogue,log.replace(*pair,1),"test")
