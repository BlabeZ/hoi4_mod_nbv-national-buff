"""Top-bar regression fixture for an isolated vanilla profile. No agency or operations run."""
import argparse
from hashlib import sha256
import json
import re

from build_bar import BASE, OUTPUT, MOD
from probe import put
from probe_mirror import CONTROLS, operation
from probe_routes import ON, OFF, setup

METRICS = {
    3: "political_power_factor", 4: "political_power_gain", 5: "stability_factor",
    6: "war_support_factor", 229: "command_power_gain", 230: "command_power_gain_mult",
}


def sample(stage):
    return "".join(f'log = "NBB_VALUE {stage} {metric} [?nbv_snapshot_total_{metric}|5] [?modifier@{key}|5]"\n'
                   for metric, key in METRICS.items())


def build(name):
    if not re.fullmatch("probe-m([4-9]|[1-9][0-9]+)", name):
        raise ValueError("Use a fresh probe-m4 or later profile")
    meta = setup(name, (OUTPUT / MOD).resolve())
    root = BASE / "runs" / name
    fix = root / "fixture"
    put(fix / "common/bop/nbr.txt", "# unused\n")
    # M4 retests the parser diagnostic. M5 and later omit operation definitions.
    if name == "probe-m4":
        put(fix / "common/operations/nbm.txt", "".join(
            operation(k, *args, locked=k == "nbm_read", version=4) for k, args in CONTROLS.items()))
    loc = fix / "localisation/simp_chinese/nbr_l_simp_chinese.yml"
    put(loc, loc.read_text("utf-8-sig") + """ nbm_read:0 "甲  补给和政治"
 nbm_reverse:0 "乙  政治和补给"
 nbm_note:0 "仅检查定义加载"
""", True)
    put(fix / "common/ideas/nbr.txt", """ideas = {
 country = {
  nbr_visible = { picture = generic_army_support allowed = { always = yes }
   modifier = { political_power_factor = 0.19 stability_factor = 0.04 command_power_gain_mult = 0.13 } }
 }
 hidden_ideas = {
  nbr_hidden = { allowed = { always = yes }
   modifier = { political_power_gain = 0.32 war_support_factor = 0.08 command_power_gain = 0.09 } }
 }
}
""")
    put(fix / "common/dynamic_modifiers/nbr.txt", """nbr_icon = {
 icon = GFX_idea_unknown
 enable = { always = yes }
 political_power_factor = -0.07
 command_power_gain = -0.03
 war_support_factor = -0.02
}
nbr_noicon = {
 enable = { always = yes }
 political_power_gain = -0.12
 stability_factor = -0.01
 command_power_gain_mult = -0.06
}
nbr_off = {
 enable = { always = no }
 command_power_gain_mult = 0.41
 political_power_factor = 0.41
}
""")
    put(fix / "common/scripted_effects/nbr_control.txt",
        "nbr_switch_effect = {\n" + OFF + sample("stale") + "}\n")
    control = """guiTypes = {
 containerWindowType = {
  name = "nbb_control" orientation = upper_right position = { x = -185 y = 280 }
  size = { width = 130 height = 36 }
  buttonType = { name = "nbb_clear" quadTextureSprite = "GFX_button_123x34" buttonText = "nbr_switch" buttonFont = "hoi_16mbs" }
 }
}
"""
    put(fix / "interface/nbb_control.gui",
        control.replace("y = 280", "y = 451") if name == "probe-m4" else control)
    put(fix / "common/scripted_guis/nbb_control.txt", """scripted_gui = {
 nbb_control_gui = {
  window_name = "nbb_control" context_type = player_context
  visible = { has_idea = nbr_visible has_country_flag = nbq_active }
  effects = { nbb_clear_click = { nbr_switch_effect = yes } }
 }
}
""")
    script = """add_namespace = nbr
country_event = {
 id = nbr.1 hidden = yes is_triggered_only = yes
 immediate = {
 nbv_open = yes
""" + sample("base") + ON + """nbg_index = yes
nbv_refresh = yes
""" + sample("active") + """log = "NBB_INDEX [?nbv_high_entries_cache^num] [?nbn_rows^num]"
for_each_loop = { array = nbn_rows value = nbv_row_id
"""
    for i in (1, 2, 3):
        script += f""" if = {{
  limit = {{ nbv_resolve_high_{i} = yes nbq_mapped = yes }}
  nbq_pin = yes
  log = "NBB_PIN [?nbq_metric]"
  nbq_return = yes
 }}
"""
    script += '}\nlog = "' + meta["marker"] + '"\n }\n}\n'
    put(fix / "events/nbr.txt", script)
    meta["fixture"] = {p.relative_to(fix).as_posix(): sha256(p.read_bytes()).hexdigest()
                       for p in sorted(fix.rglob("*")) if p.is_file()}
    put(root / "prepared.json", json.dumps(meta, indent=2))
    return meta


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("name")
    print(build(parser.parse_args().name)["marker"])
