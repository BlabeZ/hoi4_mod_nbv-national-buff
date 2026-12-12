"""Isolated experiment: native ledger binding versus Scripted GUI copies."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import uuid

BASE = Path(__file__).resolve().parent
GAME = Path("E:/Steam/steamapps/common/Hearts of Iron IV")
KR = Path("E:/Steam/steamapps/workshop/content/394360/1521695605")


def write(path, text, bom=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8-sig" if bom else "utf-8")


def descriptor(root):
    text = (root / "descriptor.mod").read_text(encoding="utf-8-sig")
    text = re.sub(r'(?m)^\s*(?:path|archive|remote_file_id)\s*=.*\n?', "", text)
    return text + '\npath="' + root.as_posix() + '"\n'


def prepare(dataset):
    profile, addon = BASE / ("profile-" + dataset), BASE / "addon"
    run_id = uuid.uuid4().hex
    source = GAME / "interface/countryarmyview.gui"
    if dataset == "kr" and (KR / "interface/countryarmyview.gui").exists():
        source = KR / "interface/countryarmyview.gui"
    gui = source.read_text(encoding="utf-8-sig")
    # Keep native controller names; change only layout for the control group.
    gui = gui.replace('max_slots_horizontal = 7', 'max_slots_horizontal = 4')
    gui = gui.replace('max_slots_vertical = 2', 'max_slots_vertical = 4')
    gui = gui.replace('x = 16 y = 122', 'x = 16 y = 218')
    gui = gui.replace('x = 2 y = 60', 'x = 2 y = 72')
    gui = gui.replace('width = 500 height = 35', 'width = 500 height = 132')
    gui = gui.replace('y = 185', 'y = 280')
    gui = gui.replace('x = 0 y = 257', 'x = 0 y = 352')
    write(addon / "interface/countryarmyview.gui", gui)
    write(addon / "interface/nbv_native_probe.gui", '''guiTypes = {
 containerWindowType = {
  name = "nbv_native_probe_window"
  position = { x = 570 y = 200 }
  size = { width = 660 height = 400 }
  moveable = yes
  background = { name = "bg" quadTextureSprite = "GFX_tiled_window2_1b_border" }
  instantTextboxType = { name = "title" position = { x = 15 y = 12 } font = "hoi_18mbs" text = "Native binding probe" maxWidth = 620 maxHeight = 24 }
  instantTextboxType = { name = "label1" position = { x = 15 y = 42 } font = "hoi_16mbs" text = "Copied native grid below (no scripted list):" maxWidth = 620 maxHeight = 24 }
  containerWindowType = {
   name = "army_header" position = { x = 15 y = 70 } size = { width = 610 height = 75 }
   gridBoxType = { name = "modifiers_grid" position = { x = 0 y = 0 } size = { width = 500 height = 65 } slotsize = { width = 74 height = 33 } max_slots_horizontal = 7 max_slots_vertical = 2 format = "UPPER_LEFT" }
  }
  containerWindowType = {
   name = "modifier_entry" position = { x = 15 y = 150 } size = { width = 83 height = 40 }
   iconType = { name = "modifier_icon" position = { x = 5 y = 5 } spriteType = "GFX_army_experience" }
   instantTextboxType = { name = "modifier_value" position = { x = 30 y = 9 } font = "hoi_16mbs" text = "COPY" maxWidth = 60 maxHeight = 23 }
  }
  instantTextboxType = { name = "pol_power" position = { x = 140 y = 160 } font = "hoi_16mbs" text = "COPY_PP" maxWidth = 120 maxHeight = 24 }
  instantTextboxType = { name = "stability" position = { x = 280 y = 160 } font = "hoi_16mbs" text = "COPY_ST" maxWidth = 120 maxHeight = 24 }
  instantTextboxType = { name = "war_support" position = { x = 420 y = 160 } font = "hoi_16mbs" text = "COPY_WS" maxWidth = 120 maxHeight = 24 }
  instantTextboxType = { name = "readout" position = { x = 15 y = 200 } font = "hoi_16mbs" text = "nbv_native_probe_readout" maxWidth = 625 maxHeight = 60 }
  buttonType = { name = "phase2" position = { x = 15 y = 275 } size = { x = 185 y = 40 } quadTextureSprite = "GFX_tiled_window_small_selectable" font = "hoi_16mbs" buttonText = "nbv_probe_button2" }
  buttonType = { name = "phase3" position = { x = 215 y = 275 } size = { x = 185 y = 40 } quadTextureSprite = "GFX_tiled_window_small_selectable" font = "hoi_16mbs" buttonText = "nbv_probe_button3" }
  buttonType = { name = "phase1" position = { x = 415 y = 275 } size = { x = 185 y = 40 } quadTextureSprite = "GFX_tiled_window_small_selectable" font = "hoi_16mbs" buttonText = "nbv_probe_button1" }
  buttonType = { name = "phase4" position = { x = 15 y = 325 } size = { x = 280 y = 40 } quadTextureSprite = "GFX_tiled_window_small_selectable" font = "hoi_16mbs" buttonText = "nbv_probe_button4" }
  buttonType = { name = "switch_country" position = { x = 315 y = 325 } size = { x = 285 y = 40 } quadTextureSprite = "GFX_tiled_window_small_selectable" font = "hoi_16mbs" buttonText = "nbv_probe_switch" }
 }
}''')
    write(addon / "common/scripted_guis/nbv_native_probe.txt", '''scripted_gui = {
 nbv_native_probe = {
  context_type = player_context
  window_name = "nbv_native_probe_window"
  visible = { always = yes }
  effects = {
   phase1_click = { nbv_native_phase1 = yes }
   phase2_click = { nbv_native_phase2 = yes }
   phase3_click = { nbv_native_phase3 = yes }
   phase4_click = { set_variable = { nbv_native_phase = 4 } set_variable = { nbv_native_input = 0.31 } nbv_native_log = yes }
   switch_country_click = {
    if = { limit = { tag = GER } ENG = { change_tag_from = ROOT nbv_native_log = yes } }
    else = { GER = { change_tag_from = ROOT nbv_native_log = yes } }
   }
  }
 }
}''')
    write(addon / "common/modifier_definitions/nbv_native_probe.txt", '''nbv_probe_army_modifier = { color_type = good value_type = percentage precision = 1 category = army category = country }
nbv_probe_all_modifier = { color_type = good value_type = percentage precision = 1 category = all }
''')
    write(addon / "common/synchronized_dynamic_tokens/nbv_native_probe.txt",
          "nbv_probe_army_modifier\nnbv_probe_all_modifier\n")
    write(addon / "common/ideas/nbv_native_probe.txt", '''ideas = { country = {
 nbv_native_probe_idea = {
  picture = generic_army_support
  allowed = { always = yes }
  modifier = { army_org_factor = 0.17 supply_consumption_factor = 0.17 political_power_factor = 0.11 nbv_probe_army_modifier = 0.123 nbv_probe_all_modifier = 0.234 }
 }
} }''')
    write(addon / "common/dynamic_modifiers/nbv_native_probe.txt", '''nbv_native_probe_dynamic = {
 enable = { always = yes }
 army_org_factor = nbv_native_input
 supply_consumption_factor = nbv_native_input
 nbv_probe_army_modifier = nbv_native_input
}''')
    effects = '''nbv_native_log = {
 log = "NATIVE_PROBE phase=[?nbv_native_phase|0] country=[ROOT.GetTag] org=[?modifier@army_org_factor|%3] supply=[?modifier@supply_consumption_factor|%3] custom_army=[?modifier@nbv_probe_army_modifier|%3] custom_all=[?modifier@nbv_probe_all_modifier|%3]"
}
nbv_native_phase1 = {
 set_variable = { nbv_native_phase = 1 }
 set_variable = { nbv_native_input = 0.07 }
 add_ideas = nbv_native_probe_idea
 if = { limit = { NOT = { has_dynamic_modifier = nbv_native_probe_dynamic } } add_dynamic_modifier = { modifier = nbv_native_probe_dynamic } }
 force_update_dynamic_modifier = yes
 nbv_native_log = yes
}
nbv_native_phase2 = {
 set_variable = { nbv_native_phase = 2 }
 set_variable = { nbv_native_input = 0.19 }
 force_update_dynamic_modifier = yes
 nbv_native_log = yes
}
nbv_native_phase3 = {
 set_variable = { nbv_native_phase = 3 }
 remove_ideas = nbv_native_probe_idea
 remove_dynamic_modifier = { modifier = nbv_native_probe_dynamic }
 force_update_dynamic_modifier = yes
 nbv_native_log = yes
}
'''
    write(addon / "common/scripted_effects/nbv_native_probe.txt", effects)
    write(addon / "common/on_actions/zzz_nbv_native_probe.txt", 'on_actions = { on_startup = { effect = { GER = { country_event = { id = nbv_native_probe.1 } } } } }\n')
    write(addon / "events/nbv_native_probe.txt", f'''add_namespace = nbv_native_probe
country_event = {{ id = nbv_native_probe.1 hidden = yes is_triggered_only = yes immediate = {{ nbv_native_phase1 = yes log = "NATIVE_PROBE_READY run={run_id}" }} }}
''')
    readout = ('TAG [ROOT.GetTag] | PHASE [?ROOT.nbv_native_phase|0] | ORG [?ROOT.modifier@army_org_factor|%1] | '
               'SUPPLY delta [?ROOT.modifier@supply_consumption_factor|%1]\\n'
               'NEW army [?ROOT.modifier@nbv_probe_army_modifier|%1] | NEW all [?ROOT.modifier@nbv_probe_all_modifier|%1] | INPUT [?ROOT.nbv_native_input|%1]')
    for language in ("english", "simp_chinese"):
        write(addon / f"localisation/{language}/nbv_native_probe_l_{language}.yml", f'''l_{language}:
 nbv_native_probe_idea:0 "PROBE static source"
 nbv_native_probe_dynamic:0 "PROBE dynamic source"
 nbv_probe_army_modifier:0 "PROBE new army modifier"
 nbv_probe_all_modifier:0 "PROBE new all modifier"
 nbv_probe_button1:0 "Restore sources"
 nbv_probe_button2:0 "Dynamic = 19%"
 nbv_probe_button3:0 "Remove sources"
 nbv_probe_button4:0 "Input = 31% (no force refresh)"
 nbv_probe_switch:0 "Switch GER / ENG"
 nbv_native_probe_readout:0 "{readout}"
''', True)
    addon_desc = 'name="NBV native UI binding experiment"\nsupported_version="1.19.*"\n'
    if dataset == "kr":
        addon_desc += 'dependencies={ "Kaiserreich" }\n'
    write(addon / "descriptor.mod", addon_desc)
    enabled = []
    if dataset == "kr":
        write(profile / "mod/kr.mod", descriptor(KR))
        enabled.append("mod/kr.mod")
    write(profile / "mod/probe.mod", addon_desc + f'path="{addon.as_posix()}"\n')
    enabled.append("mod/probe.mod")
    write(profile / "dlc_load.json", json.dumps(dict(disabled_dlcs=[], enabled_mods=enabled)))
    write(profile / "settings.txt", '''language="l_english"
graphics={ size={ x=1366 y=768 } min_gui={ x=1280 y=720 } gui_scale=1.000000 fullScreen=no borderless=no shadows=no multi_sampling=0 maxanisotropy=4 gamma=50.000000 vsync=yes }
master_volume=0.000000
autosave="NEVER"
autosave_tocloud=no
save_career_to_cloud=no
save_as_binary=no
hints=no
''')
    manifest = dict(run_id=run_id, dataset=dataset, profile=str(profile), addon=str(addon),
                    source_gui=str(source), source_gui_sha256=hashlib.sha256(source.read_bytes()).hexdigest(),
                    stop_file=str(BASE / (run_id + ".stop")))
    write(BASE / "prepared.json", json.dumps(manifest, indent=2))
    return manifest


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", choices=("vanilla", "kr"), default="vanilla")
    args = parser.parse_args()
    print(json.dumps(prepare(args.dataset), indent=2))
