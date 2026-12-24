"""Verify vanilla-slot routing and replay raw single-player probes without a game."""
import gzip
from hashlib import sha256
import json
import re
import unittest

import build_guide as mod
from check_tokens import validate
from light.build_light import archive
from probe_unknown import reader
from validate_mod import ScriptModel, one, parse_script


EV = mod.BASE/"evidence"


def evidence(name):
    return json.loads((EV/(name+".json")).read_bytes())


def sample(name):
    raw,errors = [gzip.decompress((EV/f"{name}.{kind}.gz").read_bytes()) for kind in ("game","error")]
    return raw, evidence(name)["marker"], "probe-"+name, errors.decode("utf-8-sig")


class GuideTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows,cls.files = mod.make_payload()
        cls.nav = mod.navigation(cls.rows)
        cls.text = {k:v.decode("utf-8-sig") for k,v in cls.files.items() if not k.endswith(".dds")}
        cls.scripts = {k:parse_script(v,k) for k,v in cls.text.items() if not k.endswith(".yml")}

    def test_package(self):
        data=archive(self.files)
        self.assertEqual(sha256(data).hexdigest(),evidence("t6")["payload"]["zip_sha256"])
        self.assertEqual(len(self.files),356)
        self.assertEqual(sum(map(len,self.files.values())),evidence("build-guide")["unpacked_bytes"])
        text="\n".join(self.text.values())
        self.assertEqual(text.count("ROOT.modifier@"),528)
        self.assertNotRegex(text,r"\b(?:has_idea|has_dynamic_modifier|force_update_dynamic_modifier|on_startup|meta_effect)\b|nb(?:z|u|r|band|t)_")
        self.assertFalse(any(p.startswith(("events/","common/ideas/","common/on_actions/",
                          "common/dynamic_modifiers/")) for p in self.files))
        token_file, = [p for p in self.files if p.startswith("common/synchronized_dynamic_tokens/")]
        self.assertEqual(self.text[token_file].splitlines(),sorted(row["key"] for row in self.rows))

    def test_fixed_overlay_coverage(self):
        gui=self.text[mod.GUI]
        template=self.text["interface/nbv.gui"]
        pins = re.findall(r"    (nbg_slot_\d+)_pin = \{\n(.*?)\n    \}",gui,re.S)
        self.assertEqual(len(pins),43)
        mapped=[]
        for name,body in pins:
            self.assertIn("dirty = nbv_view_revision",body)
            self.assertIn("has_country_flag = nbq_active",body)
            self.assertIn(f'window_name = "{name}"',body)
            self.assertNotIn("properties =",body)
            start=template.index(f'name = "{name}"')
            control=template[start:template.index("\n    }",start)]
            self.assertIn("alwaystransparent = yes",control)
            self.assertIn("clipping = no",control)
            for entry in re.findall(r"nbq_metric = (\d+)",body):
                metric=int(entry)
                mapped.append(metric)
                group,x,y=mod.placement(*self.nav[metric])
                self.assertIn(f"parent_window_name = {mod.HEADERS[group]}",body)
                self.assertIn(f"position = {{ x = {x} y = {y} }}",control)
        self.assertCountEqual(mapped,list(self.nav))
        self.assertEqual(mod.placement(*self.nav[210]),("army",150,93))
        self.assertEqual(mod.placement(*self.nav[408]),("navy",372,60))
        self.assertEqual(mod.placement(*self.nav[426]),("navy_corps",-85,-35))
        self.assertEqual(mod.placement(*self.nav[439]),("navy_corps",57,-35))
        self.assertEqual(mod.placement(*self.nav[480]),("air",224,93))
        self.assertEqual(mod.placement(*self.nav[249]),("special",84,66))

    def test_index_and_clicks(self):
        # ScriptModel has no else_if. Pick the first matching branch from the
        # real nbn_set_rows definition, leaving its body to the model.
        def dispatch(model):
            for branch in model.effects["nbn_set_rows"]:
                body=branch.value
                if branch.key=="else" or model.check(one(body,"limit").value):
                    model.execute([stmt for stmt in body if stmt.key!="limit"])
                    return
            self.fail("no layout")

        model=ScriptModel(self.scripts[mod.EFFECTS],self.scripts["common/scripted_triggers/nbv_triggers.txt"],
                          effect_hooks={"nbn_capture":lambda s:None,"nbn_set_rows":dispatch})
        gui=one(self.scripts[mod.GUI],"scripted_gui").value
        clicks=one(one(gui,"nbv_main").value,"effects").value
        model.run("nbv_open")
        model.execute(one(clicks,"nbg_index_button_click").value)
        self.assertEqual(len(model.arrays["nbn_rows"]),19)
        self.assertEqual(model.arrays["nbv_low_entries_cache"],[])
        pinned=[]
        for offset in model.arrays["nbn_rows"]:
            for i in (1,2,3):
                model.temp={"nbv_row_id":offset}
                model.execute(one(clicks,f"nbv_high_hitbox_{i}_click").value)
                if offset>=10000 or offset+i-2>=44:
                    self.assertNotIn("nbq_active",model.flags)
                    continue
                self.assertIn("nbq_active",model.flags)
                pinned.append(model.vars["nbq_metric"])
                model.run("nbq_return")
        self.assertCountEqual(pinned,list(self.nav))
        self.assertEqual(model.effect_calls.count("nbn_capture"),1)
        model.run("nbv_refresh")
        self.assertEqual(model.arrays["nbv_high_entries_cache"],pinned)
        model.run("nbv_select_page_2")
        self.assertEqual(model.vars["nbn_list"],0)
        self.assertNotEqual(model.arrays["nbv_high_entries_cache"],pinned)
        self.assertEqual(model.effect_calls.count("nbn_capture"),2)

    def test_bilingual_navy_correction(self):
        for lang in ("english","simp_chinese"):
            text=self.text[f"localisation/{lang}/nbv_totals_l_{lang}.yml"]
            for key in ("nbq_route","nbv_row_tooltip"):
                for i in (426,439):
                    line,=[s for s in text.splitlines() if s.startswith(f" {key}_{i}:0 ")]
                    self.assertIn("Shift+E",line)
                    self.assertNotIn("(P)",line)
                    self.assertNotIn("默认 P",line)

    def test_replay(self):
        for name in ("t1","t2","t3","t6"):
            report=validate(*sample(name))
            saved=evidence(name)
            self.assertEqual(report,{k:saved[k] for k in report})

    def test_wrong_samples(self):
        for name,old,new in (("t3",b"nbu_idea_1b4c35d0 1",b"nbu_idea_1b4c35d0 0"),
                             ("t6",b"NBT_PIN 210",b"NBT_PIN 211"),
                             ("t6",b"rows=19 sample=0.00000",b"rows=19 sample=0.15000")):
            data,*rest=sample(name)
            self.assertIn(old,data)
            with self.assertRaises(ValueError):
                validate(data.replace(old,new),*rest)
        for kind in ("idea","dyn"):
            self.assertNotRegex(reader(kind,"held"),r"token:|nbu_(?:idea|dyn)_")

    def test_native_evidence(self):
        widgets=evidence("widget_paths")
        actions=evidence("topbar_paths")
        objects=evidence("container_paths")
        for proof in (widgets,actions,objects):
            self.assertEqual(proof["executable_sha256"],evidence("workshop-compare")["installed"]["sha256"])
        self.assertEqual(actions["sites_total"],119)
        self.assertEqual(len(actions["bindings"]),4)
        self.assertEqual(widgets["fields"]["properties"],["x","y","frame","image"])
        self.assertEqual(widgets["button_callback"]["guard_literal"],"web_link")
        for route in ("new_entry","reuse_entry"):
            self.assertEqual(list(widgets["references"][route]["direct_callers"]),["0x17a38a0"])
        self.assertEqual([v["key"] for v in objects["serialization"]["dynamic_entry_fields"]],
                         ["modifier","state","tag","value","enabled","days"])
        self.assertEqual(len(objects["inventory"]["dynamic_data_count_pairs"]),2)


if __name__=="__main__":
    unittest.main()
