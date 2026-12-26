"""Generate a disposable, controlled modding experiment. Never launch or edit a live profile."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import uuid

BASE = Path(__file__).resolve().parent
TOTALS = BASE / "runs/native/nbv-native"
EFFECTS = "common/scripted_effects/nbv_effects.txt"


def put(path, data, bom=False):
    path.parent.mkdir(exist_ok=True, parents=True)
    path.write_text(data, encoding="utf-8-sig" if bom else "utf-8")


def metrics(folder):
    return re.findall(r"set_variable\s*=\s*\{\s*nbv_snapshot_total_(\d+)\s*=\s*ROOT\.modifier@(\w+)\s*\}",
                      (folder / EFFECTS).read_text(encoding="utf-8-sig"))


def sample(step, guesses):
    lines = [
        f'log = "NBR_SAMPLE {step} live=[?ROOT.modifier@political_power_factor|5] saved=[?nbv_snapshot_total_3|5] stability=[?ROOT.modifier@stability_factor|5] advisors=[?political_advisor^num] techs=[?researched_techs^num]"',
        f'log = "NBR_DESC {step} [NbrIdea] END_DESC"',
        f'log = "NBR_BOP {step} [ROOT.GetActiveRangeName] [ROOT.GetActiveRangeModDesc] END_RANGE [ROOT.GetPowerBalanceModDesc] END_BOP"',
        f'if = {{ limit = {{ has_idea = nbr_static }} log = "NBR_IDEA {step}" }}',
        f'if = {{ limit = {{ has_dynamic_modifier = {{ modifier = nbr_dynamic }} }} log = "NBR_DYNAMIC {step}" }}',
    ]
    if guesses:
        # Undefined names can silently behave like empty user arrays. Never ship these.
        names = ["ideas", "country_ideas", "national_spirits", "dynamic_modifiers", "active_modifiers",
                 "country_modifiers", "modifiers", "modifier_sources", "active_ideas", "national_spirit",
                 "dynamic_modifier", "idea", "modifiers@political_power_factor", "modifier_sources@political_power_factor",
                 "modifier@political_power_factor"]
        for k in names:
            lines.append(f'log = "NBR_ARRAY {step} {k}=[?{k}^num|5]"')
        lines.append(f'log = "NBR_INDEX {step} zero=[?modifier@political_power_factor^0|5] one=[?modifier@political_power_factor^1|5]"')
    return lines


def event(folder, marker, guesses):
    steps = ['set_power_balance = { id = nbr_balance set_value = 0 }', 'nbv_open = yes']
    steps += sample("empty", guesses)
    steps += ['add_ideas = nbr_static', 'nbv_select_page_2 = yes', 'nbv_toggle_zero_filter = yes']
    steps += sample("stale", guesses)
    steps += ['nbv_refresh = yes'] + sample("static", guesses)
    steps += ['remove_ideas = nbr_static', 'set_variable = { nbr_input = 0.17 }',
              'add_dynamic_modifier = { modifier = nbr_dynamic }', 'force_update_dynamic_modifier = yes',
              'nbv_refresh = yes'] + sample("dynamic", guesses)
    steps += ['add_ideas = nbr_static', 'set_variable = { nbr_input = 0.07 }',
              'force_update_dynamic_modifier = yes', 'nbv_close = yes', 'nbv_open = yes']
    steps += sample("both", guesses)
    steps += ['set_variable = { nbr_input = 0.31 }', 'nbv_refresh = yes'] + sample("lag", guesses)
    steps += ['force_update_dynamic_modifier = yes', 'nbv_refresh = yes'] + sample("settled", guesses)
    steps += ['remove_dynamic_modifier = { modifier = nbr_dynamic }', 'remove_ideas = nbr_static',
              'force_update_dynamic_modifier = yes', 'nbv_refresh = yes'] + sample("removed", guesses)
    steps += ['set_power_balance = { id = nbr_balance set_value = 0.5 }',
              'nbv_refresh = yes'] + sample("range", guesses)
    steps += ['activate_advisor = hjalmar_schacht', 'set_technology = { basic_machine_tools = 1 popup = no }',
              'nbn_show_advisors = yes', 'nbn_show_techs = yes',
              'log = "NBR_CACHE before advisors=[?nbn_advisors^num] techs=[?nbn_techs^num]"', 'nbv_refresh = yes']
    steps += sample("hired", guesses)
    steps += [
        'for_each_loop = { array = political_advisor value = nbr_a log = "NBR_ADVISOR [?nbr_a.GetName]" }',
        'every_character = { limit = { is_hired_as_advisor = yes } log = "NBR_CHARACTER [This.GetName]" }',
        'log = "NBR_HEAD [?ROOT.country_leader.GetName]"',
        'for_each_loop = { array = researched_techs value = nbr_t index = nbr_i log = "NBR_TECH [?nbr_i] [?nbr_t.GetTokenKey] | [?nbr_t.GetTokenLocalizedKey]" }',
        'log = "NBR_FORMAT fixed [NbrTech] END_FORMAT"',
        'log = "NBR_CACHE hired advisors=[?nbn_advisors^num] techs=[?nbn_techs^num]"',
        'nbn_show_advisors = yes',
        'for_each_loop = { array = nbn_rows value = nbv_row_id log = "NBR_CACHE advisor [?nbv_row_id.GetName]" }',
        'nbn_show_techs = yes',
        'for_each_loop = { array = nbn_rows value = nbr_t log = "NBR_CACHE tech [?nbr_t.GetTokenKey] | [?nbr_t.GetTokenLocalizedKey]" '
        'if = { limit = { check_variable = { nbr_t = token:basic_machine_tools } } '
        'log = "NBR_META start [?nbr_t.GetTokenKey]" '
        'meta_effect = { text = { log = "tech_effect|[TECH]" } TECH = "[?nbr_t.GetTokenKey]" debug = yes } '
        'log = "NBR_META end" } }',
        'deactivate_advisor = hjalmar_schacht', 'nbv_refresh = yes',
        'log = "NBR_CACHE fired advisors=[?nbn_advisors^num] techs=[?nbn_techs^num]"',
    ]
    steps += sample("fired", guesses)
    for page in range(1, 7):
        steps += [f'nbv_select_page_{page} = yes', 'log = "NBR_PAGE [?nbv_page|0]"']
    steps += [f'log = "NBR_ROW {i} [?nbv_snapshot_total_{i}|5] [?ROOT.modifier@{key}|5]"' for i, key in metrics(folder)]
    steps += [f'log = "{marker}"']
    return ('add_namespace = nbr\ncountry_event = { id = nbr.1 hidden = yes is_triggered_only = yes immediate = {\n'
            + '\n'.join(steps) + '\n} }\n')


def tooltip_control(addon):
    """Leave the vanilla controller intact. Clone just its names into a separate scripted window."""
    put(addon / "common/ideas/nbr_supply.txt", """ideas = { country = {
 nbr_plus = { picture = generic_army_support allowed = { always = yes }
  modifier = { supply_consumption_factor = 0.17 } }
} }
""")
    put(addon / "common/dynamic_modifiers/nbr_supply.txt", """nbr_minus = {
 enable = { always = yes }
 supply_consumption_factor = nbr_offset
}
""")
    put(addon / "localisation/simp_chinese/nbr_l_simp_chinese.yml", """l_simp_chinese:
 nbr_plus:0 "静态对照"
 nbr_minus:0 "动态对照"
 nbr_panel:0 "脚本窗口   补给消耗合计 [?nbv_snapshot_total_210|%1]"
 nbr_copy:0 "同名格子"
 nbr_tip:0 "已知科技"
 nbr_meta:0 "动态科技"
 nbr_range:0 "权力平衡"
 nbr_range_tt:0 "[ROOT.GetActiveRangeName]\\n[ROOT.GetActiveRangeModDesc]"
 nbr_high:0 "测试区间"
""", True)
    put(addon / "interface/nbr_control.gui", """guiTypes = {
 containerWindowType = {
  name = "nbr_window"
  position = { x = 675 y = 350 }
  size = { width = 620 height = 260 }
  background = { name = "bg" quadTextureSprite = "GFX_tiled_window" }
  instantTextboxType = { name = "heading" position = { x = 18 y = 18 } font = "hoi_18mbs" text = "nbr_panel" maxWidth = 560 maxHeight = 26 }
  containerWindowType = {
   name = "army_header" position = { x = 18 y = 48 } size = { width = 575 height = 125 }
   gridBoxType = { name = "modifiers_grid" position = { x = 2 y = 60 } size = { width = 500 height = 35 }
    slotsize = { width = 74 height = 33 } max_slots_horizontal = 7 max_slots_vertical = 2 format = "UPPER_LEFT" }
   instantTextboxType = { name = "label" position = { x = 0 y = 10 } font = "hoi_16mbs" text = "nbr_copy" maxWidth = 170 maxHeight = 22 }
   instantTextboxType = { name = "modifier_value" position = { x = 180 y = 10 } font = "hoi_16mbs" text = "COPY" maxWidth = 180 maxHeight = 22 }
  }
  buttonType = { name = "fixed" position = { x = 18 y = 195 } quadTextureSprite = "GFX_button_123x34" buttonText = "nbr_tip" buttonFont = "hoi_16mbs" }
  buttonType = { name = "meta" position = { x = 165 y = 195 } quadTextureSprite = "GFX_button_123x34" buttonText = "nbr_meta" buttonFont = "hoi_16mbs" }
  buttonType = { name = "range" position = { x = 312 y = 195 } quadTextureSprite = "GFX_button_123x34" buttonText = "nbr_range" buttonFont = "hoi_16mbs" pdx_tooltip = "nbr_range_tt" }
 }
}
""")
    put(addon / "common/scripted_guis/nbr_control.txt", """scripted_gui = {
 nbr_control = {
  context_type = player_context
  window_name = "nbr_window"
  visible = { always = yes }
  effects = {
   fixed_click = { custom_effect_tooltip = tech_effect|basic_machine_tools }
   meta_click = {
    meta_effect = {
     text = { custom_effect_tooltip = tech_effect|[TECH] }
     TECH = "[?nbr_selected.GetTokenKey]"
    }
   }
  }
 }
}
""")
    return """nbv_close = yes
log = "NBR_BASE [?modifier@supply_consumption_factor|5]"
add_ideas = nbr_plus
set_variable = { nbr_offset = -0.17 }
add_dynamic_modifier = { modifier = nbr_minus }
force_update_dynamic_modifier = yes
nbv_refresh = yes
for_each_loop = { array = nbn_techs value = nbr_t
 if = { limit = { check_variable = { nbr_t = token:basic_machine_tools } } set_variable = { nbr_selected = nbr_t } }
}
log = "NBR_OFFSET [?modifier@supply_consumption_factor|5] [?nbv_snapshot_total_210|5] [?nbr_selected.GetTokenKey]"
"""


def prepare(name, folder=TOTALS, guesses=False, review=False, tooltip=False):
    if not re.fullmatch(r"probe-[a-zA-Z0-9_-]+", name) or len(metrics(folder)) != 528:
        raise ValueError("Use probe-<name> and build the 528-metric lightweight mod first")
    root = BASE / "runs" / name
    root.mkdir(parents=True, exist_ok=False)
    profile, addon = root / "profile", root / "fixture"
    desc = 'name="NBV engine readout probe"\nsupported_version="1.20.2.*"\n'
    put(addon / "descriptor.mod", desc)
    for key, path in (("light", folder), ("fixture", addon)):
        put(profile / f"mod/{key}.mod", (path / "descriptor.mod").read_text(encoding="utf-8-sig")
            + f'\npath="{path.as_posix()}"\n')
    put(profile / "dlc_load.json", json.dumps({"enabled_mods": ["mod/light.mod", "mod/fixture.mod"], "disabled_dlcs": []}))
    put(profile / "settings.txt", 'language="l_english"\ngraphics={ size={ x=1366 y=768 } fullScreen=no borderless=no vsync=yes }\n'
        'autosave="NEVER"\nmaster_volume=0.000000\nautosave_tocloud=no\nsave_career_to_cloud=no\nhints=no\n')
    marker = "NBR_DONE_" + uuid.uuid4().hex
    put(addon / "common/ideas/nbr.txt", """ideas = { country = {
 nbr_static = { picture = generic_army_support allowed = { always = yes }
  modifier = { political_power_factor = 0.17 } }
} }
""")
    put(addon / "common/dynamic_modifiers/nbr.txt", """nbr_dynamic = {
 enable = { always = yes }
 political_power_factor = nbr_input
}
""")
    put(addon / "common/bop/nbr.txt", """nbr_balance = {
 initial_value = 0
 left_side = nbr_left
 right_side = nbr_right
 range = { id = nbr_mid min = -0.1 max = 0.1 modifier = { stability_factor = 0.11 } }
 side = { id = nbr_left icon = GFX_idea_generic_agrarian_society range = { id = nbr_low min = -1 max = -0.1 } }
 side = { id = nbr_right icon = GFX_idea_generic_agrarian_society range = { id = nbr_high min = 0.1 max = 1 modifier = { stability_factor = -0.03 } } }
}
""")
    put(addon / "common/synchronized_dynamic_tokens/nbr.txt", "basic_machine_tools\n")
    put(addon / "common/scripted_localisation/nbr.txt", """defined_text = { name = NbrIdea text = { localization_key = idea_desc|nbr_static } }
defined_text = { name = NbrTech text = { localization_key = tech_effect|basic_machine_tools } }
""")
    put(addon / "localisation/english/nbr_l_english.yml",
        'l_english:\n nbr_static:0 "Probe static"\n nbr_dynamic:0 "Probe variable"\n nbr_mid:0 "Middle"\n nbr_high:0 "Upper"\n', True)
    put(addon / "common/on_actions/nbr.txt",
        "on_actions = { on_startup = { effect = { GER = { country_event = { id = nbr.1 } } } } }\n")
    script = event(folder, marker, guesses)
    if review or tooltip:
        settings = profile / "settings.txt"
        put(settings, settings.read_text(encoding="utf-8").replace("l_english", "l_simp_chinese"))
    if tooltip:
        script = script.replace(f'log = "{marker}"', tooltip_control(addon) + f'log = "{marker}"')
    elif review:
        script = script.replace(f'log = "{marker}"', 'activate_advisor = hjalmar_schacht\n'
            'nbv_open = yes\nnbn_show_techs = yes\n' + f'log = "{marker}"')
    put(addon / "events/nbr.txt", script)
    metadata = dict(marker=marker, guesses=guesses, review=review, tooltip=tooltip, profile=str(profile), folder=str(folder),
                    files={p.relative_to(folder).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                           for p in sorted(folder.rglob("*")) if p.is_file()},
                    effects_sha256=hashlib.sha256((folder / EFFECTS).read_bytes()).hexdigest())
    put(root / "prepared.json", json.dumps(metadata, indent=2))
    return metadata


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("name")
    parser.add_argument("--guesses", action="store_true")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--review", action="store_true")
    mode.add_argument("--tooltip", action="store_true")
    parser.add_argument("--folder", type=Path, default=TOTALS)
    args = parser.parse_args()
    print(json.dumps(prepare(args.name, args.folder.resolve(), args.guesses, args.review, args.tooltip)))
