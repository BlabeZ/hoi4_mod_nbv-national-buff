"""Build the self-contained experiment. All discovery happens inside the player's game."""
import json
from pathlib import Path
from light import build_light

BASE = Path(__file__).resolve().parent
OUTPUT = BASE / "runs/native"
MOD = "nbv-native"
GUI = "common/scripted_guis/nbv_scripted_gui.txt"

CAPTURE = """
nbn_capture = {
    clear_array = nbn_advisors
    every_character = {
        limit = { is_hired_as_advisor = yes }
        add_to_array = { ROOT.nbn_advisors = THIS }
    }
    clear_array = nbn_techs
    for_each_loop = {
        array = researched_techs
        value = nbn_tech
        add_to_array = { nbn_techs = nbn_tech }
    }
}

nbn_show_advisors = {
    set_variable = { nbn_list = 1 }
    nbn_set_rows = yes
    add_to_variable = { nbv_view_revision = 1 }
}

nbn_show_techs = {
    set_variable = { nbn_list = 2 }
    nbn_set_rows = yes
    add_to_variable = { nbv_view_revision = 1 }
}
"""
LISTS = (("advisors", 24), ("techs", 157))


def once(text, marker, replacement):
    if text.count(marker) != 1:
        raise ValueError(f"Unexpected base UI at {marker!r}")
    return text.replace(marker, replacement)


def style(files, path, edit):
    data = files[path]
    codec = "utf-8-sig" if data.startswith(b"\xef\xbb\xbf") else "utf-8"
    files[path] = edit(data.decode(codec)).encode(codec)


def move_layout(files):
    # The host rendered overlapping lists even when their parents were hidden.
    # All three views therefore bind to one array, updated only by UI actions.
    path = "common/scripted_triggers/nbv_triggers.txt"
    triggers = files[path].decode("utf-8")
    start = triggers.index("nbv_prepare_layout = {")
    end = triggers.index("    always = yes", start)
    body = triggers[start + len("nbv_prepare_layout = {"):end]
    tail = triggers.index("nbv_resolve_high_1 = {", end)
    triggers = once(triggers[:start], "    nbv_prepare_layout = yes\n", "") + triggers[tail:]
    files[path] = triggers.encode("utf-8")
    return (body.replace("nbv_display_rows", "nbn_rows")
            .replace("add_to_temp_array", "add_to_array").replace("clear_temp_array", "clear_array")
            .replace("nbv_high_count", "nbv_high_entries_cache^num")
            .replace("nbv_low_count", "nbv_low_entries_cache^num"))


def effects(text, layout):
    text = once(text, "    nbv_capture_totals = yes", "    nbv_capture_totals = yes\n    nbn_capture = yes")
    for action in ["close"] + [f"select_page_{page}" for page in range(1, 7)]:
        start = f"nbv_{action} = {{\n"
        text = once(text, start, start + "    set_variable = { nbn_list = 0 }\n")
    text = once(text, "    nbv_rebuild_cached_lists = yes", "    nbv_rebuild_cached_lists = yes\n    nbn_set_rows = yes")
    return text + CAPTURE + """
nbn_set_rows = {
    if = {
        limit = { check_variable = { nbn_list = 1 } }
        clear_array = nbn_rows
        for_each_loop = { array = nbn_advisors value = nbn_item add_to_array = { nbn_rows = nbn_item } }
    }
    else_if = {
        limit = { check_variable = { nbn_list = 2 } }
        clear_array = nbn_rows
        for_each_loop = { array = nbn_techs value = nbn_item add_to_array = { nbn_rows = nbn_item } }
    }
    else = { nbn_totals_layout = yes }
}

nbn_totals_layout = {""" + layout + "}\n"


def controls(text):
    buttons, rows = "", ""
    for name, x in LISTS:
        buttons += f"""        buttonType = {{
            name = "nbn_{name}_button"
            position = {{ x = {x} y = 104 }}
            quadTextureSprite = "GFX_button_123x34"
            buttonText = "nbn_{name}_label"
            buttonFont = "hoi_16mbs"
            pdx_tooltip = "nbn_help"
            clicksound = click_default
        }}
"""
        rows += f"""    containerWindowType = {{
        name = "nbn_{name}_row"
        size = {{ width = 944 height = 34 }}
        instantTextboxType = {{
            name = "nbn_{name}_item"
            position = {{ x = 8 y = 5 }}
            font = "hoi_18mbs"
            text = "nbn_{name}_text"
            format = left
            maxWidth = 920
            maxHeight = 24
            fixedsize = yes
            alwaystransparent = yes
        }}
    }}

"""
    buttons += """        instantTextboxType = {
            name = "nbn_hint"
            position = { x = 296 y = 111 }
            font = "hoi_16mbs"
            text = "nbn_hint_text"
            format = left
            maxWidth = 520
            maxHeight = 24
            alwaystransparent = yes
        }
        instantTextboxType = {
            name = "nbn_none"
            position = { x = 24 y = 195 }
            font = "hoi_18mbs"
            text = "nbn_empty"
            format = center
            maxWidth = 890
            maxHeight = 24
            alwaystransparent = yes
        }
"""
    marker = '        buttonType = {\n            name = "nbv_filter_button"'
    text = once(text, marker, buttons + marker)
    marker = '    containerWindowType = {\n        name = "nbv_high_heading_row"'
    return once(text, marker, rows + marker)


def scripted(text):
    marker = "            nbv_close_button_click ="
    clicks = "".join(f"            nbn_{name}_button_click = {{ nbn_show_{name} = yes }}\n" for name, _ in LISTS)
    text = once(text, marker, clicks + marker)
    text = once(text, "array = nbv_display_rows", "array = nbn_rows")
    marker = "            nbv_empty_state_visible = {"
    return once(text, marker, """            nbv_filter_button_visible = { check_variable = { nbn_list = 0 } }
            nbn_hint_visible = { check_variable = { nbn_list > 0 } }
            nbn_none_visible = {
                OR = {
                    AND = { check_variable = { nbn_list = 1 } check_variable = { nbn_advisors^num = 0 } }
                    AND = { check_variable = { nbn_list = 2 } check_variable = { nbn_techs^num = 0 } }
                }
            }
""" + marker + "\n                check_variable = { nbn_list = 0 }")


def labels(text, zh):
    strings = {
        "nbn_advisors_label": ("在任顾问", "Advisors")[not zh] + "  [?nbn_advisors^num|0]",
        "nbn_techs_label": ("已研科技", "Techs")[not zh] + "  [?nbn_techs^num|0]",
        "nbn_help": ("上次打开或刷新时的名单。名单中的对象可能不提供国家修正。"
                     "\\n点击上方分类返回合计。", "Roster at last open or refresh. Entries may have no national modifiers."
                     "\\nSelect a category above to return to totals.")[not zh],
        "nbn_hint_text": ("上次刷新时的名单，无法按修正拆分。点上方分类返回。",
                          "Last snapshot. Select a category to return to totals.")[not zh],
        "nbn_empty": ("上次采集时没有找到符合条件的对象。", "No entries at last refresh.")[not zh],
        "nbn_advisors_text": "§Y" + ("在任顾问" if zh else "Advisor") + "§!     [?nbv_row_id.GetName]",
        "nbn_techs_text": ("§Y" + ("已研科技" if zh else "Researched") +
                           "§!     [?nbv_row_id.GetTokenLocalizedKey]"),
    }
    return text.rstrip() + "\n" + "".join(f' {key}:0 "{value}"\n' for key, value in strings.items())


def make_payload():
    rows, files = build_light.make_payload()
    style(files, "descriptor.mod", lambda s: once(s, "仅合计", "原生读取"))
    layout = move_layout(files)
    style(files, build_light.EFFECTS, lambda text: effects(text, layout))
    marker = "    name = NBVRowContainer\n"
    entries = "".join(f"    text = {{ trigger = {{ check_variable = {{ nbn_list = {i} }} }} localization_key = nbn_{name}_row }}\n"
                      for i, (name, _) in enumerate(LISTS, 1))
    style(files, "common/scripted_localisation/nbv_scripted_localisation.txt",
          lambda text: once(text, marker, marker + entries))
    style(files, "interface/nbv.gui", controls)
    style(files, GUI, scripted)
    for lang in ("english", "simp_chinese"):
        style(files, f"localisation/{lang}/nbv_totals_l_{lang}.yml", lambda t: labels(t, lang == "simp_chinese"))
    return rows, files


if __name__ == "__main__":
    print(json.dumps(build_light.write_output(*make_payload(), OUTPUT, MOD, "native_roster"), ensure_ascii=False, indent=2))
