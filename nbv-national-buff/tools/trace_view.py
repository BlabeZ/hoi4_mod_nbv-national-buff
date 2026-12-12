"""Render a separate live view. It never adds observed sources to the engine total."""
from collections import defaultdict
import re

LANGS = ("simp_chinese", "english")
PAGE_SIZE = 10
SOURCE_LABEL = {
    "simp_chinese": dict(law="法律", trait="特质", decision="决议", dynamic="动态修正", idea=""),
    "english": dict(law="Law", trait="Trait", decision="Decision", dynamic="Dynamic modifier", idea=""),
}


def window(metrics):
    pages = (len(metrics) + PAGE_SIZE - 1) // PAGE_SIZE
    gui = ['''guiTypes = {
 containerWindowType = {
  name = "nbvt_entry"
  position = { x = 0 y = -244 }
  size = { width = 77 height = 40 }
  buttonType = { name = "nbvt_open" position = { x = 3 y = 2 } size = { x = 71 y = 36 }
   quadTextureSprite = "GFX_tiled_window_small_selectable" buttonFont = "hoi_16mbs"
   buttonText = "nbvt_button" pdx_tooltip = "nbvt_title" }
 }
 containerWindowType = {
  name = "nbvt_window"
  orientation = center
  position = { x = -295 y = -251 }
  size = { width = 590 height = 502 }
  moveable = yes
  click_to_front = yes
  background = { name = "bg" quadTextureSprite = "GFX_tiled_window" }
  instantTextboxType = { name = "nbvt_header" position = { x = 24 y = 18 } font = "hoi_24header"
   text = "nbvt_title" maxWidth = 510 maxHeight = 30 }
  buttonType = { name = "nbvt_close" position = { x = 542 y = 14 }
    quadTextureSprite = "GFX_closebutton" shortcut = "ESCAPE" }
  instantTextboxType = { name = "nbvt_help" position = { x = 25 y = 51 } font = "hoi_16mbs"
    text = "nbvt_note" maxWidth = 540 maxHeight = 34 }
''']
    for i in range(min(len(metrics), PAGE_SIZE)):
        y = 88 + 35*i
        gui.append(f'''  containerWindowType = {{
   name = "nbvt_row_{i}" position = {{ x = 20 y = {y} }} size = {{ width = 550 height = 34 }}
   instantTextboxType = {{ name = "nbvt_name_{i}" position = {{ x = 6 y = 5 }} font = "hoi_18mbs"
    text = "nbvt_slot_name_{i}" maxWidth = 404 maxHeight = 25 pdx_tooltip = "nbvt_slot_tip_{i}" }}
   instantTextboxType = {{ name = "nbvt_value_{i}" position = {{ x = 413 y = 5 }} font = "hoi_18mbs"
    text = "nbvt_slot_value_{i}" maxWidth = 128 maxHeight = 25 format = right pdx_tooltip = "nbvt_slot_tip_{i}" }}
  }}
''')
    gui.append('''  instantTextboxType = { name = "nbvt_page_label" position = { x = 224 y = 455 } font = "hoi_18mbs"
    text = "nbvt_page_text" format = center maxWidth = 142 maxHeight = 26 }
  buttonType = { name = "nbvt_prev" position = { x = 23 y = 447 } size = { x = 132 y = 36 }
    quadTextureSprite = "GFX_tiled_window_small_selectable" buttonFont = "hoi_18mbs" buttonText = "nbvt_previous" }
  buttonType = { name = "nbvt_next" position = { x = 435 y = 447 } size = { x = 132 y = 36 }
    quadTextureSprite = "GFX_tiled_window_small_selectable" buttonFont = "hoi_18mbs" buttonText = "nbvt_forward" }
 }
}
''')
    script = '''scripted_gui = {
 nbvt_toggle = {
  context_type = player_context
  parent_window_name = raid_filter
  window_name = "nbvt_entry"
  visible = { always = yes }
  effects = {
   nbvt_open_click = {
    if = { limit = { has_country_flag = nbvt_is_open } clr_country_flag = nbvt_is_open }
    else = { set_country_flag = nbvt_is_open set_variable = { nbvt_page = 1 } }
   }
  }
 }
 nbvt_live = {
  context_type = player_context
  window_name = "nbvt_window"
  visible = { has_country_flag = nbvt_is_open }
  effects = {
   nbvt_close_click = { clr_country_flag = nbvt_is_open }
   nbvt_prev_click = {
    if = { limit = { check_variable = { nbvt_page > 1 } } add_to_variable = { nbvt_page = -1 } }
    else = { set_variable = { nbvt_page = PAGES } }
   }
   nbvt_next_click = {
    if = { limit = { check_variable = { nbvt_page < PAGES } } add_to_variable = { nbvt_page = 1 } }
    else = { set_variable = { nbvt_page = 1 } }
   }
  }
 }
}
'''.replace("PAGES", str(pages))
    return {"interface/nbvt_trace.gui": "".join(gui).encode(),
            "common/scripted_guis/nbvt_trace.txt": script.encode()}


def render_view(rows, metrics, labels):
    payload = window(metrics)
    script = []
    definitions = []
    pages = (len(metrics) + PAGE_SIZE - 1) // PAGE_SIZE
    locale = {
        "simp_chinese": dict(nbvt_button="来源", nbvt_title="播放集来源", nbvt_previous="上一页", nbvt_forward="下一页",
                             nbvt_note="悬停查看已接入的非零来源。合计由游戏提供，明细可能不全。"),
        "english": dict(nbvt_button="Sources", nbvt_title="Playset sources", nbvt_previous="Previous", nbvt_forward="Next",
                        nbvt_note="Hover for tracked contributions. Engine totals may include other sources."),
    }
    for strings in locale.values():
        strings.update(nbvt_empty="", nbvt_page_text=f"[?nbvt_page|0] / {pages}")

    def branch(fn, alternatives, fallback="nbvt_empty"):
        script.append("defined_text = {\n    name = " + fn)
        for test, key in alternatives:
            script.append("    text = { trigger = { " + test + " } localization_key = " + key + " }")
        script.append("    text = { localization_key = " + fallback + " }\n}\n")

    def shared(name, text):
        for strings in locale.values():
            strings[name] = text

    sources = defaultdict(list)
    for row in rows:
        sources[row["key"]].append(row)
    for i, m in enumerate(metrics):
        key = m["key"]
        m.update(tip=f"NBVTMetric{i}", count=len(sources[key]))
        fmt = re.sub(r"\d+$", lambda match: str(max(int(match[0]), 2)), m["fmt"])
        total = "[?ROOT.modifier@" + key + "|" + fmt + "]"
        shared(f"nbvt_value_{i}", total)
        for lang in LANGS:
            base = m["name"] if lang == LANGS[0] else key.replace("_", " ").capitalize()
            locale[lang][f"nbvt_name_{i}"] = labels[lang].get(key) or base
        leaves = []
        for row in sources[key]:
            mirror = row["mirror"]
            fn = "NBVTSource" + str(len(definitions))
            row.update(function=fn)
            unit = "percentage_in_hundred" if "%%" in fmt else "percentage" if "%" in fmt else "number"
            definitions.append(mirror + " = { color_type = neutral value_type = " + unit +
                               " precision = 3 category = country }")
            marker = "ROOT.modifier@" + mirror
            rowfmt = re.sub(r"\d+$", lambda v: str(max(int(v[0]), 3)), fmt) if "%" not in fmt or "%%" in fmt else fmt
            for lang in LANGS:
                name = labels[lang].get(row["name_loc_key"]) or labels["english"].get(row["name_loc_key"]) or row["source_id"]
                kind = SOURCE_LABEL[lang]["law" if row.get("law") else row["source_type"]]
                if kind:
                    name = kind + " · " + name
                # Dynamic variable references cannot be put in hidden_modifier.
                # Identify the copy wherever the engine also lists it natively.
                label = "仅统计，不叠加" if lang == LANGS[0] else "Tracking only, not added"
                locale[lang][mirror] = label + " · " + locale[lang][f"nbvt_name_{i}"]
                locale[lang][mirror+"_line"] = "\\n" + name + " [?" + marker + "|" + rowfmt + "]"
            branch(fn, [("NOT = { check_variable = { " + marker + " = 0 } }", mirror+"_line")])
            leaves.append(f"[{fn}]")
        # Short nested localisations prevent the engine truncating long source lists.
        level = 0
        while len(leaves) > 8:
            groups = []
            for j in range(0, len(leaves), 8):
                name = f"nbvt_group_{i}_{level}_{j}"
                shared(name, "".join(leaves[j:j+8]))
                branch(name, [], name)
                groups.append(f"[{name}]")
            leaves = groups
            level += 1
        for lang in LANGS:
            coverage = f"{m['count']} / {m['candidates']}"
            msg = (f"已接入 {coverage} 条候选，仅列出生效的非零来源"
                   if lang == LANGS[0] else f"Tracking {coverage} candidates. Only nonzero contributions shown.")
            locale[lang][f"nbvt_tip_{i}"] = (
                f"§Y$nbvt_name_{i}$§!   {total}\\n§g{msg}§!" + "".join(leaves))
        branch(m["tip"], [], f"nbvt_tip_{i}")
    for slot in range(min(len(metrics), PAGE_SIZE)):
        for field in ("name", "value", "tip"):
            fn = f"NBVTSlot{field.title()}{slot}"
            shared(f"nbvt_slot_{field}_{slot}", "[" + fn + "]")
            branch(fn, [(f"check_variable = {{ nbvt_page = {i//PAGE_SIZE+1} }}", f"nbvt_{field}_{i}")
                        for i in range(slot, len(metrics), PAGE_SIZE)])
    for lang, strings in locale.items():
        text = f"l_{lang}:\n" + "".join(' ' + k + ':0 "' + v.replace('"', '\\"') + '"\n' for k, v in strings.items())
        payload[f"localisation/{lang}/nbvt_trace_l_{lang}.yml"] = text.encode("utf-8-sig")
    payload["common/modifier_definitions/nbvt_trace.txt"] = ("\n".join(definitions)+"\n").encode()
    payload["common/synchronized_dynamic_tokens/nbvt_trace.txt"] = "".join(r["mirror"]+"\n" for r in rows).encode()
    payload["common/scripted_localisation/nbvt_trace.txt"] = ("\n".join(script)+"\n").encode()
    return payload
