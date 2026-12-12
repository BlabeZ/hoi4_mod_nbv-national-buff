#!/usr/bin/env python3
"""Rebuild NBV backend files from the user display layout and stable registry.

Run: python tools/build_backend.py
Check without changing files: python tools/build_backend.py --check

Only the three backend files listed in OUTPUTS are written. The UI layout,
localization, metric catalog and game installation are never modified.
"""
from pathlib import Path
import argparse
import json
import re

ROOT = Path(__file__).resolve().parents[1]
PAGES = ["政治", "工业", "陆军", "海军", "空军", "情报"]

_GUI = r"""# National Buff Viewer. Stable IDs: metric-index.json; GUI order: display-layout.json.
# KR 1521695605: Mitteleuropa entry attachment, separate window and country flags.
# BUFF UI 3795966002: numbered metric lists and direct ROOT.modifier localization.
# TNO 3449417512: calculator_visible -> temp array -> dynamic_lists pattern.
# TNO reference: common/scripted_guis/TNO_Politics.txt:1025,1044;
# interface/TNO_SG_Politics_Misc.gui:73 (calculator icon before the list).
# This UI and its timing still require validation in the target engine version.
# State is per country. No gameplay modifiers are set, summed or cached.
@@UPDATE_POLICY@@
scripted_gui = {
    nbv_entry = {
        context_type = player_context
        parent_window_name = raid_filter
        window_name = "nbv_entry_window"
        visible = { always = yes }
        effects = {
            nbv_open_button_click = { nbv_toggle = yes }
        }
    }
    nbv_main = {
        context_type = player_context
@@DIRTY@@        window_name = "nbv_window"
        visible = {
            has_country_flag = nbv_window_open
        }
        dynamic_lists = {
            nbv_rows_grid = {
                array = nbv_display_rows
                value = nbv_row_id
                index = nbv_row_index
                change_scope = no
                entry_container = "[NBVRowContainer]"
            }
        }
        properties = {
            nbv_tab_1 = { image = "[nbv_tab_1_sprite]" }
            nbv_tab_2 = { image = "[nbv_tab_2_sprite]" }
            nbv_tab_3 = { image = "[nbv_tab_3_sprite]" }
            nbv_tab_4 = { image = "[nbv_tab_4_sprite]" }
            nbv_tab_5 = { image = "[nbv_tab_5_sprite]" }
            nbv_tab_6 = { image = "[nbv_tab_6_sprite]" }
        }
        triggers = {
            nbv_calculator_visible = { nbv_prepare_view = yes }
@@CELL_VISIBILITY@@
            nbv_empty_state_visible = {
                check_variable = { nbv_high_count = 0 }
                check_variable = { nbv_low_count = 0 }
            }
        }
        effects = {
            nbv_close_button_click = { nbv_close = yes }
            nbv_filter_button_click = { nbv_toggle_zero_filter = yes }
            nbv_refresh_button_click = { nbv_refresh = yes }
            nbv_tab_1_click = { nbv_select_page_1 = yes }
            nbv_tab_2_click = { nbv_select_page_2 = yes }
            nbv_tab_3_click = { nbv_select_page_3 = yes }
            nbv_tab_4_click = { nbv_select_page_4 = yes }
            nbv_tab_5_click = { nbv_select_page_5 = yes }
            nbv_tab_6_click = { nbv_select_page_6 = yes }
        }
    }
}
"""

GUI_TEMPLATE = _GUI.replace(
    "@@UPDATE_POLICY@@", "# Manual snapshots: the GUI updates only on explicit UI actions, never time ticks."
).replace("@@DIRTY@@", "        dirty = nbv_view_revision\n")

_EFFECTS = r"""# National Buff Viewer. Stable IDs: metric-index.json; GUI order: display-layout.json.
# KR 1521695605: Mitteleuropa entry attachment, separate window and country flags.
# BUFF UI 3795966002: numbered metric lists and direct ROOT.modifier localization.
# TNO 3449417512: calculator_visible -> temp array -> dynamic_lists pattern.
# TNO reference: common/scripted_guis/TNO_Politics.txt:1025,1044;
# interface/TNO_SG_Politics_Misc.gui:73 (calculator icon before the list).
# This UI and its timing still require validation in the target engine version.
# State is per country. No gameplay modifiers are set, summed or cached.
# Page memory survives all close paths. It is country state, not a client setting.
# player_context rebinds flags/page/ROOT on tag change; an unopened country closes.
# There is no documented on_tag-change callback in the installed game.

nbv_refresh = {
    if = {
        limit = { nbv_valid_page = no }
        set_variable = { nbv_page = 1 }@@FIRST_PAGE_FILTER@@
    }
@@REFRESH_SETUP@@    nbv_rebuild_view = yes
}

@@CAPTURE_EFFECT@@nbv_rebuild_view = {
    nbv_rebuild_cached_lists = yes
@@REVISION@@}

nbv_open = {
    nbv_refresh = yes
    set_country_flag = nbv_window_open
}

nbv_close = {
    # The selected nbv_page already is the remembered page. Do not reset it.
    clr_country_flag = nbv_window_open
@@REVISION@@}

nbv_toggle = {
    if = {
        limit = { has_country_flag = nbv_window_open }
        nbv_close = yes
    }
    else = { nbv_open = yes }
}

nbv_toggle_zero_filter = {
    if = {
        limit = { has_country_flag = nbv_show_zero }
        clr_country_flag = nbv_show_zero
    }
    else = { set_country_flag = nbv_show_zero }
    nbv_rebuild_view = yes
}

nbv_select_page_1 = {
    set_variable = { nbv_page = 1 }
    nbv_rebuild_view = yes
}

nbv_select_page_2 = {
    set_variable = { nbv_page = 2 }
    nbv_rebuild_view = yes
}

nbv_select_page_3 = {
    set_variable = { nbv_page = 3 }
    nbv_rebuild_view = yes
}

nbv_select_page_4 = {
    set_variable = { nbv_page = 4 }
    nbv_rebuild_view = yes
}

nbv_select_page_5 = {
    set_variable = { nbv_page = 5 }
    nbv_rebuild_view = yes
}

nbv_select_page_6 = {
    set_variable = { nbv_page = 6 }
    nbv_rebuild_view = yes
}

# Persistent list membership is rebuilt from @@READ_MODE@@ on UI actions.
nbv_rebuild_cached_lists = {
    clear_array = nbv_high_entries_cache
    clear_array = nbv_low_entries_cache
@@GENERATED_ROWS@@}
"""

_CAPTURE_EFFECT = """# All pages share one capture. Navigation and filtering do not read live data.
nbv_capture_totals = {
    set_variable = { nbv_snapshot_leader = country_leader }
@@CAPTURE_TOTALS@@}

"""
EFFECTS_TEMPLATE = (_EFFECTS
    .replace("@@FIRST_PAGE_FILTER@@", "\n        set_country_flag = nbv_show_zero")
    .replace("@@REFRESH_SETUP@@", "    nbv_capture_totals = yes\n    nbv_capture_source_snapshot = yes\n")
    .replace("@@CAPTURE_EFFECT@@", _CAPTURE_EFFECT)
    .replace("@@REVISION@@", "    add_to_variable = { nbv_view_revision = 1 }\n")
    .replace("@@READ_MODE@@", "the captured totals"))
PLAYSET_EFFECTS_TEMPLATE = (_EFFECTS
    .replace("@@FIRST_PAGE_FILTER@@", "")
    .replace("@@REFRESH_SETUP@@", """    # A page or filter flag may already exist from the standalone viewer.
    if = {
        limit = { NOT = { has_country_flag = nbvt_filter_initialized } }
        @@FILTER_ACTION@@ = nbv_show_zero
        set_country_flag = nbvt_filter_initialized
    }
    nbvt_capture = yes
""")
    .replace("@@REVISION@@", "    add_to_variable = { nbv_view_revision = 1 }\n")
    .replace("@@READ_MODE@@", "the last manual capture"))

_TRIGGERS = r"""# National Buff Viewer. Stable IDs: metric-index.json; GUI order: display-layout.json.
# KR 1521695605: Mitteleuropa entry attachment, separate window and country flags.
# BUFF UI 3795966002: numbered metric lists and direct ROOT.modifier localization.
# TNO 3449417512: calculator_visible -> temp array -> dynamic_lists pattern.
# TNO reference: common/scripted_guis/TNO_Politics.txt:1025,1044;
# interface/TNO_SG_Politics_Misc.gui:73 (calculator icon before the list).
# This UI and its timing still require validation in the target engine version.
# State is per country. No gameplay modifiers are set, summed or cached.
# Prepare arrays in the first transparent calculator icon, before list controls.
@@LAYOUT_POLICY@@

nbv_valid_page = {
    OR = {
        check_variable = { nbv_page = 1 }
        check_variable = { nbv_page = 2 }
        check_variable = { nbv_page = 3 }
        check_variable = { nbv_page = 4 }
        check_variable = { nbv_page = 5 }
        check_variable = { nbv_page = 6 }
    }
}

nbv_prepare_view = {
@@COUNTS@@    nbv_prepare_layout = yes
    always = yes
}

# One flat list owns every row and section heading. No dynamic Y properties:
# those were evaluated before calculator temporaries and left two grids overlapping.
nbv_prepare_layout = {
    clear_temp_array = nbv_display_rows
@@DISPLAY_ROWS@@
    always = yes
}

@@CELL_RESOLVERS@@
"""


TRIGGERS_TEMPLATE = _TRIGGERS.replace(
    "@@LAYOUT_POLICY@@", """# Only copy the explicit UI-action cache; never read live gameplay values here.
# Pending read validations stay visible at zero. nbv_debug_filter_unverified
# is a developer-only country flag, never enabled by a normal button."""
).replace("@@COUNTS@@", """    clear_temp_array = nbv_high_entries
    clear_temp_array = nbv_low_entries
@@COPY_CACHED_ROWS@@    set_temp_variable = { nbv_high_count = nbv_high_entries^num }
    set_temp_variable = { nbv_low_count = nbv_low_entries^num }
""")
# Hover checks outlive the temporary row list. Keep the slot arrays persistent,
# but avoid copying the whole page into temporary arrays on every UI update.
PLAYSET_TRIGGERS_TEMPLATE = _TRIGGERS.replace(
    "@@LAYOUT_POLICY@@", "# Row counts and hover lookups refer to the same persistent slot arrays."
).replace("@@COUNTS@@", """    set_temp_variable = { nbv_high_count = nbv_high_entries_cache^num }
    set_temp_variable = { nbv_low_count = nbv_low_entries_cache^num }
""")


def build_rows(records, temporary, *, playset=False, sources=None):
    command = "add_to_temp_array" if temporary else "add_to_array"
    suffix = "" if temporary else "_cache"
    lines = []
    for page, category in enumerate(PAGES, 1):
        lines.append(f"    if = {{\n        limit = {{ check_variable = {{ nbv_page = {page} }} }}\n")
        for row in records:
            if row["category"] != category:
                continue
            ident, key, band = row["id"], row["key"], row["display_priority_band"]
            validated = bool(row.get("runtime_read_validated", False))
            # Only legacy snapshots exempt unverified rows from the zero filter.
            pending = "" if playset or validated else "NOT = { has_country_flag = nbv_debug_filter_unverified } "
            value = f"nbv_snapshot_total_{ident}"
            active = f"nbvt_active_{ident} = yes " if playset and sources.get(key) else ""
            guard = f"OR = {{ has_country_flag = nbv_show_zero {pending}NOT = {{ check_variable = {{ {value} = 0 }} }} {active}}}"
            lines.append(f"        # {ident}: {key}; {row['priority']}; runtime_read_validated={str(validated).lower()}\n")
            lines.append(f"        if = {{\n            limit = {{ {guard} }}\n            {command} = {{ nbv_{band}_entries{suffix} = {ident} }}\n        }}\n")
        lines.append("    }\n")
    return "".join(lines)


def load_records():
    from display_layout import load_display_records
    records = load_display_records()
    assert len({row["id"] for row in records}) == len(records), "Duplicate modifier IDs"
    assert len({row["key"] for row in records}) == len(records), "Duplicate modifier keys"
    assert all(re.fullmatch(r"[a-z0-9_]+", row["key"]) for row in records), "Unsafe or unexpected modifier key"
    assert all(row["category"] in PAGES for row in records), "Unknown category"
    assert all(row["display_priority_band"] in ("high", "low") for row in records), "Unknown priority band"
    return records


def playset_capture(records, sources):
    """Freeze all pages together. Reset absent entries and cache presence for filtering."""
    count = sum(len(group) for group in sources.values())
    commands = ["nbvt_capture = {", "    clear_array = nbvt_values",
                f"    resize_array = {{ array = nbvt_values size = {count+1} value = 0 }}"]
    triggers = []
    for row in records:
        ident, key = row["id"], row["key"]
        commands.append(f"    set_variable = {{ nbv_snapshot_total_{ident} = ROOT.modifier@{key} }}")
        group = sources.get(key, [])
        if not group:
            continue
        checks = []
        for source in group:
            slot = source["snapshot"]
            if source["source_type"] == "technology":
                commands.append(f"    if = {{ limit = {{ {source['activation']} }} set_variable = {{ {slot} = 1 }} }}")
            else:
                commands.append(f"    set_variable = {{ {slot} = ROOT.modifier@{source['mirror']} }}")
            checks.append(f"        NOT = {{ check_variable = {{ {slot} = 0 }} }}")
        commands += ["    if = { limit = { OR = {", *checks, "    } }",
                     f"        set_variable = {{ nbvt_has_{ident} = 1 }} }}",
                     f"    else = {{ set_variable = {{ nbvt_has_{ident} = 0 }} }}"]
        triggers.append(f"nbvt_active_{ident} = {{ check_variable = {{ nbvt_has_{ident} = 1 }} }}\n")
    return "\n".join(commands + ["}", "", ""]), "".join(triggers)


def outputs(records, *, playset=False, show_all=False, sources=None):
    """Both backends use the same refresh button and per-country view revision."""
    sources = sources or {}
    display_rows, resolvers, visibility, copy_rows = [], [], [], []
    for band, columns, marker in (("high", 3, 10000), ("low", 4, 20000)):
        maximum = max(sum(r['category'] == category and r['display_priority_band'] == band for r in records) for category in PAGES)
        for index in range(0 if playset else maximum):
            copy_rows.append(f"    if = {{ limit = {{ check_variable = {{ nbv_{band}_entries_cache^num > {index} }} }} add_to_temp_array = {{ nbv_{band}_entries = nbv_{band}_entries_cache^{index} }} }}\n")
        display_rows.append(f"    if = {{ limit = {{ check_variable = {{ nbv_{band}_count > 0 }} }} add_to_temp_array = {{ nbv_display_rows = {marker} }} }}")
        for start in range(0, maximum, columns):
            ident = start + 1 if band == 'high' else -(start + 1)
            display_rows.append(f"    if = {{ limit = {{ check_variable = {{ nbv_{band}_count > {start} }} }} add_to_temp_array = {{ nbv_display_rows = {ident} }} }}")
        for slot in range(1, columns + 1):
            condition = 'check_variable = { nbv_row_id > 0 } check_variable = { nbv_row_id < 10000 }' if band == 'high' else 'check_variable = { nbv_row_id < 0 }'
            negate = '\n        multiply_temp_variable = { nbv_lookup_index = -1 }' if band == 'low' else ''
            resolvers.append(f'''nbv_resolve_{band}_{slot} = {{
    set_temp_variable = {{ nbv_entry_id = 0 }}
    if = {{
        limit = {{ {condition} }}
        set_temp_variable = {{ nbv_lookup_index = nbv_row_id }}{negate}
        add_to_temp_variable = {{ nbv_lookup_index = {slot - 2} }}
        if = {{
            limit = {{ check_variable = {{ nbv_lookup_index < nbv_{band}_entries_cache^num }} }}
            set_temp_variable = {{ nbv_entry_id = nbv_{band}_entries_cache^nbv_lookup_index }}
        }}
    }}
    check_variable = {{ nbv_entry_id > 0 }}
}}
''')
            visibility.append(f"            nbv_{band}_cell_{slot}_visible = {{ nbv_resolve_{band}_{slot} = yes }}")
    if playset:
        capture, checks = playset_capture(records, sources)
        gui, triggers = GUI_TEMPLATE, PLAYSET_TRIGGERS_TEMPLATE + checks
        action = "set_country_flag" if show_all else "clr_country_flag"
        effects = PLAYSET_EFFECTS_TEMPLATE.replace("@@FILTER_ACTION@@", action).replace("@@CAPTURE_EFFECT@@", capture)
    else:
        registry = json.loads((ROOT / 'tools/data/metric-index.json').read_text(encoding='utf-8'))['records']
        capture_totals = ''.join(f"    set_variable = {{ nbv_snapshot_total_{row['id']} = ROOT.modifier@{row['key']} }}\n" for row in registry)
        gui, triggers = GUI_TEMPLATE, TRIGGERS_TEMPLATE
        effects = EFFECTS_TEMPLATE.replace('@@CAPTURE_TOTALS@@', capture_totals)
    return {
        "common/scripted_guis/nbv_scripted_gui.txt": gui.replace('@@CELL_VISIBILITY@@', '\n'.join(visibility)),
        "common/scripted_effects/nbv_effects.txt": effects.replace("@@GENERATED_ROWS@@", build_rows(records, False, playset=playset, sources=sources)),
        "common/scripted_triggers/nbv_triggers.txt": triggers.replace("@@COPY_CACHED_ROWS@@", ''.join(copy_rows)).replace('@@DISPLAY_ROWS@@', '\n'.join(display_rows)).replace('@@CELL_RESOLVERS@@', '\n'.join(resolvers)),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Verify generated files without writing them")
    args = parser.parse_args()
    stale = []
    records = load_records()
    for rel, text in outputs(records).items():
        path = ROOT / rel
        if args.check:
            if not path.exists() or path.read_bytes() != text.encode("utf-8"):
                stale.append(rel)
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("w", encoding="utf-8", newline="\n") as stream:
                stream.write(text)
            print(f"Wrote {rel}: {len(text.splitlines())} lines")
    if stale:
        raise SystemExit("Stale or missing backend output: " + ", ".join(stale))
    if args.check:
        high_count = sum(r['display_priority_band'] == 'high' for r in records)
        print(f"Backend outputs match display-layout.json and generator templates ({len(records)} displayed; {high_count} common / {len(records) - high_count} other).")


if __name__ == "__main__":
    main()
