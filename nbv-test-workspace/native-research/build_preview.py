"""Pure mod. Open a vanilla event preview for one cached, researched technology."""
import json

from build_guide import BASE, GUI, make_payload as guide, once, style, write_output

OUTPUT = BASE / "runs/preview"
MOD = "nbv-preview"
EVENT = "events/nbp_preview.txt"
# Only a real, cached list item may select a preview. Do not let another
# click change the backing token of a pending country event.
CLICK = """            nbp_view_click = {
                if = {
                    limit = {
                        check_variable = { nbn_list = 2 }
                        NOT = { has_variable = nbp_choice }
                        is_in_array = { array = nbn_techs value = nbv_row_id }
                    }
                    set_variable = { nbp_choice = nbv_row_id }
                    country_event = { id = nbp_preview.1 }
                }
            }
"""
PREVIEW = """add_namespace = nbp_preview
country_event = {
    id = nbp_preview.1
    is_triggered_only = yes
    title = nbp_title
    desc = nbp_desc
    option = {
        name = nbp_return
        effect_tooltip = {
            meta_effect = {
                text = { custom_effect_tooltip = { localization_key = "tech_effect|[TECH]" } }
                TECH = "[?nbp_choice.GetTokenKey]"
            }
        }
        hidden_effect = { clear_variable = nbp_choice }
    }
}
"""
BUTTON = """        buttonType = {
            name = "nbp_view"
            position = { x = 809 y = 0 }
            quadTextureSprite = "GFX_button_123x34"
            buttonText = "nbp_label"
            buttonFont = "hoi_16mbs"
            pdx_tooltip = "nbp_help"
            clicksound = click_default
        }
"""
LABELS = {
    "nbp_label": ("查看效果", "Effects"),
    "nbp_help": ("打开原版事件窗口。悬停在返回按钮上查看这项科技的效果。",
                 "Open a preview. Hover over Return to see the effects of this technology."),
    "nbp_title": ("已研科技", "Researched technology"),
    "nbp_desc": ("已选择「[?nbp_choice.GetTokenLocalizedKey]」。\\n\\n"
                 "将鼠标停在下方按钮上，查看这项科技的效果。\\n\\n"
                 "游戏也会列出装备解锁等内容。国家修正合计请见统计页。",
                 "Selected technology   [?nbp_choice.GetTokenLocalizedKey]\\n\\n"
                 "Hover over the button below to see the research effects.\\n\\n"
                 "These can include equipment unlocks. See the statistics tabs for country totals."),
    "nbp_return": ("悬停查看效果  ·  点击返回", "Hover for effects   ·   Return"),
}


def interface(source):
    start = source.index('name = "nbn_techs_row"')
    end = source.index("\n    }", start)
    row = once(source[start:end], "maxWidth = 920", "maxWidth = 782")
    return source[:start] + row + "\n" + BUTTON.rstrip() + source[end:]


def make_payload():
    rows, files = guide()
    style(files, "descriptor.mod", lambda s: once(s, 'version="0.3.0"', 'version="0.4.0"'))
    style(files, "interface/nbv.gui", interface)
    marker = "            nbn_techs_button_click ="
    style(files, GUI, lambda s: once(s, marker, CLICK + marker))
    files[EVENT] = PREVIEW.encode("utf-8")
    for index, language in enumerate(("simp_chinese", "english")):
        loc = f"localisation/{language}/nbv_totals_l_{language}.yml"
        extra = "".join(f' {k}:0 "{v[index]}"\n' for k, v in LABELS.items())
        style(files, loc, lambda s: s.rstrip() + "\n" + extra)
    return rows, files


if __name__ == "__main__":
    print(json.dumps(write_output(*make_payload(), OUTPUT, MOD, "native_preview"),
                     indent=2, ensure_ascii=False))
