"""Independent player payload and throwaway controlled comparisons, no game launch."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re

from build_science import OUTPUT, MOD
from probe import BASE, prepare, put
from probe_scopes import fixture

CASES = {
    "local": (None, "GER", ("supply_consumption_factor",)),
    "eaw": ("1826643372", "YAK", ("supply_consumption_factor","attrition","supply_node_range",
                                   "supply_combat_penalties_on_core_factor")),
    "kr": ("1521695605", "GER", ("supply_consumption_factor","crypto_strength")),
    "tno": ("2438003901", "GER", ("supply_consumption_factor",)),
}
METRIC = {"supply_consumption_factor":210, "attrition":225, "supply_node_range":355, "crypto_strength":524,
          "supply_combat_penalties_on_core_factor":354}


def operation(key):
    if key.startswith("sp:"):
        return f"complete_special_project = {key}\n"
    return f"set_technology = {{ {key} = 1 popup = no }}\n"


def sample(label, fields):
    out = ["[?nbn_techs^num|0]","[?researched_techs^num|0]","[?nbc_projects^num|0]","[?nbc_records^num|0]"]
    for field in fields:
        out.extend([f"[?nbv_snapshot_total_{METRIC[field]}|5]", f"[?modifier@{field}|5]"])
    return f'log = "NBS_STATE {label} {" ".join(out)}"\n'


def projects():
    return """nbc_list = yes
for_each_loop = {
 array = nbn_rows index = nbs_i value = nbs_item
 log = "NBS_PROJECT [?nbs_i|0] [?nbs_item|5] [?nbs_item.GetName] [?nbs_item.Owner.GetTag]"
}
"""


def build(name, case, workshop, diagnostic=False):
    wid,tag,fields=CASES[case]
    if wid and not (workshop/wid/"descriptor.mod").is_file():
        raise FileNotFoundError("Workshop content unavailable")
    payload = (OUTPUT/MOD).resolve()
    m=prepare(name, folder=payload, review=True)
    run=BASE/"runs"/name
    fix=run/"fixture"
    prof=run/"profile"
    langs="simp_chinese"
    if wid:
        mod=workshop/wid
        body=(mod/"descriptor.mod").read_text("utf-8-sig")
        # Some Workshop descriptors retain the author's local development path.
        body=re.sub(r'(?m)^[ \t]*path[ \t]*=[ \t]*"[^"\n]*"[ \t]*$',"",body)
        modname=re.search(r'(?m)^\s*name\s*=\s*"([^"]+)"',body)[1]
        if not (mod/"common/technologies").is_dir() or re.search(r'(?m)^\s*(?:path|archive)\s*=',body):
            raise ValueError("unexpected local Workshop descriptor")
        put(prof/"mod/00_content.mod",body+f'\npath="{mod.as_posix()}"\n')
        put(prof/"dlc_load.json",json.dumps({"enabled_mods":["mod/00_content.mod","mod/light.mod","mod/fixture.mod"],"disabled_dlcs":[]}))
        langs="english"
        put(prof/"settings.txt",(prof/"settings.txt").read_text().replace("l_simp_chinese","l_english"))
        m.update(content=modname,content_sha256=sha256((mod/"descriptor.mod").read_bytes()).hexdigest())
        # Avoid relying on any vanilla token that the overhaul might have removed.
        put(fix/"common/synchronized_dynamic_tokens/nbr.txt","# no test tokens\n")
        ops={
            "eaw":["tech_yak_logistics_of_legend","sp:sp_magical_supply_organisation"],
            "kr":["tech_improved_logistics","tech_improved_encryption"],
            "tno":["military_infrastructure4"],
        }[case]
    else:
        tech,refs=fixture(fix,sha256(name.encode()).hexdigest()[:7])
        ops=["sp:"+refs[0],"sp:"+refs[1],"sp:sp_air_radar","basic_machine_tools"]
        m.update(tech=tech,refs=refs)
    for extra in ("common/ideas/nbr.txt","common/bop/nbr.txt","common/dynamic_modifiers/nbr.txt","common/scripted_localisation/nbr.txt"):
        put(fix/extra,"# intentionally empty\n")
    body = 'log = "NBS_START [ROOT.GetTag]"\nforce_update_dynamic_modifier = yes\nnbv_open = yes\n'
    body+=sample("base",fields)
    if diagnostic and case=="local":
        for key in refs+["sp_air_radar"]:
            body+=f'set_temp_variable = {{ nbs_ref = sp:{key} }}\nlog = "NBS_REF {key} [?nbs_ref|5] [?nbs_ref.GetName] [?nbs_ref.Owner.GetTag]"\n'
        body+='FRA = { complete_special_project = sp:sp_air_radar }\n'
    for i,key in enumerate(ops):
        body+=operation(key)+"force_update_dynamic_modifier = yes\n"
        body+=sample(f"lag{i}",fields)+"nbv_refresh = yes\n"+sample(f"fresh{i}",fields)
    if case=="tno":
        extra='[?modifier@military_expenditures_factor|5] [?modifier@barracks_coverage_modifier|5]'
        body=body.replace(operation(ops[0]),f'log = "NBS_EXTRA before {extra}"\n'+operation(ops[0]))
        body+=f'log = "NBS_EXTRA after {extra}"\n'
    if case=="local":
        # Deliberate duplicate plus a foreign record to test defensive filtering.
        body+=f"""FRA = {{
 set_temp_variable = {{ nbs_other = sp:sp_air_radar }}
 if = {{ limit = {{ NOT = {{ is_special_project_completed = sp:sp_air_radar }} }}
  complete_special_project = sp:sp_air_radar
 }}
 add_to_array = {{ ROOT.nbc_records = nbs_other }}
}}
add_to_array = {{ nbc_records = sp:{refs[1]} }}
add_to_array = {{ nbc_records = sp:{refs[2]} }}
nbv_refresh = yes
log = "NBS_DIRTY [?nbc_records^num|0] [?nbc_projects^num|0]"
"""
    if diagnostic and case=="local":
        body+=f"""set_temp_variable = {{ nbs_x = sp:{refs[0]} }}
for_loop_effect = {{
 start = 0 end = 100 value = nbs_id
 if = {{ limit = {{ is_special_project_completed = var:nbs_x }}
  log = "NBS_HIT [?nbs_id|0] [?nbs_x|5] [?nbs_x.GetName] [?nbs_x.Owner.GetTag]"
  if = {{ limit = {{ var:nbs_x = {{ owner = {{ tag = ROOT }} }} }} log = "NBS_HOME [?nbs_id|0]" }}
 }}
 add_to_temp_variable = {{ nbs_x = 0.00001 }}
}}
"""
    body+=projects()
    body+='''nbn_show_techs = yes
for_each_loop = {
 array = nbn_rows index = nbs_i value = nbs_item
 log = "NBS_TECH [?nbs_i|0] [?nbs_item.GetTokenKey] [?nbs_item.GetTokenLocalizedKey]"
}
'''
    body+=f'log = "{m["marker"]}"\n'
    put(fix/"events/nbr.txt","add_namespace = nbr\ncountry_event = { id = nbr.1 hidden = yes is_triggered_only = yes immediate = {\n"+body+"} }\n")
    put(fix/"common/on_actions/nbr.txt","on_actions = { on_startup = { effect = { "+tag+" = { country_event = { id = nbr.1 } } } } }\n")
    m.update(case=case,actions=ops,tag=tag,fields=fields,workshop_id=wid,lang=langs,diagnostic=diagnostic)
    put(run/"prepared.json",json.dumps(m,indent=2))
    return m


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("name")
    p.add_argument("case",choices=CASES)
    p.add_argument("--workshop",type=Path,default=Path("E:/Steam/steamapps/workshop/content/394360"))
    p.add_argument("--diagnostic",action="store_true")
    m=build(**vars(p.parse_args()))
    print({k:m[k] for k in ["case","tag","actions","marker"]})
