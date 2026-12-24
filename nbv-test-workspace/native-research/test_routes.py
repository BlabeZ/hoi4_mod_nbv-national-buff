"""Offline coverage of the selected vanilla slots, two real sessions and UI transitions."""
import gzip
import json
import re
import unittest

import build_routes as mod
from check_routes import replay
from validate_mod import ScriptModel, one, parse_script


class RouteTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows, cls.files = mod.make_payload()
        cls.nav = mod.navigation(cls.rows)
        cls.ev = mod.BASE/"evidence"
        cls.text = {k:v.decode("utf-8-sig") for k,v in cls.files.items() if not k.endswith(".dds")}
        cls.scripts = {k:parse_script(v,k) for k,v in cls.text.items() if not k.endswith(".yml")}

    def test_inventory(self):
        trace = json.loads((self.ev/"routes.json").read_bytes())
        self.assertEqual(trace["by_target"], {"0x5a2180":295,"0x5a2e60":27,"0x5a2f90":3})
        self.assertEqual(len(trace["callers"]),120)
        self.assertEqual(len({s["pc"] for r in trace["callers"] for s in r["calls"]}),325)
        self.assertEqual(len(trace["formatters"]),9)
        self.assertEqual(trace["upstream"]["formatter_callback_count"],27)
        self.assertIn("0x57b090",trace["formatters"]["tech_effect"]["callbacks"])
        self.assertEqual(trace["skipped_branches"]["tech_effect"]["skipped_cost_call"],"0xf5d442")
        slots=json.loads((self.ev/"grid_keys.json").read_bytes())
        self.assertEqual(len({s["key"] for s in slots}),49)
        self.assertEqual(len({(s["group"],s["index"]) for s in slots}),47)
        self.assertEqual(len(self.nav),44)
        self.assertEqual(self.nav[210],("army",2,3))
        self.assertEqual(self.nav[240],self.nav[241])

    def test_labels_and_separation(self):
        text="\n".join(self.text.values())
        self.assertEqual(text.count("ROOT.modifier@"),528)
        self.assertNotRegex(text,r"nbr_|has_idea\b|has_dynamic_modifier|force_update_dynamic_modifier|on_startup|meta_effect|replace_path|remote_file_id")
        for lang in ("simp_chinese","english"):
            loc=self.text[f"localisation/{lang}/nbv_totals_l_{lang}.yml"]
            for prefix in ("nbq_route","nbq_selected"):
                self.assertEqual({int(i) for i in re.findall(rf"^ {prefix}_(\d+):0 ",loc,re.M)},set(self.nav))
            self.assertEqual({int(i) for i in re.findall(r'^ nbv_row_name_(\d+):0 "§Y\*§!',loc,re.M)},set(self.nav))
            for i in self.nav:
                line,=[s for s in loc.splitlines() if s.startswith(f" nbq_selected_{i}:0 ")]
                self.assertIn(f"[?nbv_snapshot_total_{i}|",line)

    def test_each_hitbox_pins_only_mapped_slots(self):
        gui=one(self.scripts[mod.GUI],"scripted_gui").value
        clicks=one(one(gui,"nbv_main").value,"effects").value
        model=ScriptModel(self.scripts[mod.EFFECTS],self.scripts["common/scripted_triggers/nbv_triggers.txt"],
                          effect_hooks={"nbn_capture":lambda s:None,"nbn_set_rows":lambda s:s.run("nbn_totals_layout")})
        model.run("nbv_open")
        model.run("nbv_toggle_zero_filter")
        pinned=[]
        for page in range(1,7):
            model.run("nbv_select_page_"+str(page))
            for rid in model.arrays["nbn_rows"]:
                if rid in (10000,20000):
                    continue
                band,n=("high",3) if rid>0 else ("low",4)
                cache=model.arrays["nbv_"+band+"_entries_cache"]
                for column in range(1,n+1):
                    index=abs(rid)+column-2
                    metric=cache[index] if index<len(cache) else None
                    model.temp={"nbv_row_id":rid}
                    model.execute(one(clicks,f"nbv_{band}_hitbox_{column}_click").value)
                    self.assertEqual("nbq_active" in model.flags,metric in self.nav,(metric,rid,column))
                    if metric in self.nav:
                        pinned.append(metric)
                        self.assertEqual(model.vars["nbq_metric"],metric)
                        self.assertNotIn("nbv_window_open",model.flags)
                        model.run("nbq_return")
                        self.assertIn("nbv_window_open",model.flags)
                        self.assertEqual(model.vars["nbv_page"],page)
        self.assertCountEqual(pinned,self.nav.keys())
        self.assertEqual(model.effect_calls.count("nbn_capture"),1)

    def test_real_session_logs(self):
        for case in ("r1","r2"):
            data=gzip.decompress((self.ev/(case+".log.gz")).read_bytes())
            check=json.loads((self.ev/(case+".json")).read_bytes())
            report=replay(data,check["marker"])
            self.assertEqual(report,{k:check[k] for k in report})
            with self.assertRaises(ValueError):
                replay(data.replace(b"ready nbr_off yes",b"ready nbr_off no"),check["marker"])


if __name__=="__main__":
    unittest.main()
