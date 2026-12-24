"""Test variable descriptions inside a genuine country event, in a throwaway game only."""
import argparse
import json

from probe_discovery import BASE, setup, put


def build(name):
    m = setup(name, "ab", salt="three", diagnostic=False, reader="# No numeric survey.\n")
    fix = BASE / "runs" / name / "fixture"
    k = m["keys"]["a"]
    put(fix / "common/scripted_localisation/nbd.txt", "# No scripted text.\n")
    put(fix / "common/synchronized_dynamic_tokens/nbd_controls.txt", "basic_machine_tools\n")
    put(fix / "common/scripted_guis/nbd.txt", """scripted_gui = {
 nbd_ui = {
  context_type = player_context window_name = "nbd_ui"
  visible = { always = yes }
  effects = {
   nbd_open_click = {
    log = "NBD_OPEN [?modifier@supply_consumption_factor|5]"
    country_event = { id = nbd.2 }
   }
  }
 }
}
""")
    put(fix / "interface/nbd.gui", """guiTypes = { containerWindowType = {
 name = "nbd_ui" position = { x = 120 y = 230 } size = { width = 145 height = 64 }
 buttonType = { name = "nbd_open" position = { x = 10 y = 10 }
 quadTextureSprite = "GFX_button_123x34" buttonText = "nbd_title" buttonFont = "hoi_16mbs" }
} }
""")
    put(fix / "localisation/simp_chinese/nbd_l_simp_chinese.yml", """l_simp_chinese:
 nbd_title:0 "查看效果"
 nbd_desc:0 "本次测试只查看说明。\\n精神编号对应 [?nbd_valid.GetTokenLocalizedKey]\\n科技编号对应 [?nbd_tech.GetTokenLocalizedKey]"
 nbd_compare:0 "固定名称对照"
 nbd_variable:0 "精神与标志混排"
 nbd_meta:0 "动态拼接名称"
 nbd_techname:0 "科技效果"
 nbd_empty:0 "以下为标志对照"
 nbd_end:0 "对照结束"
""", True)
    # Registered idea only, no unsynchronized sentinel. Deliberately test a
    # non-idea of the same type as the mixed names seen in the earlier runs.
    put(fix / "events/nbr.txt", """add_namespace = nbd
country_event = {
 id = nbd.1 hidden = yes is_triggered_only = yes
 immediate = {
  set_variable = { nbd_valid = token:%s }
  set_variable = { nbd_wrong = token:%s }
  activate_advisor = hjalmar_schacht
  set_technology = { basic_machine_tools = 1 popup = no }
  nbn_capture = yes
  for_each_loop = { array = political_advisor value = nbd_entry
   log = "NBD_ADVISOR [?nbd_entry|0] [?nbd_entry.GetName] [?nbd_entry.GetTokenKey]"
  }
  for_each_loop = { array = nbn_advisors value = nbd_entry
   log = "NBD_CHARACTER [?nbd_entry|0] [?nbd_entry.GetName]"
  }
  for_each_loop = { array = nbn_techs value = nbd_entry
   if = { limit = { check_variable = { nbd_entry = token:basic_machine_tools } }
    set_variable = { nbd_tech = nbd_entry }
   }
  }
  log = "NBD_SETUP [?nbd_valid.GetTokenKey] [?nbd_wrong.GetTokenKey] [?nbd_tech.GetTokenKey] [?modifier@supply_consumption_factor|5]"
  log = "%s"
 }
}
country_event = {
 id = nbd.2 title = nbd_title desc = nbd_desc
 is_triggered_only = yes
 option = { name = nbd_compare
  custom_effect_tooltip = idea_desc|%s
  custom_effect_tooltip = tech_effect|basic_machine_tools
 }
 option = { name = nbd_variable
  effect_tooltip = { add_ideas = var:nbd_valid }
  custom_effect_tooltip = nbd_empty
  effect_tooltip = { add_ideas = var:nbd_wrong }
  custom_effect_tooltip = nbd_end
  hidden_effect = { log = "NBD_CLOSE [?modifier@supply_consumption_factor|5]" }
 }
 option = { name = nbd_meta
  meta_effect = {
   text = {
    custom_effect_tooltip = idea_desc|[SPIRIT]
    custom_effect_tooltip = tech_effect|[TECH]
   }
   SPIRIT = "[?nbd_valid.GetTokenKey]"
   TECH = "[?nbd_tech.GetTokenKey]"
  }
 }
 option = { name = nbd_techname
  effect_tooltip = {
   meta_effect = {
    text = { custom_effect_tooltip = { localization_key = tech_effect|[TECH] } }
    TECH = "[?nbd_tech.GetTokenKey]"
   }
  }
 }
}
""" % (k["synced"], k["noise"], m["marker"], k["synced"]))
    return m


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("name")
    meta = build(parser.parse_args().name)
    print(json.dumps({key: meta[key] for key in ("profile", "marker")}))
