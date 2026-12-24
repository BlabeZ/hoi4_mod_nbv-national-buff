"""Isolated neutral controls for the native operation outlook. Never start an operation."""
import argparse
from hashlib import sha256
import json
import re

from build_science import MOD, OUTPUT
from probe import BASE, put
from probe_routes import ON, OFF, setup

CONTROLS = {
    "nbm_read": ("supply_consumption_factor", "political_power_factor"),
    "nbm_reverse": ("political_power_factor", "supply_consumption_factor"),
}


def operation(key, risk, outcome, *, locked=True, version=3):
    first = version == 1
    result = "custom_effect_tooltip = nbm_note" if version >= 4 else ""
    extra = ""
    if not first:
        body = " " if version == 2 else " ROOT = { custom_effect_tooltip = nbm_note } "
        extra = f" outcome_extra_execute = {{{body}}}\n"
    return f"""{key} = {{
 icon = GFX_operations_infiltrate_civilian_govt
 map_icon = GFX_operations_infiltrate_civilian_govt_map
 name = {key}
 desc = nbm_note
 priority = 1
 days = 30
 network_strength = {0 if version<3 or locked else -1}
 operatives = {1 if first else 0}
 allowed = {{ original_tag = GER }}
 visible = {{ FROM = {{ tag = FRA }} }}
 available = {{ always = {'no' if locked else 'yes'} }}
 requirements = {{ always = {'no' if first or locked else 'yes'} }}
 equipment = {{ }}
 risk_chance = 0.10
 outcome_extra_chance = 0.25
 risk_modifiers = {{ {risk} }}
 outcome_modifiers = {{ {outcome} }}
 outcome_execute = {{ {result}}}
{extra} outcome_potential = {{ }}
 phases = {{ infiltration_border = {{ base = 100 }} }}
 ai_will_do = {{ factor = 0 }}
}}
"""


def sample(stage):
    return f"""force_update_dynamic_modifier = yes
nbv_refresh = yes
log = "NBM_READ {stage} [?nbv_snapshot_total_210|5] [?modifier@supply_consumption_factor|5] [?nbv_snapshot_total_3|5] [?modifier@political_power_factor|5]"
"""


def build(name):
    if not re.fullmatch("probe-m[1-3]", name):
        raise ValueError("Use probe-m1 through probe-m3 for the historical outlook controls")
    m=setup(name,(OUTPUT/MOD).resolve())
    root=BASE/"runs"/name
    fix=root/"fixture"
    def replace(path,old,new,bom=False):
        text=(fix/path).read_text("utf-8-sig")
        assert text.count(old)==1
        put(fix/path,text.replace(old,new),bom)
    put(fix/"common/bop/nbr.txt","# unused\n")
    version=int(name.split("-m")[1])
    put(fix/"common/operations/nbm.txt", "".join(operation(k,*args,locked=k=="nbm_read",version=version)
                                                     for k,args in CONTROLS.items()))
    replace("common/ideas/nbr.txt","supply_consumption_factor = 0.17","supply_consumption_factor = 0.17 political_power_factor = 0.19")
    replace("common/dynamic_modifiers/nbr.txt","supply_consumption_factor = nbr_rate","supply_consumption_factor = nbr_rate\n political_power_factor = -0.07")
    put(fix/"common/ideas/nbm.txt","""ideas = { country = {
 nbm_zero = { picture = generic_army_support allowed = { always = yes }
 modifier = { supply_consumption_factor = -0.15 } }
} }
""")
    loc=fix/"localisation/simp_chinese/nbr_l_simp_chinese.yml"
    put(loc,loc.read_text("utf-8-sig")+""" nbm_zero:0 "抵消对照"
 nbm_read:0 "甲  补给和政治"
 nbm_reverse:0 "乙  政治和补给"
 nbm_note:0 "核对行动展望的来源提示。仅打开预览。"
""",True)
    if version>=3:
        put(fix/"interface/nbm_switch.gui","""guiTypes = {
 containerWindowType = {
  name = "nbm_switch" orientation = upper_right position = { x = -180 y = 170 }
  size = { width = 130 height = 36 }
  buttonType = { name = "nbm_clear" quadTextureSprite = "GFX_button_123x34" buttonText = "nbr_switch" buttonFont = "hoi_16mbs" }
 }
}
""")
        put(fix/"common/scripted_guis/nbm_switch.txt","""scripted_gui = {
 nbm_switch_gui = {
  window_name = "nbm_switch" context_type = player_context
  visible = { has_idea = nbr_visible }
  effects = { nbm_clear_click = { nbr_switch_effect = yes } }
 }
}
""")
    put(fix/"events/nbr.txt","""add_namespace = nbr
country_event = {
 id = nbr.1 hidden = yes is_triggered_only = yes
 immediate = {
 create_intelligence_agency = yes
"""+(" create_operative_leader = { bypass_recruitment = yes }\n" if version>=3 else "")+"""
 nbv_open = yes
"""+sample("base")+ON+sample("nonzero")+"add_ideas = nbm_zero\n"+sample("zero")+"""
 nbv_close = yes
"""+f' log = "{m["marker"]}"\n'+" }\n}\n")
    put(fix/"common/scripted_effects/nbr_control.txt","nbr_switch_effect = {\n"+OFF+
        "remove_ideas = nbm_zero\n"+sample("off")+"}\n")
    m.update(controls=CONTROLS,fixture={p.relative_to(fix).as_posix():sha256(p.read_bytes()).hexdigest()
                                       for p in sorted(fix.rglob("*")) if p.is_file()})
    put(root/"prepared.json",json.dumps(m,indent=2))
    return m


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("name")
    print(build(p.parse_args().name)["marker"])
