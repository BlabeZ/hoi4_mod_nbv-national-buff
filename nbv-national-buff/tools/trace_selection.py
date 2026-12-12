"""Pick useful metrics before budgeting their sources. Never prune a contribution by size."""
from collections import Counter, defaultdict, deque
import json
import math
from pathlib import Path


RULES = Path(__file__).resolve().parent / "data/trace-selection.json"


def read_rules(path=RULES):
    rules = json.loads(path.read_text(encoding="utf-8-sig"))
    counts = {"other_min_sources", "custom_min_sources"}
    lists = {"always_include", "always_exclude"}
    if not isinstance(rules, dict) or set(rules) != counts | lists | {"min_percentage_points"}:
        raise ValueError("trace-selection.json 筛选字段不完整或包含未知项。")
    for key in counts:
        if type(rules[key]) is not int or rules[key] < 1:
            raise ValueError(f"{key} 需要正整数。")
    for key in lists:
        if not isinstance(rules[key], list) or not all(isinstance(v, str) and v for v in rules[key]):
            raise ValueError(f"{key} 需要修正键列表。")
    if set(rules["always_exclude"]) & set(rules["always_include"]):
        raise ValueError("同一修正不能同时固定和隐藏。")
    floor = rules["min_percentage_points"]
    if type(floor) not in (int, float) or not math.isfinite(floor) or floor < 0:
        raise ValueError("min_percentage_points 需要非负数字。")
    return rules


def tiny_percent(rows, fmt, floor):
    # A percentage_in_hundred is already expressed in percentage points.
    # Unknown variables and numbers with other units cannot safely be compared.
    if "%" not in fmt or not floor:
        return False
    factor = 1 if "%%" in fmt else 100
    try:
        return all(abs(float(row["value"])) * factor < floor for row in rows)
    except ValueError:
        return False


def choose_metrics(base, registry, candidates, rules, keys=(), focus=(), all_metrics=False):
    """Use distinct safe source definitions as evidence, not runtime activation counts."""
    by_key = defaultdict(list)
    for row in candidates:
        by_key[row["key"]].append(row)
    common = {r["key"] for r in base if r["display_priority_band"] == "high"}
    base_keys = {r["key"] for r in base}
    explicit = set(keys)
    pins = set(rules["always_include"])
    muted = set(rules["always_exclude"])
    keep, dropped = {}, {}
    for key in sorted(base_keys | by_key.keys() | explicit | (pins & registry.keys())):
        rows = by_key.get(key, [])
        item = registry[key]
        if all_metrics:
            reason = "all"
        elif key in explicit:
            reason = "requested"
        elif key in muted:
            dropped[key] = "excluded"
            continue
        elif key in pins:
            reason = "pinned"
        elif key in common:
            reason = "common"
        elif not rows:
            dropped[key] = "no_direct_source"
            continue
        elif focus and any(r["source_id"].lower().startswith(focus) for r in rows):
            reason = "focus"
        elif tiny_percent(rows, item["fmt"], rules["min_percentage_points"]):
            dropped[key] = "small_percent"
            continue
        elif any(r.get("law") for r in rows):
            reason = "law"
        elif item["custom"] and any(r["source_type"] == "dynamic" for r in rows):
            reason = "custom_dynamic"
        elif len(rows) >= rules["custom_min_sources" if item["custom"] else "other_min_sources"]:
            reason = "recurring"
        else:
            dropped[key] = "rare"
            continue
        keep[key] = reason
    return dict(included=keep, omitted=dropped, reasons=dict(Counter(dropped.values())),
                rules=rules, unknown_preferences=sorted((pins | muted) - registry.keys()))


def allocate(rows, limit, focus, reasons):
    """Preserve focused rows, then allocate whole metric groups whenever possible.

    Reserve a representative per kind, then prioritise reusable sources such
    as laws, traits and dynamic policies. Fill remaining slots by metric.
    """
    if len(rows) <= limit:
        return rows
    by_key = defaultdict(list)
    for row in rows:
        by_key[row["key"]].append(row)

    def rank(row):
        return (not row.get("law"), not row["new_file"], -row["layer"],
                row["file"], row["line"], row["mirror"])

    chosen = {}
    def take(row):
        if len(chosen) < limit:
            chosen[row["mirror"]] = row

    if focus:
        for row in sorted((r for r in rows if r["source_id"].lower().startswith(focus)), key=rank):
            take(row)
    weights = {"requested": 0, "pinned": 0, "focus": 0, "common": 1, "law": 1, "custom_dynamic": 1}
    order = sorted(by_key, key=lambda key: (weights.get(reasons[key], 2), len(by_key[key]), key))
    shared = defaultdict(deque)
    for key in order:
        reps = set()
        by_key[key].sort(key=rank)
        for row in by_key[key]:
            group = "law" if row.get("law") else row["source_type"]
            if group not in reps:
                take(row)
                reps.add(group)
            if group in ("law", "trait", "dynamic", "status"):
                shared[key].append(row)
    # Do not let the first modifier with thousands of traits exhaust the cap.
    while shared and len(chosen) < limit:
        for key in list(shared):
            take(shared[key].popleft())
            if not shared[key]:
                del shared[key]
    for key in order:
        for row in by_key[key]:
            take(row)
        if len(chosen) == limit:
            break
    return list(chosen.values())
