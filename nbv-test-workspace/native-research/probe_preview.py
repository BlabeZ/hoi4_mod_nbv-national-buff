"""Start a throwaway country with an unfamiliar technology and an unresearched control."""
import argparse
import json

from build_preview import OUTPUT, MOD
from probe import BASE, prepare, put
from probe_discovery import sample


def build(name):
    m = prepare(name, folder=(OUTPUT/MOD).resolve(), review=True)
    run = BASE / "runs" / name
    fix = run / "fixture"
    key, absent = (sample(kind, name) for kind in ("research", "not_researched"))
    put(fix/"common/technologies/000_nbp.txt", f"""technologies = {{
 {key} = {{
  allow = {{ always = no }}
  start_year = 1936
  supply_consumption_factor = -0.12
  production_factory_max_efficiency_factor = 0.03
 }}
 {absent} = {{
  allow = {{ always = no }}
  start_year = 1936
  supply_consumption_factor = 0.37
 }}
}}
""")
    put(fix/"localisation/simp_chinese/nbp_extra_l_simp_chinese.yml", f"""l_simp_chinese:
 {key}:0 "物流调度试验"
 {absent}:0 "未研究对照"
""", True)
    # The preview code is entirely in the shipped folder. No fixture changes
    # to its GUI, rows, or event. Capture before and after adding technology.
    put(fix/"events/nbr.txt", f"""add_namespace = nbr
country_event = {{
 id = nbr.1 hidden = yes is_triggered_only = yes
 immediate = {{
  nbv_open = yes
  log = "NBP_BEFORE [?nbn_techs^num|0] [?nbv_snapshot_total_210|5]"
  set_technology = {{ {key} = 1 basic_machine_tools = 1 popup = no }}
  force_update_dynamic_modifier = yes
  nbn_show_techs = yes
  log = "NBP_CACHED [?nbn_rows^num|0] [?nbv_snapshot_total_210|5] [?modifier@supply_consumption_factor|5]"
  nbv_refresh = yes
  log = "NBP_REFRESH [?nbn_rows^num|0] [?nbv_snapshot_total_210|5] [?modifier@supply_consumption_factor|5]"
  for_each_loop = {{ array = nbn_rows index = nbp_i value = nbv_row_id
   log = "NBP_ROW [?nbp_i|0] [?nbv_row_id.GetTokenKey] [?nbv_row_id.GetTokenLocalizedKey]"
  }}
  log = "{m['marker']}"
 }}
}}
""")
    m.update(tech=key, absent=absent)
    put(fix/"interface/nbp_monitor.gui", """guiTypes = { containerWindowType = {
 name = "nbd_watch" position = { x = 10 y = 200 } size = { width = 160 height = 50 }
 buttonType = { name = "nbd_record" position = { x = 10 y = 8 }
 quadTextureSprite = "GFX_button_123x34" buttonText = "LOG" buttonFont = "hoi_16mbs" }
} }
""")
    put(fix/"common/scripted_guis/nbp_monitor.txt", """scripted_gui = {
 nbd_watch = {
  context_type = player_context window_name = "nbd_watch"
  visible = { always = yes }
  effects = { nbd_record_click = {
   if = { limit = { has_variable = nbp_choice }
    log = "NBP_PENDING [?nbp_choice.GetTokenKey]"
   }
   else = { log = "NBP_RETURN [?nbn_list|0] [?nbn_rows^num|0] [?nbv_snapshot_total_210|5] [?modifier@supply_consumption_factor|5]" }
  } }
 }
}
""")
    put(run/"prepared.json", json.dumps(m, indent=2))
    return m


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("name")
    m = build(p.parse_args().name)
    print(json.dumps({k:m[k] for k in ("marker", "profile", "tech", "absent")}))
