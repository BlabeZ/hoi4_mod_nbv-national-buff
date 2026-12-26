"""Player-context extension browser. Keep gameplay data and scripting independent."""
import re
from itertools import groupby

import catalog_labels
import current_layout
from build_live import GUI, UI, SLOC, EFFECTS, TRIGGERS, once, style

SLOTS = 10
# Only private, per-metric localization keys. Do not rename game properties,
# GUI callbacks, save variables, or any localization supplied by the game.
ROW_KEYS = {
    "nbv_row_name_": "nbvn", "nbv_row_value_": "nbvv", "nbv_row_tooltip_": "nbvt",
    "nbq_selected_": "nbvq", "nbq_route_": "nbvr", "nbl_previous_": "nbvp",
    "nbl_lines_": "nbvl", "nbl_page_": "nbvg", "nbl_stat_": "nbvs",
}
_ROW_REF = re.compile(r'(?<!\w)(' + '|'.join(ROW_KEYS) + r')(?=\d+\b|\[\?)')


def compact_row_keys(text):
    return _ROW_REF.sub(lambda m: ROW_KEYS[m[1]], text)


# These country definitions already have a row and snapshot on the intelligence page.
EXISTING = ("operation_cost", "operation_infiltrate_outcome")
# Metric IDs whose definitions depend on the mounted game data. The offline
# release audit rederives this set independently from the current registration
# table. Retain all original save-variable names and manually captured values.
INDIRECT = frozenset({
    13, 18, 23, 32, 44, 47, 58, 62, 70, 89, 102, 104, *range(118, 126), 127, 131, 143,
    164, 165, 166, 171, *range(175, 179), *range(180, 196), 201, 202, 262, 278, 287,
    294, *range(302, 309), *range(311, 337), 358, 359, 361, 363, 364, 409, 410, 419,
    420, 433, 434, 443, 451, 490, 500, 534, *range(549, 554), 558,
})
GROUPS = (("全部", "All"), ("综合与政治", "General"), ("工业与经济", "Economy"),
          ("陆军", "Army"), ("海军", "Navy"), ("空军", "Air"), ("情报", "Intelligence"))
HINTS = ("nbq_help", "nbn_hint", "nbg_hint", "nbc_note")
# Whole words only. The loaded definition's explicit class always wins.
HINT_WORDS = {
    2: "construction industry industrial economy economic econ gdp factories factory production tax inflation income",
    3: "army infantry division cavalry artillery",
    4: "naval navy fleet dockyard dockyards submarine",
    5: "air aircraft aviation airforce",
    6: "intel intelligence espionage spy operative encryption decryption",
}

EFFECTS_TEXT = """
nbx_open = {
    clr_country_flag = nbv_window_open
    set_variable = { nbx_kind = 0 }
    set_variable = { nbx_page = 0 }
    nbx_list = yes
}
nbx_list = {
    set_variable = { nbx_view = 1 }
    add_to_variable = { nbv_view_revision = 1 }
}
nbx_leave = {
    set_variable = { nbx_view = 0 }
    add_to_variable = { nbv_view_revision = 1 }
}
nbx_return = {
    nbx_leave = yes
    set_country_flag = nbv_window_open
}
nbx_choose = {
    set_variable = { nbl_page = 0 }
    set_variable = { nbx_view = 2 }
    add_to_variable = { nbv_view_revision = 1 }
}
"""


def controls():
    """No tick action. Only the selected live detail requires regular redraws."""
    click = {
        "nbx_close": "nbx_leave = yes",
        "nbx_back": "nbx_return = yes",
        "nbx_reload": "nbx_list = yes",
        "nbx_prev": "subtract_from_variable = { nbx_page = 1 } nbx_list = yes",
        "nbx_next": "add_to_variable = { nbx_page = 1 } nbx_list = yes",
        "nbx_prev_ten": "subtract_from_variable = { nbx_page = 10 } nbx_list = yes",
        "nbx_next_ten": "add_to_variable = { nbx_page = 10 } nbx_list = yes",
    }
    for i in range(len(GROUPS)):
        click[f"nbx_g{i}"] = ("set_variable = { nbx_kind = %d } set_variable = { nbx_page = 0 } "
                               "nbx_list = yes" % i)
    for i in range(SLOTS):
        click[f"nbx_row{i}"] = "set_variable = { nbx_slot = %d } nbx_choose = yes" % i
    actions = "".join(f"            {key}_click = {{ {value} }}\n" for key, value in click.items())
    return """    nbx_catalogue = {
        context_type = player_context
        window_name = "nbx_table"
        dirty = nbv_view_revision
        visible = { check_variable = { nbx_view = 1 } }
        effects = {
""" + actions + """        }
    }
    nbx_breakdown = {
        context_type = player_context
        window_name = "nbx_breakdown_window"
        visible = { check_variable = { nbx_view = 2 } }
        effects = {
            nbx_more_close_click = { nbx_leave = yes }
            nbx_more_back_click = { nbx_list = yes }
            nbx_lines_prev_click = { subtract_from_variable = { nbl_page = 1 } }
            nbx_lines_next_click = { add_to_variable = { nbl_page = 1 } }
        }
    }
"""


def gui(text):
    # TNO moves raid_filter to y=75 at the top, so the old y=-202 is off screen.
    text = once(text, "        parent_window_name = raid_filter\n", "")
    for name in HINTS:
        text, n = re.subn(rf"(?m)^ +{name}_visible = .*\n", "", text)
        if n != 1:
            raise ValueError(name)
    marker = "            nbg_index_button_click"
    return append(once(text, marker, "            nbx_tab_click = { nbx_open = yes }\n" + marker), controls())


def append(text, body):
    if not text.rstrip().endswith("}"):
        raise ValueError("Expected a GUI root")
    return text.rstrip()[:-1] + body + "}\n"


def button(name, x, y, label, *, tip=""):
    hover = f' pdx_tooltip = "{tip}"' if tip else ""
    return f"""        buttonType = {{
            name = "{name}" position = {{ x = {x} y = {y} }}
            quadTextureSprite = "GFX_button_123x34" buttonFont = "hoi_16mbs"
            buttonText = "{label}"{hover} clicksound = click_default
        }}
"""


def label(name, x, y, w, h=24, *, font="hoi_18mbs", align="left", tip=""):
    hover = f'pdx_tooltip = "{tip}"' if tip else "alwaystransparent = yes"
    return f"""        instantTextboxType = {{
            name = "{name}" text = "{name}" position = {{ x = {x} y = {y} }}
            font = "{font}" format = {align} maxWidth = {w} maxHeight = {h} fixedsize = yes
            {hover}
        }}
"""


def window(name, close, width, height, *, header=""):
    return f"""    containerWindowType = {{
        name = "{name}" orientation = center
        position = {{ x = -{width//2} y = -{height//2} }} size = {{ width = {width} height = {height} }}
        moveable = yes click_to_front = yes clipping = yes
        background = {{ name = "{name}_bg" quadTextureSprite = "GFX_tiled_window" }}
{header}        buttonType = {{
            name = "{close}" position = {{ x = -51 y = 13 }} orientation = upper_right
            quadTextureSprite = "GFX_closebutton" shortcut = "ESCAPE" pdx_tooltip = "CLOSE" clicksound = click_close
        }}
"""


def interface(text):
    # The KR Mitteleuropa button occupies the right edge from about -478 to
    # -401 at 100% UI scale. Leave a gap and keep the entry on 720p displays.
    text = once(text, "        position = { x = 0 y = -202 }",
                "        orientation = lower_right\n        position = { x = -80 y = -565 }")
    for name in HINTS:
        start = text.index('        instantTextboxType = {\n            name = "' + name + '"')
        end = text.index("\n        }\n", start) + len("\n        }\n")
        text = text[:start] + text[end:]
    marker = '        buttonType = {\n            name = "nbg_index_button"'
    text = once(text, marker, button("nbx_tab", 430, 104, "nbx_title", tip="nbx_hint") + marker)
    # Draw the title background first so it cannot cover the close button.
    header = """        iconType = {
            name = "nbx_header_bg" position = { x = 8 y = 6 }
            spriteType = "GFX_nbv_header_background" alwaystransparent = yes
        }
"""
    body = window("nbx_table", "nbx_close", 1000, 620, header=header)
    body += label("nbx_header", 24, 14, 890, 32, font="hoi_24header")
    for i in range(len(GROUPS)):
        body += button(f"nbx_g{i}", 24 + 138*i, 61, f"nbx_group_{i}")
    body += label("nbx_help", 27, 105, 940, 25, font="hoi_16mbs")
    for i in range(SLOTS):
        y = 136 + 41*i
        body += f"""        buttonType = {{
            name = "nbx_row{i}" position = {{ x = 24 y = {y} }} size = {{ x = 952 y = 38 }}
            quadTextureSprite = "GFX_tiled_window_small_selectable"
            pdx_tooltip = "nbx_tip{i}" clicksound = click_default
        }}
"""
        body += label(f"nbx_name{i}", 40, y+7, 688)
        body += label(f"nbx_value{i}", 736, y+7, 220, align="right")
    body += button("nbx_back", 24, 561, "nbq_go_back")
    body += button("nbx_prev_ten", 166, 561, "nbx_prev_ten", tip="nbx_jump")
    body += button("nbx_prev", 308, 561, "nbl_prev")
    body += label("nbx_count", 434, 568, 130, align="center")
    body += button("nbx_next", 567, 561, "nbl_next")
    body += button("nbx_next_ten", 710, 561, "nbx_next_ten", tip="nbx_jump")
    body += button("nbx_reload", 853, 561, "nbv_refresh")
    body += "    }\n"
    body += window("nbx_breakdown_window", "nbx_more_close", 720, 410)
    body += label("nbx_selection", 24, 17, 630, 52, font="hoi_24header", tip="nbx_key")
    body += label("nbx_key", 24, 73, 442, 25, font="hoi_16mbs", tip="nbx_key")
    body += label("nbx_total", 470, 70, 218, 28, align="right")
    body += """        containerWindowType = {
            name = "nbx_panel" position = { x = 22 y = 106 }
            size = { width = 674 height = 167 } clipping = yes
            background = { name = "nbx_inset" quadTextureSprite = "GFX_tiled_window_small_small" }
        }
"""
    body += label("nbx_lines", 34, 116, 650, 144, tip="nbx_all")
    body += label("nbx_info", 26, 287, 664, 55, font="hoi_16mbs")
    body += button("nbx_more_back", 24, 353, "nbq_go_back")
    body += button("nbx_lines_prev", 266, 353, "nbl_prev")
    body += label("nbx_line_count", 398, 360, 156, align="center")
    body += button("nbx_lines_next", 566, 353, "nbl_next")
    return append(text, body + "    }\n")


def labels(text, zh, rows):
    strings = {
        "nbx_title": ("扩展修正", "Extra modifiers"),
        "nbx_hint": ("按本局登记名称查询扩展词条。未指定分类时按名称推测，找不到可选「全部」。",
                     "Browse registered entries. Categories may be inferred from keys. Use All if unsure."),
        "nbx_header": ("[ROOT.GetName] · 扩展修正    §Y[NbxGroup]§!", "[ROOT.GetName] · Extra modifiers    §Y[NbxGroup]§!"),
        "nbx_help": ("点击词条看来源，悬停看内部名。列表含零值。0 / 0 表示本组没有匹配项。",
                     "Select a row for sources. Hover for its key. Includes zeros. 0 / 0 means no matches."),
        "nbx_count": ("[?ROOT.NBVXBookX]",) * 2,
        "nbx_prev_ten": ("前 10 页", "-10 pages"),
        "nbx_next_ten": ("后 10 页", "+10 pages"),
        "nbx_jump": ("一次翻 10 页，到首尾时循环。", "Jump 10 pages. Wraps at either end."),
        "nbx_selection": ("§Y[?ROOT.NBVXNameX]§!",) * 2,
        "nbx_key": ("[?ROOT.NBVXCodeX]",) * 2,
        "nbx_total": ("[?ROOT.NBVXCalcX]",) * 2,
        "nbx_lines": ("[?ROOT.NBVXPageX]",) * 2,
        "nbx_line_count": ("[?ROOT.NBVXStatX]",) * 2,
        "nbx_all": ("[?ROOT.NBVXLiveX]",) * 2,
        "nbx_info": ("§g悬停查看全部来源。明细随游戏结算更新。合计受上下限影响。\\n若标题为空，请返回选择有名称的词条。§!",
                     "§gHover for all sources. Totals can be capped.\\nIf the title is blank, return and select a named row.§!"),
    }
    strings.update(current_layout.messages())
    strings.update(catalog_labels.messages())
    # Replaced idea slots and unit groups may have no equivalent in an
    # overhaul. Keep the numeric zero, empty source list and miss distinct.
    for key, pair in {
        "nbl_explain": (
            "§g— 未列出来源    ? 当前游戏找不到这项修正，不能按零计算。\\n大型模组可能替换了原版项目，可到「扩展修正」查找。\\n明细实时更新。打开或刷新列表时更新统计。合计可能受限。§!",
            "§g— No sources    ? Unavailable in this game    0 No net change\\nFor replacements, check Extra modifiers. Totals may be capped.\\nSources are live. Reopen or refresh to update the list.§!"),
        "nbg_index_tip": (
            "这 50 项在原版有对应位置。大型模组可能隐藏部分位置，仍可点击词条查看来源。",
            "These 50 entries have vanilla reference points. Mods may hide some of them. Select a row for sources."),
    }.items():
        line, = re.findall(rf"(?m)^ {key}:0 .*$", text)
        text = once(text, line, f' {key}:0 "{pair[not zh]}"')
    for i, names in enumerate(GROUPS):
        strings[f"nbx_group_{i}"] = names
    for i in range(SLOTS):
        strings[f"nbx_name{i}"] = (f"[?ROOT.NBVXName{i}]",) * 2
        strings[f"nbx_value{i}"] = (f"[?ROOT.NBVXCalc{i}]",) * 2
        strings[f"nbx_tip{i}"] = (f"§Y[?ROOT.NBVXName{i}]§!\\n[?ROOT.NBVXCode{i}]\\n[?ROOT.NBVXLive{i}]",) * 2
    text = re.sub(r"(?m)^ (?:nbn_hint_text|nbq_help_label|nbg_hint_text|nbc_note_text):0 .*\n", "", text)
    # HOI4 expands localization references before the selected country's text queries.
    # Share the exact same title and source expression between hover and detail.
    entries = dict(re.findall(r'^ (\w+):0 "(.*)"$', text, re.M))
    # This single private hint is referenced once per metric per language.
    strings["nbxh"] = ("§g点击查看明细§!", "§gClick for details§!")

    def tooltip(match):
        ident = match[1]
        value = "\\n".join((entries["nbq_selected_" + ident], entries["nbl_lines_" + ident],
                            strings["nbxh"][not zh]))
        if value != match[2]:
            raise ValueError("Review tooltip " + ident)
        return (f' nbv_row_tooltip_{ident}:0 "$nbq_selected_{ident}$\\n'
                f'$nbl_lines_{ident}$\\n$nbxh$"')

    text, count = re.subn(r'^ nbv_row_tooltip_(\d+):0 "(.*)"$', tooltip, text, flags=re.M)
    if count != 528:
        raise ValueError("Missing base tooltips")

    def selected(match):
        # The 50 locator rows have a list-only star. Leave their headings alone.
        key = "nbv_row_name_" + match[1]
        title = entries[key]
        if title.startswith("§Y*§!"):
            return match[0]
        if not match[2].startswith("§Y" + title + "§!"):
            raise ValueError("Review selection title " + key)
        return match[0].replace(title, f"${key}$", 1)

    text = re.sub(r'^ nbq_selected_(\d+):0 "(.*)"$', selected, text, flags=re.M)
    guarded = {r["id"]: r["key"] for r in rows if r["id"] in INDIRECT}
    if len(guarded) != 108:
        raise ValueError("Review data-dependent keys")
    for i, key in guarded.items():
        for prefix in ("nbv_row_value_", "nbl_previous_"):
            field = prefix + str(i)
            if not entries[field].startswith(f"[?nbv_snapshot_total_{i}|"):
                raise ValueError("Unexpected saved value " + field)
            text = once(text, f' {field}:0 "{entries[field]}"', f' {field}:0 "[?ROOT.NBVH{i:03}_{key}]"')
    return text.rstrip() + "\n" + "".join(f' {k}:0 "{v[not zh]}"\n' for k, v in strings.items())


def compact_ids(text, rows):
    """Exact runs of valid integer IDs. Resolver bounds are checked before this trigger."""
    prefix, token, tail = text.partition("nbq_mapped = {")
    ids = sorted(row["id"] for row in rows)
    if not token or sorted(map(int, re.findall(r"nbv_entry_id = (\d+)", tail))) != ids:
        raise ValueError("Review the original selector")
    cases = []
    for _, pairs in groupby(enumerate(ids), lambda p: p[1] - p[0]):
        run = [pair[1] for pair in pairs]
        if len(run) < 3:
            cases.extend(f"check_variable = {{ nbv_entry_id = {i} }}" for i in run)
        else:
            cases.append("AND = { check_variable = { nbv_entry_id > %d } check_variable = { nbv_entry_id < %d } }"
                         % (run[0] - 1, run[-1] + 1))
    return prefix + token + "\n    OR = {\n        " + "\n        ".join(cases) + "\n    }\n}\n"


def compact(text):
    """Pack generated scripts, preserving comments, quoted text and line breaks."""
    return re.sub(r'"(?:\\.|[^"\\])*"|#[^\n]*|[ \t]*([={}])[ \t]*',
                  lambda m: m[1] or m[0], text, flags=re.M)


def extend(files, rows):
    style(files, GUI, gui)
    style(files, UI, interface)
    style(files, EFFECTS, lambda s: once(s, "nbv_open = {\n", "nbv_open = {\n    set_variable = { nbx_view = 0 }\n")
          + EFFECTS_TEXT)
    style(files, TRIGGERS, lambda s: compact_ids(s, rows))
    current_layout.align(files, rows)
    files[SLOC] += b'\ndefined_text = { name = NbxGroup text = { localization_key = "nbx_group_[?nbx_kind]" } }\n'
    style(files, SLOC, compact_row_keys)
    for lang in ("english", "simp_chinese"):
        path = f"localisation/{lang}/nbv_totals_l_{lang}.yml"
        style(files, path, lambda t: compact_row_keys(labels(t, lang == "simp_chinese", rows)))
    # Strip per-row diagnostic comments, retaining credits and an editable source.
    for path in (GUI, EFFECTS, SLOC, TRIGGERS, UI, "interface/nbv_modifier_icons.gfx"):
        style(files, path, lambda s: "\n".join(
            line.lstrip() for line in s.splitlines()
            if line.strip() and not re.match(r"^\s*# \d+: \w+; P\d; runtime_read_validated=", line)
        ) + "\n")
        style(files, path, compact)
