"""Controlled source experiment in a new isolated profile. Not included in the mod."""
import argparse
import json
from pathlib import Path
from probe import BASE, put, prepare, TOTALS

ON = """add_ideas = nbr_visible
add_ideas = nbr_hidden
set_variable = { nbr_rate = -0.17 }
add_dynamic_modifier = { modifier = nbr_icon }
add_dynamic_modifier = { modifier = nbr_noicon }
add_dynamic_modifier = { modifier = nbr_off }
force_update_dynamic_modifier = yes
"""
OFF = """remove_ideas = nbr_visible
remove_ideas = nbr_hidden
remove_dynamic_modifier = { modifier = nbr_icon }
remove_dynamic_modifier = { modifier = nbr_noicon }
remove_dynamic_modifier = { modifier = nbr_off }
force_update_dynamic_modifier = yes
"""


def measure(phase):
    body = f'log = "NBR2_START {phase} [?modifier@supply_consumption_factor|5] sample=[?nbv_snapshot_total_210|5]"\n'
    for kind, trigger in (("stat", "has_idea = [NAME]"), ("dyn", "has_dynamic_modifier = { modifier = [NAME] }")):
        body += f"""for_each_loop = {{
 array = nbr_{kind}
 value = nbr_key
 meta_effect = {{
  text = {{
   if = {{ limit = {{ {trigger} }} log = "NBR2_MEMBER {phase} [NAME] yes" }}
   else = {{ log = "NBR2_MEMBER {phase} [NAME] no" }}
  }}
  NAME = "[?nbr_key.GetTokenKey]"
 }}
}}
"""
    return body+f"""for_each_loop = {{
 array = nbr_stat
 value = nbr_test
 if = {{ limit = {{ has_idea = var:nbr_test }} log = "NBR2_VAR {phase} [?nbr_test.GetTokenKey] yes" }}
 else = {{ log = "NBR2_VAR {phase} [?nbr_test.GetTokenKey] no" }}
}}
"""


def controls(root):
    hosts = (("politics", "parent_window_token = politics_tab", "政治"),
             ("army", "parent_window_name = countryarmyview", "陆军"),
             ("officer", "parent_window_name = countryofficercorpview", "军官团"))
    gui, scripts, loc = "", "", ""
    for key, host, label in hosts:
        gui += f"""containerWindowType = {{
 name = "nbr_{key}_test"
 position = {{ x = 126 y = 1 }}
 size = {{ width = 324 height = 52 }}
 background = {{ name = "bg" quadTextureSprite = "GFX_tiled_window" }}
 instantTextboxType = {{ name = "nbr_{key}_title" position = {{ x = 10 y = 15 }} font = "hoi_16mbs" text = "nbr_{key}_info" maxWidth = 174 maxHeight = 24 }}
 buttonType = {{ name = "nbr_clear" position = {{ x = 185 y = 9 }} quadTextureSprite = "GFX_button_123x34" buttonText = "nbr_switch" buttonFont = "hoi_16mbs" }}
}}
"""
        scripts += f"""nbr_{key}_test = {{
 context_type = player_context
 {host}
 window_name = "nbr_{key}_test"
 visible = {{ always = yes }}
 effects = {{ nbr_clear_click = {{ log = "NBR2_HOST {key}" nbr_switch_effect = yes }} }}
}}
"""
        loc += f' nbr_{key}_info:0 "{label}    补给消耗  [?nbv_snapshot_total_210|%1]"\n'
    put(root/"interface/nbr_hosts.gui", "guiTypes = {\n"+gui+"}\n")
    put(root/"common/scripted_guis/nbr_hosts.txt", "scripted_gui = {\n"+scripts+"}\n")
    return loc


def setup(name, folder=TOTALS, hosts=False, prefix=False):
    meta = prepare(name,folder=folder,review=True)
    root = BASE/"runs"/name/"fixture"
    put(root/"common/ideas/nbr.txt", """ideas = {
 country = {
  nbr_visible = { picture = generic_army_support allowed = { always = yes }
   modifier = { supply_consumption_factor = 0.17 } }
 }
 hidden_ideas = {
  nbr_hidden = { allowed = { always = yes } modifier = { supply_consumption_factor = 0.05 } }
 }
}
""")
    put(root/"common/dynamic_modifiers/nbr.txt", """nbr_icon = {
 icon = GFX_idea_unknown
 enable = { always = yes }
 supply_consumption_factor = nbr_rate
}
nbr_noicon = {
 enable = { always = yes }
 supply_consumption_factor = -0.05
}
nbr_off = {
 icon = GFX_idea_unknown
 enable = { always = no }
 supply_consumption_factor = 0.41
}
""")
    put(root/"common/synchronized_dynamic_tokens/nbr.txt",
        "nbr_visible\nnbr_hidden\nnbr_icon\nnbr_noicon\nnbr_off\nbasic_machine_tools\nidea_desc\ntech_effect\n")
    loc = """l_simp_chinese:
 nbr_visible:0 "可见精神"
 nbr_hidden:0 "隐藏精神"
 nbr_icon:0 "带图标动态"
 nbr_noicon:0 "无图标动态"
 nbr_off:0 "已停用动态"
 nbr_switch:0 "切换对照"
"""
    if hosts:
        loc+=controls(root)
    put(root/"localisation/simp_chinese/nbr_l_simp_chinese.yml",loc,True)
    put(root/"common/scripted_effects/nbr_control.txt","nbr_switch_effect = {\n"
        "if = { limit = { has_idea = nbr_visible }\n"+OFF+measure("clear")+
        "}\nelse = {\n"+ON+measure("restore")+"}\n}\n")
    labels = "defined_text = { name = NbrFixed text = { localization_key = idea_desc|nbr_visible } }\n"
    script = """add_namespace = nbr
country_event = { id = nbr.1 hidden = yes is_triggered_only = yes immediate = {
add_to_array = { nbr_stat = token:nbr_visible }
add_to_array = { nbr_stat = token:nbr_hidden }
add_to_array = { nbr_dyn = token:nbr_icon }
add_to_array = { nbr_dyn = token:nbr_noicon }
add_to_array = { nbr_dyn = token:nbr_off }
nbv_open = yes
nbv_select_page_3 = yes
nbv_close = yes
"""
    if prefix:
        labels += 'defined_text = { name = NbrFmt text = { localization_key = "[?nbr_fmt.GetTokenKey]|[?nbr_arg.GetTokenKey]" } }'+"\n"
        script += """set_variable = { nbr_fmt = token:idea_desc }
set_variable = { nbr_arg = token:nbr_visible }
log = "NBR2_FIXED [NbrFixed] END_FIXED"
log = "NBR2_FMT [NbrFmt] END_FMT"
set_variable = { nbr_fmt = token:tech_effect }
set_variable = { nbr_arg = token:basic_machine_tools }
log = "NBR2_TECH [NbrFmt] END_TECH"
"""
    put(root/"common/scripted_localisation/nbr.txt",labels)
    script+=measure("base")+ON+measure("both")+"set_variable = { nbr_rate = -0.07 }\n"
    script+=measure("lag")+"force_update_dynamic_modifier = yes\n"+measure("changed")
    script+=OFF+measure("removed")+ON+"nbv_refresh = yes\n"+measure("ready")
    if b"nbq_pin = {" in (folder/"common/scripted_effects/nbv_effects.txt").read_bytes():
        # Row values are starting offsets (1,4,7...), not ordinal row numbers.
        script += "nbv_open = yes\nfor_each_loop = { array = nbn_rows value = nbv_row_id\n"
        for i in (1,2,3):
            script += f"""if = {{
 limit = {{ nbv_resolve_high_{i} = yes check_variable = {{ nbv_entry_id = 210 }} nbq_mapped = yes }}
 nbq_pin = yes
 log = "NBR2_PIN [?nbq_metric] [NbqMetric] [NbqLocation] END_PIN"
 nbq_return = yes
}}
"""
        script += "}\n"
    script+=f'log = "{meta["marker"]}"\n}} }}\n'
    put(root/"events/nbr.txt",script)
    return meta


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("name")
    parser.add_argument("--hosts",action="store_true")
    parser.add_argument("--prefix",action="store_true")
    parser.add_argument("--folder",type=Path,default=TOTALS)
    args = parser.parse_args()
    meta = setup(args.name,args.folder.resolve(),args.hosts,args.prefix)
    print(json.dumps({k:meta[k] for k in ("profile","marker")}))
