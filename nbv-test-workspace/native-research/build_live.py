"""0.7.0. Per-row country sources, resolved by the optional local HOI4 text extension."""
import re

from build_bar import EFFECTS, GUI, TRIGGERS, make_payload as bar, once, style

VERSION = "0.7.0"
MOD = "nbv-live"
SLOC = "common/scripted_localisation/nbv_scripted_localisation.txt"
UI = "interface/nbv.gui"

# Display of +0.01 in the game itself distinguishes plain numbers, percentages
# and percentage points. Keep the older packages and the shared registry intact.
SNAPSHOT_UNITS = {
    "autonomy_gain_warscore": "+=2",
    "subjects_autonomy_gain": "+=2",
    "special_forces_cap_flat": "+=2",
    "naval_morale": "+=2",
    "air_volunteer_cap": "+=2",
    "intel_network_gain_factor": "+=%1",
    "own_operative_detection_chance": "-=%%2",
    "enemy_operative_detection_chance": "+=%%2",
}


def view(key, mode="Live"):
    if mode not in ("Live", "Page", "Stat", "Calc") or not re.fullmatch(r"[a-zA-Z0-9_]{1,255}", key):
        raise ValueError(f"Invalid modifier key {key!r}")
    return f"[?ROOT.NBV{mode}_{key}]"


def labels(text, zh, rows):
    entries = dict(re.findall(r'^ (\w+):0 "([^"\n]*)"$', text, re.M))
    new = {}

    def update(key, value):
        if key in new:
            raise ValueError(f"Duplicate generated key {key}")
        new[key] = value

    def choose(key, chinese, english):
        update(key, chinese if zh else english)

    choose("nbv_window_title", "[ROOT.GetName] · 国家修正统计", "[ROOT.GetName] · National modifiers")
    choose("nbv_entry_tooltip", "国家修正统计 · 点击词条查看来源", "National modifiers · Select an entry for sources")
    choose("nbq_help_label", "悬停看来源，点击展开", "Hover for sources · Click to open")
    choose("nbv_totals_note", "列表保留上次合计。悬停或点击查看当前来源。",
           "The list shows the last snapshot. Hover or click for current sources.")
    choose("nbg_index_label", "§Y*§! 原版对照 50", "§Y*§! Compare 50")
    choose("nbg_index_tip", "这 50 项还可在原版界面核对。六个分类中的每项都能点开查看来源。",
           "These 50 also have vanilla comparisons. All six categories support source details.")
    choose("nbg_hint_text", "星号标出可对照原版的词条", "Stars mark vanilla comparisons")
    choose("nbq_title", "[ROOT.GetName] · 修正来源", "[ROOT.GetName] · Sources")
    choose("nbq_go_back", "返回统计", "Back")
    choose("nbl_header", "§Y生效来源§!", "§YContributions§!")
    choose("nbl_snapshot", "上次统计    [NblSaved]", "Last snapshot    [NblSaved]")
    choose("nbl_prev", "上一页", "Previous")
    choose("nbl_next", "下一页", "Next")
    choose("nbl_explain", "§g— 未列出来源      ? 未找到修正\\n明细随游戏结算更新。打开统计或点击刷新会更新列表。\\n部分修正有上下限，合计以游戏结算为准。§!",
           "§g— No rows     ? Unknown modifier\\nSources are live. List totals update on open or refresh.\\nThe game can cap the final total.§!")
    update("nbl_detail", "[NblPage]")
    update("nbl_count", "[NblStat]")
    update("nbl_full", "[NblDetail]")
    for row in rows:
        i, key = row["id"], row["key"]
        update(f"nbv_row_value_{i}", f"[?nbv_snapshot_total_{i}|{row['fmt']}]")
        digits = 3 if row["fmt"].count("%") == 1 else 5
        exact = row["fmt"][:-1] + str(digits)
        update(f"nbl_previous_{i}", f"[?nbv_snapshot_total_{i}|{exact}]")
        current = view(key, "Calc")
        name = entries[f"nbv_row_name_{i}"].removeprefix("§Y*§! ")
        title = f"§Y{name}§!    {current}"
        source = view(key)
        update(f"nbq_selected_{i}", title)
        update(f"nbl_lines_{i}", source)
        update(f"nbl_page_{i}", view(key, "Page"))
        update(f"nbl_stat_{i}", view(key, "Stat"))
        if f"nbq_route_{i}" not in entries:
            update(f"nbq_route_{i}", "$nbl_explain$")
        hint = "§g点击查看明细§!" if zh else "§gClick for details§!"
        update(f"nbv_row_tooltip_{i}", f"{title}\\n{source}\\n{hint}")

    def replace(match):
        key = match[1]
        if key not in new:
            return match[0]
        return f' {key}:0 "{new.pop(key)}"'

    text = re.sub(r'^ (\w+):0 "([^"\n]*)"$', replace, text, flags=re.M)
    return text.rstrip() + "\n" + "".join(f' {k}:0 "{v}"\n' for k, v in new.items())


def panel(text):
    start = text.index('    containerWindowType = {\n        name = "nbq_companion"')
    end = text.index("\n    }\n", start)+6
    preview = text[start:end]
    for control in ("nbq_close", "nbq_back", "nbq_refresh", "nbq_instructions"):
        if preview.count(f'name = "{control}"') != 1:
            raise ValueError(f"Missing {control}")
    return text[:start] + """    containerWindowType = {
        name = "nbq_companion"
        orientation = lower_right
        position = { x = -547 y = -452 }
        size = { width = 512 height = 406 }
        moveable = yes
        click_to_front = yes
        background = { name = "bg" quadTextureSprite = "GFX_tiled_window" }
        iconType = {
            name = "nbl_chrome" position = { x = 8 y = 6 }
            spriteType = "GFX_nbl_header" alwaystransparent = yes
        }
        instantTextboxType = {
            name = "nbq_header" position = { x = 22 y = 14 } font = "hoi_24header"
            text = "nbq_title" maxWidth = 424 maxHeight = 30 alwaystransparent = yes
        }
        buttonType = {
            name = "nbq_close" position = { x = 462 y = 12 } shortcut = "ESCAPE"
            quadTextureSprite = "GFX_closebutton" pdx_tooltip = "CLOSE" clicksound = click_close
        }
        instantTextboxType = {
            name = "nbq_metric" position = { x = 23 y = 60 } font = "hoi_18mbs"
            text = "nbq_selected" maxWidth = 462 maxHeight = 40 alwaystransparent = yes
        }
        instantTextboxType = {
            name = "nbl_sources" position = { x = 23 y = 101 } font = "hoi_16mbs"
            text = "nbl_header" maxWidth = 226 maxHeight = 24 alwaystransparent = yes
        }
        instantTextboxType = {
            name = "nbl_last" position = { x = 258 y = 101 } font = "hoi_16mbs"
            text = "nbl_snapshot" format = right maxWidth = 228 maxHeight = 24 alwaystransparent = yes
        }
        containerWindowType = {
            name = "nbl_view" position = { x = 18 y = 126 }
            size = { width = 470 height = 150 }
            clipping = yes
            background = { name = "nbl_inset" quadTextureSprite = "GFX_tiled_window_small_small" }
            instantTextboxType = {
                name = "nbl_lines" position = { x = 9 y = 3 } font = "hoi_18mbs"
                text = "nbl_detail" maxWidth = 449 maxHeight = 143
                pdx_tooltip = "nbl_full"
            }
        }
        instantTextboxType = {
            name = "nbl_note" position = { x = 213 y = 367 } font = "hoi_16mbs"
            text = "nbl_count" format = center maxWidth = 86 maxHeight = 22 alwaystransparent = yes
        }
        instantTextboxType = {
            name = "nbq_instructions" position = { x = 23 y = 287 } font = "hoi_16mbs"
            text = "nbq_position" maxWidth = 454 maxHeight = 70 alwaystransparent = yes
        }
        buttonType = {
            name = "nbq_back" position = { x = 18 y = 359 } buttonFont = "hoi_16mbs"
            quadTextureSprite = "GFX_button_94x31" buttonText = "nbq_go_back" clicksound = click_default
        }
        buttonType = {
            name = "nbl_prev" position = { x = 118 y = 359 } buttonFont = "hoi_16mbs"
            quadTextureSprite = "GFX_button_94x31" buttonText = "nbl_prev" clicksound = click_default
        }
        buttonType = {
            name = "nbl_next" position = { x = 300 y = 359 } buttonFont = "hoi_16mbs"
            quadTextureSprite = "GFX_button_94x31" buttonText = "nbl_next" clicksound = click_default
        }
        buttonType = {
            name = "nbq_refresh" position = { x = 400 y = 359 } buttonFont = "hoi_16mbs"
            quadTextureSprite = "GFX_button_94x31" buttonText = "nbv_refresh" clicksound = click_default
        }
    }""" + text[end:]


def make_payload():
    rows, files = bar()
    if len({row["key"] for row in rows}) != 528 or len({row["id"] for row in rows}) != len(rows):
        raise ValueError("Check the metric registry")
    if not SNAPSHOT_UNITS.keys() <= {row["key"] for row in rows}:
        raise ValueError("Review snapshot unit overrides")
    for row in rows:
        fmt = SNAPSHOT_UNITS.get(row["key"], row["fmt"])
        row["fmt"] = fmt[:-1] + str(max(2, int(fmt[-1])))
    style(files, "descriptor.mod", lambda t: once(once(t, 'version="0.6.0"', f'version="{VERSION}"'),
          "原生读取（实验）", "实时来源（需配套组件）"))
    # The nonzero filter would hide a key use case. Respect settings in existing games.
    marker = "        clr_country_flag = nbv_show_zero\n        set_country_flag = nbv_light_filter_initialized"
    style(files, EFFECTS, lambda t: once(t, marker, marker.replace("clr_country", "set_country")))
    style(files, EFFECTS, lambda t: once(t, "nbq_pin = {", "nbq_pin = {\n    set_variable = { nbl_page = 0 }"))
    lines = "".join(f"        check_variable = {{ nbv_entry_id = {r['id']} }}\n" for r in rows)
    old = files[TRIGGERS].decode()
    before, sep, tail = old.partition("nbq_mapped = {")
    if not sep or tail.count("check_variable") != 50 or tail.count("\n}") != 1:
        raise ValueError("Review the original locator list")
    files[TRIGGERS] = (before + sep + "\n    OR = {\n" + lines + "    }\n}\n").encode()
    style(files, UI, panel)
    files["interface/nbl_sources.gfx"] = b"""spriteTypes = {
    corneredTileSpriteType = {
        name = "GFX_nbl_header"
        size = { x = 496 y = 44 }
        texturefile = "gfx/interface/tiles/tiled_header_1.dds"
        borderSize = { x = 8 y = 8 }
        tilingCenter = yes
        noOfFrames = 1
        effectFile = "gfx/FX/buttonstate_nodowneffect.lua"
    }
}
"""
    # In contrast to the cached six-page list the selected row must update while pinned.
    marker = 'window_name = "nbq_companion"\n        dirty = nbv_view_revision'
    style(files, GUI, lambda t: once(t, marker, 'window_name = "nbq_companion"'))
    style(files, GUI, lambda t: once(t, "nbq_back_click = { nbq_return = yes }",
        """nbq_back_click = { nbq_return = yes }
            nbl_prev_click = { subtract_from_variable = { nbl_page = 1 } }
            nbl_next_click = { add_to_variable = { nbl_page = 1 } }"""))
    files[SLOC] += b"""
defined_text = { name = NblDetail text = { localization_key = "nbl_lines_[?nbq_metric]" } }
defined_text = { name = NblPage text = { localization_key = "nbl_page_[?nbq_metric]" } }
defined_text = { name = NblStat text = { localization_key = "nbl_stat_[?nbq_metric]" } }
defined_text = { name = NblSaved text = { localization_key = "nbl_previous_[?nbq_metric]" } }
"""
    for lang in ("simp_chinese", "english"):
        style(files, f"localisation/{lang}/nbv_totals_l_{lang}.yml", lambda t: labels(t, lang == "simp_chinese", rows))
    return rows, files
