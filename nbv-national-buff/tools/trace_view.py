"""Display playset-specific totals and sources from the last explicit capture."""
from collections import defaultdict
from decimal import Decimal
import json
from pathlib import Path
import re

import build_backend
from build_mod import viewer_strings
from display_names import metric_display_name

ROOT = Path(__file__).resolve().parents[1]
LANGS = ("simp_chinese", "english")
SOURCE_LABEL = {
    "simp_chinese": dict(law="法律", trait="特质", decision="决议", dynamic="动态修正", idea="", status="国家状态",
                         power_balance="权力平衡", technology="科技", building="建筑", faction_manifest="阵营目标"),
    "english": dict(law="Law", trait="Trait", decision="Decision", dynamic="Dynamic modifier", idea="", status="Country status",
                    power_balance="Power balance", technology="Technology", building="Building", faction_manifest="Faction manifest"),
}
STATUS_ZH = {
    "stability_good_modifier": "高稳定度", "stability_bad_modifier": "低稳定度",
    "war_support_good_modifier": "高战争支持度", "war_support_bad_modifier": "低战争支持度",
    "war_support_during_war": "战时战争支持度", "country_is_at_war": "战争状态",
    "country_is_at_peace": "和平状态", "attache_sent": "派遣军事顾问",
    "pride_of_the_fleet_country": "舰队荣耀", "pride_of_the_fleet_sunk_temporary": "舰队荣耀沉没",
    "created_intelligence_agency": "已建立情报机构",
}


def source_names(rows, labels, lang):
    """Only qualify names that collide across different playset layers on the same metric."""
    names, layers = {}, defaultdict(set)
    for row in rows:
        token = row["name_loc_key"]
        name = labels[lang].get(token)
        if (lang == "simp_chinese" and row["source_type"] == "status"
                and not re.search(r"[\u3400-\u9fff]", name or "")):
            name = STATUS_ZH.get(row["source_id"].lower()) or name
        name = name or labels["english"].get(token) or row["source_id"]
        kind = SOURCE_LABEL[lang]["law" if row.get("law") else row["source_type"]]
        if kind:
            name = kind + " · " + name
        names[row["mirror"]] = name
        layers[name].add(row["layer"])
    for row in rows:
        name = names[row["mirror"]]
        if len(layers[name]) <= 1:
            continue
        # Descriptor names are arbitrary user-provided text. Do not allow
        # localisation tokens, quotes, controls, or very long labels here.
        owner = row["owner"].strip()
        if row["layer"] == 0:
            owner = "原版" if lang == "simp_chinese" else "Base game"
        elif not re.fullmatch(r"[\w .()·+&-]{1,24}", owner):
            wid = str(row.get("workshop_id"))
            owner = "#" + wid if re.fullmatch(r"[0-9]+", wid) else f"Mod {row['layer']}"
        names[row["mirror"]] = name + " · " + owner
    return names

# The engine can supply multiple categories, including generic 'country'.
# Prefer an unambiguous specific category, then a recognisable token in the key.
CATEGORY_PAGE = {
    "politics": "政治", "autonomy": "政治", "government_in_exile": "政治",
    "war_production": "工业", "industry": "工业", "army": "陆军",
    "naval": "海军", "navy": "海军", "air": "空军", "intelligence_agency": "情报",
}
KEY_HINTS = {
    "情报": {"intel", "intelligence", "espionage", "spy", "operative", "encryption", "decryption"},
    "海军": {"naval", "navy", "fleet", "submarine"},
    "空军": {"air", "aircraft", "aviation", "airforce"},
    "陆军": {"army", "land", "infantry", "division", "cavalry"},
    "工业": {"industry", "industrial", "construction", "factory", "factories", "production", "gdp", "economy"},
}


def extra_page(metric):
    if not metric["custom"]:
        return metric["category"], "registry"
    pages = {CATEGORY_PAGE[c.lower()] for c in metric["categories"] if c.lower() in CATEGORY_PAGE}
    if len(pages) == 1:
        return pages.pop(), "category"
    words = set(metric["key"].lower().split("_"))
    for page, tokens in KEY_HINTS.items():
        if words & tokens:
            return page, "key"
    return "政治", "fallback"


def viewer_layout(base, registry, metrics):
    """Keep the original 528 row IDs, page assignments, bands and ordering intact."""
    fields = ("id", "key", "name", "category", "priority", "display_priority_band",
              "grid_columns", "runtime_read_validated")
    records = [dict({k: r[k] for k in fields}, fmt=registry[r["key"]]["fmt"],
                    placement="layout") for r in base]
    present = {r["key"] for r in records}
    next_id = max(r["id"] for r in registry.values() if not r["custom"]) + 1
    # Extensions go last in the secondary section of their own page. Never use
    # the count of selected mirrors as a proxy for importance.
    for m in sorted(metrics, key=lambda m: m["key"]):
        if m["key"] in present:
            continue
        page, placement = extra_page(m)
        records.append(dict(id=m.get("id", next_id), key=m["key"], name=m["name"], fmt=m["fmt"],
                            category=page, priority="P2", display_priority_band="low", grid_columns=4,
                            runtime_read_validated=False, placement=placement))
        if m["custom"]:
            next_id += 1
    records.sort(key=lambda r: build_backend.PAGES.index(r["category"]))
    return records


def window(layout, *, show_all=False, sources=None):
    """Bundle the original geometry, sprites and slot dispatch, without its old snapshots."""
    files = ["interface/nbv.gui", "interface/nbv.gfx", "interface/nbv_modifier_icons.gfx",
             "common/scripted_localisation/nbv_scripted_localisation.txt"]
    files.extend(path.relative_to(ROOT).as_posix()
                 for path in sorted((ROOT / "gfx/nbv_modifier_icons").glob("*.dds")))
    payload = {rel: (ROOT / rel).read_bytes() for rel in files}
    payload.update({rel: text.encode("utf8") for rel, text in
                    build_backend.outputs(layout, playset=True, show_all=show_all, sources=sources).items()})
    return payload


def row_labels(locale, layout, labels):
    icons = json.loads((ROOT / "tools/data/modifier-icon-bindings.json").read_text(encoding="utf8"))
    icons = {r["key"]: r["icon_token"] for r in icons["records"]}
    catalog = ROOT.parent / "hoi4-modding-guide/vanilla-modifier-catalog/data/catalog.json"
    english = {r["key"]: r.get("name_en") for r in json.loads(catalog.read_text(encoding="utf8"))["records"]} if catalog.exists() else {}
    for row in layout:
        key, ident = row["key"], row["id"]
        for lang, strings in locale.items():
            if key == "unit_artillery_brigade_design_cost_factor":
                name = row["name"] if lang == "simp_chinese" else "Artillery Unit Design Cost"
            elif key == "naval_morale_factor":
                name = "海军组织度恢复速率系数" if lang == "simp_chinese" else "Naval Organization Regain Factor"
            elif key == "experience_gain_air":
                name = "每日空军经验" if lang == "simp_chinese" else "Daily Air Experience"
            elif key in icons:
                name = metric_display_name(row, lang, english.get(key) if lang == "english" else None)
                name = "£" + icons[key] + " " + name
            else:
                name = labels[lang].get(key) or labels["english"].get(key) or key.replace("_", " ").capitalize()
            strings[f"nbv_row_name_{ident}"] = name
            # Compact cell values use the same units, colours and precision as the original UI.
            value = f"[?nbv_snapshot_total_{ident}|{row['fmt']}]"
            strings[f"nbv_row_value_{ident}"] = value
            note = "此项尚未接入来源明细" if lang == LANGS[0] else "Source details unavailable for this modifier"
            strings[f"nbv_row_tooltip_{ident}"] = f"§Y{name}§!  {value}\\n§g{note}§!"


def technology_value(literal, fmt):
    """Render a fixed direct effect, retaining the unit and enough decimal places."""
    value = Decimal(literal)
    if "%" in fmt and "%%" not in fmt:
        value *= 100
    precision = max(int(re.search(r"\d+$", fmt)[0]), min(8, -value.normalize().as_tuple().exponent))
    number = f"{value:+.{precision}f}" + ("%" if "%" in fmt else "")
    color = "Y" if fmt.startswith("Y") else ("G" if (value > 0) == fmt.startswith("+") else "R")
    return "§" + color + number + "§!"


def render_view(rows, metrics, labels, layout, *, show_all=False):
    sources = defaultdict(list)
    for index, row in enumerate(rows, 1):
        row["snapshot"] = f"nbvt_values^{index}"
        sources[row["key"]].append(row)
    payload = window(layout, show_all=show_all, sources=sources)
    script, definitions = [], []
    locale = dict(zip(LANGS, viewer_strings()))
    locale["simp_chinese"].update(nbv_filter_all="全部词条", nbv_filter_active="仅看生效")
    locale["english"].update(nbv_filter_active="Active only")
    locale["simp_chinese"].update(
        nbvt_no_match="\\n§Y合计有值，暂未找到生效来源。§!",
        nbvt_zero_total="\\n§Y合计为零，仍有来源生效。§!")
    locale["english"].update(
        nbvt_no_match="\\n§YNonzero total. No active source identified.§!",
        nbvt_zero_total="\\n§YZero total with active sources.§!")
    row_labels(locale, layout, labels)
    ids = {r["key"]: r["id"] for r in layout}

    def branch(fn, alternatives, fallback="nbv_empty_text"):
        script.append("defined_text = {\n    name = " + fn)
        for test, key in alternatives:
            script.append("    text = { trigger = { " + test + " } localization_key = " + key + " }")
        script.append("    text = { localization_key = " + fallback + " }\n}\n")

    def shared(name, text):
        for strings in locale.values():
            strings[name] = text

    next_source = 0
    for i, m in enumerate(metrics):
        key = m["key"]
        m.update(tip=f"NBVTMetric{i}", count=len(sources[key]))
        fmt = re.sub(r"\d+$", lambda match: str(max(int(match[0]), 2)), m["fmt"])
        ident = ids[key]
        total = f"[?nbv_snapshot_total_{ident}|{fmt}]"
        m["id"] = ident
        for lang in LANGS:
            base = m["name"] if lang == LANGS[0] else key.replace("_", " ").capitalize()
            locale[lang][f"nbvt_name_{i}"] = labels[lang].get(key) or base
        leaves = []
        titles = {lang: source_names(sources[key], labels, lang) for lang in LANGS}
        for row in sources[key]:
            mirror = row["mirror"]
            fn = "NBVTSource" + str(next_source)
            next_source += 1
            row.update(function=fn)
            unit = "percentage_in_hundred" if "%%" in fmt else "percentage" if "%" in fmt else "number"
            rowfmt = re.sub(r"\d+$", lambda v: str(max(int(v[0]), 3)), fmt) if "%" not in fmt or "%%" in fmt else fmt
            technology = row["source_type"] == "technology"
            slot = row["snapshot"]
            condition = f"NOT = {{ check_variable = {{ {slot} = 0 }} }}"
            if technology:
                amount = technology_value(row["value"], rowfmt)
            else:
                definitions.append(mirror + " = { color_type = neutral value_type = " + unit +
                                   " precision = 3 category = country }")
                variable = f"nbvt_amount_{next_source}"
                condition += f" set_temp_variable = {{ {variable} = {slot} }}"
                amount = f"[?{variable}|{rowfmt}]"
            for lang in LANGS:
                name = titles[lang][mirror]
                # Dynamic variable references cannot be put in hidden_modifier.
                # Identify the copy wherever the engine also lists it natively.
                label = "仅统计，不叠加" if lang == LANGS[0] else "Tracking only, not added"
                if not technology:
                    locale[lang][mirror] = label + " · " + locale[lang][f"nbvt_name_{i}"]
                locale[lang][mirror+"_line"] = "\\n" + name + " " + amount
            branch(fn, [(condition, mirror+"_line")])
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
        # A coverage ratio is about the scanner, never a guarantee that the
        # engine's total is explained by the visible contributions.
        state = f"NBVTState{i}"
        zero = f"check_variable = {{ nbv_snapshot_total_{ident} = 0 }}"
        branch(state, [
            (f"NOT = {{ {zero} }} nbvt_active_{ident} = no", "nbvt_no_match"),
            (f"{zero} nbvt_active_{ident} = yes", "nbvt_zero_total"),
        ])
        for lang in LANGS:
            coverage = f"{m['count']} / {m['candidates']}"
            msg = (f"已接入 {coverage} 条可识别来源，可能还有其他影响"
                   if lang == LANGS[0] else f"Tracking {coverage} candidates. Other effects may apply.")
            name = locale[lang][f"nbv_row_name_{ident}"]
            locale[lang][f"nbv_row_tooltip_{ident}"] = (
                f"§Y{name}§!   {total}\\n§g{msg}§![{state}]" + "".join(leaves))
        branch(m["tip"], [], f"nbv_row_tooltip_{ident}")
    for lang, strings in locale.items():
        text = f"l_{lang}:\n" + "".join(' ' + k + ':0 "' + v.replace('"', '\\"') + '"\n' for k, v in strings.items())
        payload[f"localisation/{lang}/nbvt_trace_l_{lang}.yml"] = text.encode("utf-8-sig")
    payload["common/modifier_definitions/nbvt_trace.txt"] = ("\n".join(definitions)+"\n").encode()
    tokens = {r["source_id"] if r["source_type"] == "technology" else r["mirror"] for r in rows}
    tokens.update(r["key"] for r in layout)
    payload["common/synchronized_dynamic_tokens/nbvt_trace.txt"] = ("\n".join(sorted(tokens)) + "\n").encode()
    payload["common/scripted_localisation/nbvt_trace.txt"] = ("\n".join(script)+"\n").encode()
    return payload
