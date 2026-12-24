"""Render research effects from cached row scopes using the game's description builder."""
import json
from build_preview import GUI, BASE, style, once, write_output, make_payload as preview
from build_guide import EFFECTS, SLOC

OUTPUT = BASE / "runs/science"
MOD = "nbv-science"
TECH_HELP = """            nbp_inline = {
                effect_tooltip = {
                    meta_effect = {
                        text = { custom_effect_tooltip = { localization_key = "tech_effect|[TECH]" } }
                        TECH = "[?nbv_row_id.GetTokenKey]"
                    }
                }
            }
"""


PROJECTS = """on_actions = {
    on_project_completion = {
        effect = { add_to_array = { nbc_records = FROM } }
    }
}
"""


def capture(s):
    start = "nbn_capture = {\n"
    s = once(s, start, start + """    clear_array = nbc_projects
    for_each_loop = {
        array = nbc_records value = nbc_project
        if = {
            limit = {
                is_special_project_completed = var:nbc_project
                var:nbc_project = { owner = { tag = ROOT } }
                NOT = { is_in_array = { array = nbc_projects value = nbc_project } }
            }
            add_to_array = { nbc_projects = nbc_project }
        }
    }
""")
    last = "    else = { nbn_totals_layout = yes }"
    return once(s, last, """    else_if = {
        limit = { check_variable = { nbn_list = 4 } }
        clear_array = nbn_rows
        for_each_loop = { array = nbc_projects value = nbn_item add_to_array = { nbn_rows = nbn_item } }
    }
""" + last) + """
nbc_list = {
    set_variable = { nbn_list = 4 }
    nbn_set_rows = yes
    add_to_variable = { nbv_view_revision = 1 }
}
"""


def script(s):
    marker = "            nbp_view_click ="
    s = once(s, marker, TECH_HELP + """            nbc_tab_click = { nbc_list = yes }
            nbc_reward_click = {
                effect_tooltip = { complete_special_project = var:nbv_row_id }
            }
""" + marker)
    marker = "            nbn_none_visible = {"
    return once(s,marker,"""            nbc_note_visible = { check_variable = { nbn_list = 4 } }
            nbc_empty_visible = { check_variable = { nbn_list = 4 } check_variable = { nbc_projects^num = 0 } }
""" + marker)


def interface(s):
    for name in ("nbn_hint", "nbq_help", "nbg_hint"):
        i = s.index(f'name = "{name}"')
        j = s.index("\n        }", i)
        block = once(s[i:j], "x = 295", "x = 425")
        s = s[:i] + block + s[j:]
    marker='        buttonType = {\n            name = "nbg_index_button"'
    s=once(s,marker,"""        buttonType = {
            name = "nbc_tab" position = { x = 290 y = 104 }
            quadTextureSprite = "GFX_button_123x34" buttonText = "nbc_label"
            buttonFont = "hoi_16mbs" pdx_tooltip = "nbc_help" clicksound = click_default
        }
        instantTextboxType = {
            name = "nbc_note" position = { x = 425 y = 111 } font = "hoi_16mbs"
            text = "nbc_note_text" maxWidth = 143 maxHeight = 24 alwaystransparent = yes
        }
        instantTextboxType = {
            name = "nbc_empty" position = { x = 24 y = 195 } font = "hoi_18mbs"
            text = "nbc_empty_text" maxWidth = 890 maxHeight = 74 alwaystransparent = yes
        }
""" + marker)
    return s.rstrip()[:-1] + """    containerWindowType = {
        name = "nbc_project_row" size = { width = 944 height = 34 }
        instantTextboxType = {
            name = "nbc_project_item" position = { x = 8 y = 5 }
            font = "hoi_18mbs" text = "nbc_project_name" format = left
            maxWidth = 782 maxHeight = 24 fixedsize = yes alwaystransparent = yes
        }
        buttonType = {
            name = "nbc_reward" position = { x = 809 y = 0 }
            quadTextureSprite = "GFX_button_123x34" buttonText = "nbc_show"
            buttonFont = "hoi_16mbs" pdx_tooltip = "nbc_details"
        }
    }
}
"""


def labels(text, zh):
    for k,values in {
        "nbq_help_label": ("§Y*§! 对照原版", "§Y*§! Locate"),
        "nbn_hint_text": ("上次刷新时", "Last refresh"),
        "nbg_hint_text": ("含零值，点选定位", "Includes zeros"),
    }.items():
        old, = (s for s in text.splitlines() if s.startswith(f" {k}:0 "))
        text = once(text,old,f' {k}:0 "{values[not zh]}"')
    extra = {
        "nbc_label": ("科研项目  [?nbc_projects^num|0]", "Projects  [?nbc_projects^num|0]"),
        "nbc_note_text": ("启用后完成的项目", "Since enabled"),
        "nbc_help": ("记录本模组启用后完成的专项计划。打开或刷新时更新名单。完成奖励可能包含科技、精神或一次性效果。",
                     "Projects completed since enabling this mod. Open or refresh to update. Rewards can include technologies, spirits or one-time effects."),
        "nbc_empty_text": ("尚未记录已完成的专项计划。启用前完成的项目可能缺失。", "No completions recorded. Earlier projects may be missing."),
        "nbc_project_name": ("已完成     [?nbv_row_id.GetName]", "Completed     [?nbv_row_id.GetName]"),
        "nbc_show": ("悬停看奖励", "Rewards"),
        "nbc_details": ("[!nbc_reward_click]\\n§g原版完成说明，可能含一次性效果。§!", "[!nbc_reward_click]\\n§gCompletion preview. May include one-time rewards.§!"),
    }
    text = text.rstrip()+"\n"+"".join(f' {k}:0 "{v[not zh]}"\n' for k,v in extra.items())
    old, = (s for s in text.splitlines() if s.startswith(" nbp_help:0 "))
    hint = "点击打开单独说明" if zh else "Click for a separate view"
    return once(text, old, ' nbp_help:0 "§Y[?nbv_row_id.GetTokenLocalizedKey]§!\\n[!nbp_inline]\\n§g'+hint+'§!"')


def make_payload():
    rows, files = preview()
    style(files, "descriptor.mod", lambda s: once(s, 'version="0.4.0"', 'version="0.5.0"'))
    style(files, GUI, script)
    style(files, EFFECTS, capture)
    style(files, "interface/nbv.gui", interface)
    marker = "    name = NBVRowContainer\n"
    style(files, SLOC, lambda s: once(s,marker,marker+"""    text = { trigger = { check_variable = { nbn_list = 4 } } localization_key = nbc_project_row }
"""))
    files["common/on_actions/nbc_projects.txt"] = PROJECTS.encode("utf-8")
    for lang in ("simp_chinese", "english"):
        style(files, f"localisation/{lang}/nbv_totals_l_{lang}.yml",
              lambda s: labels(s,lang=="simp_chinese"))
    return rows, files


if __name__ == "__main__":
    print(json.dumps(write_output(*make_payload(), OUTPUT, MOD, "native_science"),
                     ensure_ascii=False, indent=2))
