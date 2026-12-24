"""Deliberately mixed, isolated single-player negative tests. Not part of the mod."""
import argparse
import json
from probe_discovery import BASE, setup, RANGE, SURVEY, put, sample, idea


def test_query():
    return """for_each_loop = {
 array = nbd_known value = nbd_key
 set_temp_variable = { nbd_tech = 0 }
 if = { limit = { is_in_array = { array = global.technology value = nbd_key } }
  set_temp_variable = { nbd_tech = 1 }
 }
 set_temp_variable = { nbd_result = 0 }
 if = { limit = {
  meta_trigger = {
   text = { has_idea = [ITEM] }
   ITEM = "[?nbd_key.GetTokenKey]"
  }
 } set_temp_variable = { nbd_result = 1 } }
 log = "NBD_FILTER [?nbd_key.GetTokenKey] tech=[?nbd_tech|0] meta=[?nbd_result|0]"
}
"""


def checked_dynamic(phase):
    return f"""for_each_loop = {{
 array = nbd_check value = nbd_test
 set_temp_variable = {{ nbd_state = 0 }}
 if = {{ limit = {{
  meta_trigger = {{
   text = {{ has_dynamic_modifier = {{ modifier = [NAME] }} }}
   NAME = "[?nbd_test.GetTokenKey]"
  }}
 }} set_temp_variable = {{ nbd_state = 1 }} }}
 log = "NBD_DYN {phase} [?nbd_test.GetTokenKey] [?nbd_state|0]"
}}
"""


def ui(fix):
    controls = [("valid","普通精神","nbd_valid"),("hidden","隐藏精神","nbd_hidden"),
                ("foreign","科技对照","nbd_tech_key"),("flag","标志对照","nbd_flag")]
    gui = """guiTypes = { containerWindowType = {
 name = "nbd_ui" position = { x = 300 y = 240 } size = { width = 610 height = 150 }
 background = { name = "bg" quadTextureSprite = "GFX_tiled_window" }
 instantTextboxType = { name = "total" position = { x = 24 y = 18 } font = "hoi_18mbs"
  text = "nbd_status" maxWidth = 555 maxHeight = 45 alwaystransparent = yes }
"""
    script = """scripted_gui = { nbd_ui = { context_type = player_context window_name = "nbd_ui"
 visible = { always = yes }
 effects = {
"""
    loc='l_simp_chinese:\n nbd_status:0 "只读说明    补给消耗 [?modifier@supply_consumption_factor|%1]"\n'
    for i,(name,caption,var) in enumerate(controls):
        gui+=f""" buttonType = {{ name = "nbd_{name}_btn" position = {{ x = {24+140*i} y = 72 }}
 quadTextureSprite = "GFX_button_123x34" buttonText = "nbd_{name}_title" buttonFont = "hoi_16mbs" }}
"""
        script+=f""" nbd_{name}_btn_click = {{
  effect_tooltip = {{ add_ideas = var:{var} }}
  log = "NBD_CLICK {name} [?modifier@supply_consumption_factor|5]"
 }}
"""
        loc+=f' nbd_{name}_title:0 "{caption}"\n'
    put(fix/"interface/nbd.gui",gui+"} }\n")
    put(fix/"common/scripted_guis/nbd.txt",script+"} } }\n")
    put(fix/"localisation/simp_chinese/nbd_l_simp_chinese.yml",loc,True)


def mixed(name, order, salt, buttons):
    m=setup(name,order,salt)
    root=BASE/"runs"/name
    fix=root/"fixture"
    k=m["keys"]["a"]
    extra = sample("non_idea",salt)
    # No state mutation here. Both unfamiliar flag names and the dynamic key
    # are encountered only while parsing a never-owned spirit's trigger.
    marker = idea("nbd_with_flag","0.01").replace("always = yes",
        f"has_country_flag = {extra} has_country_flag = {k['dyn']} has_country_flag = {k['off']}")
    put(root/"a/common/ideas/nbd_more.txt",marker)
    put(fix/"common/synchronized_dynamic_tokens/nbd_controls.txt","basic_machine_tools\n")
    put(fix/"common/scripted_localisation/nbd.txt","# No formatter trials in this test\n")
    event=fix/"events/nbr.txt"
    lines=event.read_text(encoding="utf-8").splitlines(True)
    header="".join(lines[:2])
    script="".join(lines[8:])
    assert script.startswith('log = "NBD_PHASE base')
    candidates={"valid":k["normal"],"hidden":k["hidden"],"tech_key":"basic_machine_tools",
                "flag":extra,"dynamic":k["dyn"],"off":k["off"],"synced":k["synced"]}
    for var,val in candidates.items():
        header+=f"set_variable = {{ nbd_{var} = token:{val} }}\n"
    for var in ("valid","hidden","synced","tech_key","flag","dynamic"):
        header+=f"add_to_array = {{ nbd_known = nbd_{var} }}\n"
    for var in ("dynamic","off"):
        header+=f"add_to_array = {{ nbd_check = nbd_{var} }}\n"
    for stage in ("base","owned","partial","clear"):
        line, = [s for s in script.splitlines(True) if s.startswith(f'log = "NBD_PHASE {stage} ')]
        script=script.replace(line,line+checked_dynamic(stage)+(test_query() if stage=="owned" else ""))
    if buttons:
        ui(fix)
    put(event,header+script)
    m["control_flag"]=extra
    put(root/"prepared.json",json.dumps(m,indent=2))
    return m


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("name")
    p.add_argument("--order",choices=("ab","ba"),default="ba")
    p.add_argument("--salt",default="one")
    p.add_argument("--buttons",action="store_true")
    m=mixed(**vars(p.parse_args()))
    print(json.dumps({k:m[k] for k in ("marker","profile","order")}))
