"""Native totals plus a small snapshot window for use beside the vanilla tooltip."""
import json
import re

from build_native import BASE, GUI, make_payload as native, style, once
from light.build_light import EFFECTS, write_output

OUTPUT = BASE / "runs/routes-mod"
MOD = "nbv-routes"
SLOC = "common/scripted_localisation/nbv_scripted_localisation.txt"
GROUP = {
    "army": ("陆军总览", "Army Overview", "O", 7),
    "navy": ("海军总览", "Navy Overview", "P", 7),
    "air": ("空军总览", "Air Overview", "L", 7),
    "special": ("军官团的特种部队栏", "Officer Corps > Special Forces", "Shift+E", 5),
}


def navigation(rows):
    metrics = {r["key"]:r["id"] for r in rows}
    slots = json.loads((BASE/"evidence/grid_keys.json").read_bytes())
    result = {}
    for s in slots:
        if s["key"] not in metrics:
            continue
        group = s["group"]
        r, c = divmod(s["index"] - 1, GROUP[group][3])
        result[metrics[s["key"]]] = (group, r+1, c+1)
    if len(result) != 44 or result[210] != ("army", 2, 3):
        raise ValueError("Review the slot map before building this UI")
    return result


def effects(text):
    text = once(text, "nbv_open = {\n", "nbv_open = {\n    clr_country_flag = nbq_active\n")
    return text + """
nbq_pin = {
    set_variable = { nbq_metric = nbv_entry_id }
    clr_country_flag = nbv_window_open
    set_country_flag = nbq_active
    add_to_variable = { nbv_view_revision = 1 }
}
nbq_return = {
    clr_country_flag = nbq_active
    set_country_flag = nbv_window_open
    add_to_variable = { nbv_view_revision = 1 }
}
nbq_dismiss = {
    clr_country_flag = nbq_active
    add_to_variable = { nbv_view_revision = 1 }
}
"""


def attach(text):
    # Use the same row resolver as the hovered label. Never run capture on a pin.
    clicks = ""
    for band,n in (("high",3),("low",4)):
        for i in range(1,n+1):
            clicks+=f"""            nbv_{band}_hitbox_{i}_click = {{
                if = {{
                    limit = {{ nbv_resolve_{band}_{i} = yes nbq_mapped = yes }}
                    nbq_pin = yes
                }}
            }}
"""
    text = once(text, "            nbn_hint_visible =", "            nbq_help_visible = { check_variable = { nbn_list = 0 } }\n            nbn_hint_visible =")
    text = once(text,"            nbv_close_button_click =",clicks+"            nbv_close_button_click =")
    return text.rstrip()[:-1]+"""    nbq_compare = {
        context_type = player_context
        window_name = "nbq_companion"
        dirty = nbv_view_revision
        visible = { has_country_flag = nbq_active }
        effects = {
            nbq_back_click = { nbq_return = yes }
            nbq_refresh_click = { nbv_refresh = yes }
            nbq_close_click = { nbq_dismiss = yes }
        }
    }
}
"""


def ui(text):
    hint = """        instantTextboxType = {
            name = "nbq_help"
            position = { x = 300 y = 111 }
            font = "hoi_16mbs"
            text = "nbq_help_label"
            maxWidth = 400
            maxHeight = 23
            fixedsize = yes
            alwaystransparent = yes
        }
"""
    text = once(text, '        instantTextboxType = {\n            name = "nbn_hint"',hint+'        instantTextboxType = {\n            name = "nbn_hint"')
    return text.rstrip()[:-1]+"""    containerWindowType = {
        name = "nbq_companion"
        orientation = upper_right
        position = { x = -524 y = 164 }
        size = { width = 474 height = 224 }
        moveable = yes
        click_to_front = yes
        background = { name = "bg" quadTextureSprite = "GFX_tiled_window" }
        instantTextboxType = {
            name = "nbq_header" position = { x = 18 y = 12 } font = "hoi_18mbs"
            text = "nbq_title" maxWidth = 394 maxHeight = 26 alwaystransparent = yes
        }
        buttonType = {
            name = "nbq_close" position = { x = 429 y = 8 }
            quadTextureSprite = "GFX_closebutton" pdx_tooltip = "CLOSE" clicksound = click_close
        }
        instantTextboxType = {
            name = "nbq_metric" position = { x = 18 y = 48 } font = "hoi_18mbs"
            text = "nbq_selected" maxWidth = 440 maxHeight = 48 alwaystransparent = yes
        }
        instantTextboxType = {
            name = "nbq_instructions" position = { x = 18 y = 98 } font = "hoi_16mbs"
            text = "nbq_position" maxWidth = 440 maxHeight = 76 alwaystransparent = yes
        }
        buttonType = {
            name = "nbq_back" position = { x = 18 y = 178 } buttonFont = "hoi_16mbs"
            quadTextureSprite = "GFX_button_123x34" buttonText = "nbq_go_back" clicksound = click_default
        }
        buttonType = {
            name = "nbq_refresh" position = { x = 330 y = 178 } buttonFont = "hoi_16mbs"
            quadTextureSprite = "GFX_button_123x34" buttonText = "nbv_refresh" clicksound = click_default
        }
    }
}
"""


def loc(text, zh, nav):
    data = {
        "nbq_help_label": ("点击带 §Y*§! 的词条，对照原版来源", "Click a §Y*§! row to locate the vanilla tooltip.")[not zh],
        "nbq_title": ("§Y来源对照§!    上次打开或刷新的合计", "§YCompare sources§!    Last snapshot")[not zh],
        "nbq_selected": "[NbqMetric]",
        "nbq_position": "[NbqLocation]",
        "nbq_go_back": ("返回统计","Back to totals")[not zh],
    }
    for i, (g, r, c) in nav.items():
        cn, en, key, _ = GROUP[g]
        name, value = (re.search(rf'^ nbv_row_{kind}_{i}:0 "(.*)"$',text,re.M)[1] for kind in ("name","value"))
        text = once(text,f' nbv_row_name_{i}:0 "{name}"',f' nbv_row_name_{i}:0 "§Y*§! {name}"')
        data[f"nbq_selected_{i}"]=f"§Y{name}§!    {value}"
        if zh:
            spot = f"§Y{cn}§!（默认 {key}）"
            grid = f"第 {r} 行第 {c} 格"
            data[f"nbq_route_{i}"]=f"打开{spot}。\\n悬停在修正栏§Y{grid}§!查看来源。\\n§g原版提示随游戏变化，可能含基础值。§!"
            note = f"点击保留合计，前往{spot}，{grid}。"
        else:
            spot = f"§Y{en}§! ({key})"
            grid = f"row {r}, column {c}"
            data[f"nbq_route_{i}"]=f"Open {spot}.\\nHover over §Y{grid}§! in the modifier grid.\\n§gLive tooltips can include the base value.§!"
            note = f"Click to pin. Open {spot}, {grid}."
        line, = [s for s in text.splitlines() if s.startswith(f' nbv_row_tooltip_{i}:0 ')]
        text = once(text,line, line.split("\\n")[0]+"\\n"+note+'"')
    return text.rstrip()+"\n"+"".join(f' {k}:0 "{v}"\n' for k,v in data.items())


def make_payload():
    rows, files = native()
    nav = navigation(rows)
    style(files, "descriptor.mod",lambda t:once(t,'version="0.1.0"','version="0.2.0"'))
    style(files,EFFECTS,effects)
    style(files,GUI,attach)
    style(files,"interface/nbv.gui",ui)
    checks = "".join(f"        check_variable = {{ nbv_entry_id = {i} }}\n" for i in sorted(nav))
    files["common/scripted_triggers/nbv_triggers.txt"]+=("\nnbq_mapped = {\n    OR = {\n"+checks+"    }\n}\n").encode()
    files[SLOC]+=b"""
defined_text = { name = NbqMetric text = { localization_key = "nbq_selected_[?nbq_metric]" } }
defined_text = { name = NbqLocation text = { localization_key = "nbq_route_[?nbq_metric]" } }
"""
    for lang in ("english","simp_chinese"):
        style(files,f"localisation/{lang}/nbv_totals_l_{lang}.yml",lambda t:loc(t,lang=="simp_chinese",nav))
    return rows,files


if __name__ == "__main__":
    data=write_output(*make_payload(),OUTPUT,MOD,"native_routes")
    print(json.dumps(data,indent=2,ensure_ascii=False))
