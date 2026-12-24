"""Type-pure, five-key bands, isolated single player only. Reader never names interior definitions."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
from probe_tokens import prepare, BASE, put


def reader(kind, phase):
    query = """if = { limit = { has_idea = var:nbu_idx } set_temp_variable = { nbu_has = 1 } }"""
    if kind == "dyn":
        query = """meta_effect = {
   text = { if = { limit = { has_dynamic_modifier = { modifier = [LOOKUP] } }
    set_temp_variable = { nbu_has = 1 }
   } }
   LOOKUP = "[?nbu_idx.GetTokenKey]"
  }"""
    return f"""log = "NBU {kind} {phase} span [?nbu_span|0] live [?modifier@supply_consumption_factor|5]"
if = {{
 limit = {{ check_variable = {{ nbu_span = 4 }} }}
 for_loop_effect = {{
  start = nbu_begin end = nbu_end value = nbu_idx
  set_temp_variable = {{ nbu_has = 0 }}
  {query}
  log = "NBU {kind} {phase} [?nbu_idx|0] [?nbu_idx.GetTokenKey] [?nbu_has|0]"
 }}
}}
"""


def install(root, tag):
    script = ""
    for kind, folder in (("idea","ideas"),("dyn","dynamic_modifiers")):
        first, last = f"nbu_{kind}_start", f"nbu_{kind}_end"
        a,b,c = [f"nbu_{kind}_{sha256(f'{tag}:{kind}:{i}'.encode()).hexdigest()[:8]}" for i in range(3)]
        if kind == "idea":
            def entry(key, rate, cat="country"):
                return (f"ideas = {{ {cat} = {{ {key} = {{ picture = generic_army_support allowed = {{ always = yes }} "
                        f"modifier = {{ supply_consumption_factor = {rate} }} }} }} }}\n")
            body = entry(a,"0.12")+entry(b,"-0.12","hidden_ideas")+entry(c,"0.36")
            add = f"add_ideas = {a}\nadd_ideas = {b}\n"
            change = f"remove_ideas = {b}\n"
            remove = f"remove_ideas = {a}\n"
        else:
            def entry(key, rate, enabled="yes"):
                return f"{key} = {{ enable = {{ always = {enabled} }} supply_consumption_factor = {rate} }}\n"
            body = entry(a,"0.12")+entry(b,"-0.12")+entry(c,"0.36","no")
            def action(cmd, names):
                return "".join(f"{cmd}_dynamic_modifier = {{ modifier = {k} }}\n" for k in names)+"force_update_dynamic_modifier = yes\n"
            add,change,remove = action("add",[a,b,c]), action("remove",[b]), action("remove",[a,c])
        for suffix, data in (("0",entry(first,"0.01")),("1",body),("2",entry(last,"0.01"))):
            put(root/"common"/folder/f"nbu_{suffix}.txt",data)
        script += f"""set_variable = {{ nbu_begin = token:{first} }}
set_variable = {{ nbu_end = token:{last} }}
set_variable = {{ nbu_span = nbu_end }}
subtract_from_variable = {{ nbu_span = nbu_begin }}
"""
        for phase, action_text in (("empty",""),("held",add),("partial",change),("removed",remove)):
            script += action_text+reader(kind, phase)
    return script


if __name__ == "__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("name")
    p.add_argument("--folder",type=Path,default=BASE/"runs/routes-mod/nbv-routes")
    args=p.parse_args()
    m=prepare(args.name,args.folder)
    root=BASE/"runs"/args.name/"fixture"
    path=root/"events/nbr.txt"
    needle=f'log = "{m["marker"]}"'
    put(path,path.read_text(encoding="utf-8-sig").replace(needle,install(root,args.name)+needle))
    print(json.dumps({k:m[k] for k in ("profile","marker")}))
