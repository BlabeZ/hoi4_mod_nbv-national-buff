"""Pin live top-bar tooltips alongside a snapshot without enumerating their sources."""
import json
import re

from build_guide import ORDER, layout, navigation, overlays
from build_science import BASE, EFFECTS, GUI, make_payload as science, once, style, write_output

MOD = "nbv-bar"
OUTPUT = BASE / "runs/bar-final"
TRIGGERS = "common/scripted_triggers/nbv_triggers.txt"
# Geometry in interface/topbar.gui, parent "topbar". Two pairs share a tooltip.
SPOTS = {
    "pol_power": (100, "政治点数", "Political Power"),
    "stability": (173, "稳定度", "Stability"),
    "war_support": (246, "战争支持度", "War Support"),
    "cp": (727, "指挥点数", "Command Power"),
}
LINKS = {
    "political_power_factor": ("pol_power", "看每日变化里的百分比。", "Check the percentages under daily change."),
    "political_power_gain": ("pol_power", "看每日变化里的固定加值。", "Check the flat additions to daily change."),
    "stability_factor": ("stability", "看基础值下方的修正，不计执政党支持率和下方的影响。", "Below Base, exclude party popularity and effects of stability."),
    "war_support_factor": ("war_support", "看基础值下方的来源，略过战争支持度带来的影响。", "Read the sources below Base, above the effects of war support."),
    "command_power_gain": ("cp", "看每日增长里的固定加值。", "Check the flat additions to daily growth."),
    "command_power_gain_mult": ("cp", "看每日增长里的百分比。", "Check the percentages under daily growth."),
}


def bar_navigation(rows):
    ids = {r["key"]: r["id"] for r in rows}
    return {ids[key]: ("topbar", spot, key) for key, (spot, _, _) in LINKS.items()}


def position(group, spot, key):
    return group, SPOTS[spot][0], 2


def labels(text, zh, nav, count):
    def read(key):
        match, = re.findall(rf'^ {key}:0 "(.*)"$', text, re.M)
        return match

    def change(key, value):
        nonlocal text
        text = once(text, f' {key}:0 "{read(key)}"', f' {key}:0 "{value}"')

    change("nbg_index_label", ("原版明细  " if zh else "Sources  ") + str(count))
    title = ("§Y顶栏§!     点词条，再悬停对应数字" if zh else
             "§YTop bar§!     Select a row, then hover over the matching number")
    extra = {"nbg_group_10005": title}
    for metric, (_, spot, key) in nav.items():
        name = read(f"nbv_row_name_{metric}")
        value = read(f"nbv_row_value_{metric}")
        target = SPOTS[spot][1 if zh else 2]
        hint = LINKS[key][1 if zh else 2]
        if zh:
            where = f"悬停在顶栏的§Y{target}§!数字上。"
            note = "点击保留合计，再" + where
            caveat = "原版实时显示，基础值和取整可能影响读数。"
        else:
            where = f"Hover over §Y{target}§! in the top bar."
            note = "Click to pin. " + where
            caveat = "Live values can include the base or be rounded."
        extra[f"nbq_selected_{metric}"] = f"§Y{name}§!    {value}"
        extra[f"nbq_route_{metric}"] = where + "\\n" + hint + "\\n§g" + caveat + "§!"
        change(f"nbv_row_name_{metric}", "§Y*§! " + name)
        tooltip = f"nbv_row_tooltip_{metric}"
        change(tooltip, read(tooltip).split("\\n")[0] + "\\n" + note)
    return text.rstrip() + "\n" + "".join(f' {k}:0 "{v}"\n' for k, v in extra.items())


def make_payload():
    rows, files = science()
    old, bar = navigation(rows), bar_navigation(rows)
    if set(old).intersection(bar):
        raise ValueError("Multiple destinations for one metric")
    headings = {"topbar": 10005, **{group: 10001 + i for i, group in enumerate(ORDER)}}
    style(files, "descriptor.mod", lambda s: once(s, 'version="0.5.0"', 'version="0.6.0"'))
    style(files, EFFECTS, lambda s: once(s, layout(old), layout(bar | old, headings)))
    marker = "nbq_mapped = {\n    OR = {\n"
    checks = "".join(f"        check_variable = {{ nbv_entry_id = {i} }}\n" for i in bar)
    style(files, TRIGGERS, lambda s: once(s, marker, marker + checks))
    # At 1366 x 768 the CP tooltip covered the value in the upper-right panel.
    # Keep one draggable companion and its existing click handlers in all views.
    style(files, "interface/nbv.gui", lambda s: once(
        s, 'name = "nbq_companion"\n        orientation = upper_right\n        position = { x = -524 y = 164 }',
        'name = "nbq_companion"\n        orientation = lower_right\n        position = { x = -524 y = -284 }'))
    pins, frames = zip(*overlays(bar, position, {"topbar": "topbar"}))
    for path, blocks in ((GUI, pins), ("interface/nbv.gui", frames)):
        def append(s):
            if not s.rstrip().endswith("}"):
                raise ValueError(path)
            return s.rstrip()[:-1] + "".join(blocks) + "}\n"
        style(files, path, append)
    for lang in ("simp_chinese", "english"):
        style(files, f"localisation/{lang}/nbv_totals_l_{lang}.yml",
              lambda s: labels(s, lang == "simp_chinese", bar, len(bar) + len(old)))
    return rows, files


if __name__ == "__main__":
    print(json.dumps(write_output(*make_payload(), OUTPUT, MOD, "native_bar"),
                     ensure_ascii=False, indent=2))
