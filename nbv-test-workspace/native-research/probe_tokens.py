"""Isolated experiments. Generated candidates and mutations stay outside the mod."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
from probe_routes import setup, BASE, put


def probe_names(tag):
    return [f"nbz_{tag}_{x}" for x in ("a_start","b_normal","c_hidden","d_inactive","e_end")]


def test_loop(phase):
    return f"""set_temp_variable = {{ nbz_span = nbz_stop }}
subtract_from_temp_variable = {{ nbz_span = nbz_start }}
log = "NBZ_PHASE {phase} first=[?nbz_start|0] last=[?nbz_stop|0] span=[?nbz_span|0]"
if = {{
 limit = {{ check_variable = {{ nbz_span > 0 }} check_variable = {{ nbz_span < 24 }} }}
 for_loop_effect = {{
  start = nbz_start end = nbz_stop value = nbz_index
  if = {{ limit = {{ has_idea = var:nbz_index }}
   log = "NBZ_HIT {phase} [?nbz_index|0] [?nbz_index.GetTokenKey] [?nbz_index.GetTokenLocalizedKey]"
  }}
  else = {{ log = "NBZ_OTHER {phase} [?nbz_index|0] [?nbz_index.GetTokenKey]" }}
 }}
}}
"""


def token_test(root, tag, invalid):
    names=probe_names(tag)
    first, visible, hidden, absent, last=names
    put(root/"common/ideas/nbz_sample.txt", "ideas = {\n"+"".join(
        ("hidden_ideas" if k==hidden else "country")+" = { "+k+
        " = { allowed = { always = yes } picture = generic_army_support } }\n"
        for k in names)+"}\n")
    put(root/"common/synchronized_dynamic_tokens/nbz_sample.txt","\n".join(names)+"\n")
    put(root/"localisation/simp_chinese/nbz_sample_l_simp_chinese.yml",
        "l_simp_chinese:\n"+"".join(f' {k}:0 "样本{i}"\n' for i,k in enumerate(names,1)),True)
    script=""
    for key in names+["nbr_visible","nbr_icon","basic_machine_tools","industrial_complex","land_night_attack"]:
        script+=f'set_temp_variable = {{ nbz_v = token:{key} }}\nlog = "NBZ_REF {key} [?nbz_v|0] [?nbz_v.GetTokenKey]"\n'
    script+=f"""set_variable = {{ nbz_start = token:{first} }}
set_variable = {{ nbz_stop = token:{last} }}
"""
    if invalid:
        script+='''set_temp_variable = { nbz_wrong = token:basic_machine_tools }
if = { limit = { has_idea = var:nbz_wrong } log = "NBZ_NON_IDEA yes" }
else = { log = "NBZ_NON_IDEA no" }
'''
    return (script+test_loop("empty")+f"add_ideas = {visible}\nadd_ideas = {hidden}\n"+test_loop("owned")+
            f"remove_ideas = {visible}\nremove_ideas = {hidden}\n"+test_loop("removed"))


def widget_test(root):
    defs, scripts = "", ""
    for i,host in enumerate(("army_header","navy_header","air_header","special_forces_header")):
        defs+=f"""containerWindowType = {{
 name = "nbz_{host}"
 position = {{ x = 10 y = {10+24*i} }}
 size = {{ width = 166 height = 25 }}
 instantTextboxType = {{ name = "heading" position = {{ x = 0 y = 0 }} font = "hoi_18mbs"
  text = "nbz_{host}" maxWidth = 160 maxHeight = 24 alwaystransparent = yes }}
}}
"""
        scripts+=f"""nbz_{host}_test = {{
 context_type = player_context
 parent_window_name = {host}
 window_name = "nbz_{host}"
 visible = {{ always = yes }}
}}
"""
    defs+="""containerWindowType = {
 name = "nbz_tooltips"
 position = { x = 580 y = 504 }
 size = { width = 438 height = 100 }
 background = { name = "bg" quadTextureSprite = "GFX_tiled_window" }
 buttonType = { name = "nbz_fixed" position = { x = 16 y = 10 } quadTextureSprite = "GFX_button_123x34"
   buttonText = "nbz_a" buttonFont = "hoi_16mbs"
   bound_tooltip = { localization_key = nbz_bind REASON = "tech_effect|basic_machine_tools" } }
 buttonType = { name = "nbz_dynamic" position = { x = 155 y = 10 } quadTextureSprite = "GFX_button_123x34"
   buttonText = "nbz_b" buttonFont = "hoi_16mbs"
   bound_tooltip = { localization_key = nbz_bind REASON = "tech_effect|[?nbr_arg.GetTokenKey]" } }
 buttonType = { name = "nbz_context" position = { x = 294 y = 10 } quadTextureSprite = "GFX_button_123x34"
   buttonText = "nbz_c" buttonFont = "hoi_16mbs" context_aware_tooltip = "[NbzContext]" }
 buttonType = { name = "nbz_change" position = { x = 16 y = 54 } quadTextureSprite = "GFX_button_123x34"
   buttonText = "nbr_switch" buttonFont = "hoi_16mbs" }
 buttonType = { name = "nbz_known" position = { x = 155 y = 54 } quadTextureSprite = "GFX_button_123x34"
   buttonText = "nbz_d" buttonFont = "hoi_16mbs" pdx_tooltip = "nbz_known_tt" }
}
"""
    scripts+="""nbz_tooltip_test = {
 context_type = player_context
 window_name = "nbz_tooltips"
 visible = { NOT = { has_country_flag = nbv_window_open } }
 effects = { nbz_change_click = { nbr_switch_effect = yes } }
}
"""
    put(root/"interface/nbz_test.gui","guiTypes = {\n"+defs+"}\n")
    put(root/"common/scripted_guis/nbz_test.txt","scripted_gui = {\n"+scripts+"}\n")
    put(root/"common/scripted_localisation/nbz_test.txt",'''defined_text = { name = NbzContext text = { localization_key = nbz_context_tt } }
defined_text = { name = NbzKnown text = { localization_key = tech_effect|basic_machine_tools } }
''')
    put(root/"localisation/simp_chinese/nbz_test_l_simp_chinese.yml",'''l_simp_chinese:
 nbz_army_header:0 "§Y陆军挂接§!"
 nbz_navy_header:0 "§Y海军挂接§!"
 nbz_air_header:0 "§Y空军挂接§!"
 nbz_special_forces_header:0 "§Y特种挂接§!"
 nbz_a:0 "固定绑定"
 nbz_b:0 "变量绑定"
 nbz_c:0 "上下文"
 nbz_d:0 "普通提示"
 nbz_bind:0 "绑定结果  $REASON$"
 nbz_context_tt:0 "[?nbr_arg.GetTokenKey]  [NbrFmt]"
 nbz_known_tt:0 "[NbzKnown]"
''',True)


def prepare(name,folder,widgets=False,invalid=False,band=False):
    meta=setup(name,folder.resolve(),prefix=True)
    root=BASE/"runs"/name/"fixture"
    path=root/"events/nbr.txt"
    text=path.read_text(encoding="utf-8-sig")
    tag=sha256(name.encode()).hexdigest()[:6]
    script=token_test(root,tag,invalid)
    if band:
        from token_band import install
        script+=install(root,tag)
    if widgets:
        widget_test(root)
    needle=f'log = "{meta["marker"]}"'
    assert text.count(needle)==1
    put(path,text.replace(needle,script+needle))
    return meta


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("name")
    p.add_argument("--folder",type=Path,default=BASE/"runs/routes-mod/nbv-routes")
    p.add_argument("--widgets",action="store_true")
    p.add_argument("--invalid",action="store_true")
    p.add_argument("--band",action="store_true")
    args=p.parse_args()
    data=prepare(**vars(args))
    print(json.dumps({k:data[k] for k in ("marker","profile")}))
