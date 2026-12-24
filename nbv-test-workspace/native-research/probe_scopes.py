"""Disposable test only. Ask the engine for a project scope and its effect text."""
import argparse
import json
from build_preview import OUTPUT, MOD
from probe import BASE, prepare, put


def fixture(fix, suffix):
    tech = "nbs_research_" + suffix
    projects = ["nbs_"+role+"_"+suffix for role in ("result","bonus","skip")]
    put(fix/"common/technologies/000_nbs.txt", f"""technologies = {{
 {tech} = {{ allow = {{ always = no }} start_year = 1936 supply_consumption_factor = -0.12 }}
}}
""")
    put(fix/"common/ideas/nbsc.txt",
        "ideas = { country = { nbs_reward = { allowed = { always = yes } modifier = { supply_consumption_factor = 0.07 } } } }\n")
    rewards=[f"set_technology = {{ {tech} = 1 popup = no }}", "add_ideas = nbs_reward", "add_political_power = 123"]
    for key, file, reward in zip(projects, ("000_nbs","m_nbs","zzz_nbs"), rewards):
        put(fix/f"common/special_projects/projects/{file}.txt", f"""{key} = {{
 specialization = specialization_air
 prototype_time = sp_time.prototype.short
 complexity = sp_complexity.medium
 ai_will_do = {{ base = 0 }}
 project_output = {{ country_effects = {{ {reward} }} }}
}}
""")
    put(fix/"localisation/simp_chinese/nbs_l_simp_chinese.yml", f"""l_simp_chinese:
 {tech}:0 "试验调度系统"
 {projects[0]}:0 "项目甲  调度研究"
 {projects[1]}:0 "项目乙  统筹试验"
 {projects[2]}:0 "项目丙  未完成"
 nbs_reward:0 "统筹试验成果"
 nbs_title:0 "科研项目对照"
 nbs_desc:0 "变量读取    [?nbs_b.GetName]    [?nbs_t.GetName]"
 nbs_fix:0 "项目固定名称"
 nbs_var:0 "项目变量"
 nbs_tech:0 "转为科技的项目"
 nbs_end:0 "关闭"
""",True)
    return tech,projects


def build(name):
    m=prepare(name,folder=(OUTPUT/MOD).resolve(),review=True)
    root=BASE/"runs"/name
    fix=root/"fixture"
    tech,projects=fixture(fix,"scope")
    pid=[*projects,"sp_air_radar"]
    body=""
    for var,key in zip("tbxr",pid):
        body+=f"""set_variable = {{ nbs_{var} = sp:{key} }}
log = "NBS_REF {var} [?nbs_{var}|0] [?nbs_{var}.GetName] / [?nbs_{var}.GetTokenKey]"
"""
    body+='log = "NBS_COUNTS [?global.special_project^num] [?global.special_projects^num] [?special_projects^num] [?completed_special_projects^num] [?global.technology^num]"\n'
    for stage,op in zip(("base","tech","bonus","radar"),[""]+["complete_special_project = sp:"+s for s in (pid[0],pid[1],pid[-1])]):
        body+=f"""{op}
force_update_dynamic_modifier = yes
nbv_refresh = yes
log = "NBS_TOTAL {stage} [?modifier@supply_consumption_factor|5] [?nbn_techs^num|0] [?num_researched_technologies|0]"
"""
        for var in "tbxr":
            body+=f"""if = {{ limit = {{ is_special_project_completed = var:nbs_{var} }} log = "NBS_OWN {stage} {var}" }}
"""
    body+=f'log = "{m["marker"]}"\n'
    put(fix/"events/nbr.txt",f"""add_namespace = nbr
country_event = {{ id = nbr.1 hidden = yes is_triggered_only = yes immediate = {{
{body}
}} }}
country_event = {{
 id = nbr.2 is_triggered_only = yes title = nbs_title desc = nbs_desc
 option = {{ name = nbs_fix effect_tooltip = {{ complete_special_project = sp:{pid[1]} }} }}
 option = {{ name = nbs_var effect_tooltip = {{ complete_special_project = var:nbs_b }} }}
 option = {{ name = nbs_tech effect_tooltip = {{ complete_special_project = var:nbs_t }} }}
 option = {{ name = nbs_end }}
}}
""")
    put(fix/"common/on_actions/nbr.txt","""on_actions = {
 on_startup = { effect = { GER = { country_event = { id = nbr.1 } } } }
 on_project_completion = { effect = {
  set_temp_variable = { nbs_f = FROM }
  log = "NBS_HOOK [?nbs_f|0] [FROM.GetName] [?nbs_f.GetName]"
 } }
}
""")
    put(fix/"interface/nbs.gui", """guiTypes = { containerWindowType = {
 name = "nbs_ui" position = { x = 120 y = 230 } size = { width = 145 height = 64 }
 buttonType = { name = "nbs_open" position = { x = 10 y = 10 }
 quadTextureSprite = "GFX_button_123x34" buttonText = "nbs_title" buttonFont = "hoi_16mbs" }
} }
""")
    put(fix/"common/scripted_guis/nbs.txt", """scripted_gui = { nbs_ui = {
 context_type = player_context window_name = "nbs_ui"
 visible = { always = yes }
 effects = { nbs_open_click = { country_event = { id = nbr.2 } } }
} }
""")
    m.update(tech=tech, projects=pid)
    put(root/"prepared.json",json.dumps(m,indent=2))
    return m


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("name")
    print(build(p.parse_args().name)["marker"])
