"""Prepare or check one disposable 1936 SOV run. Never launch the game.

Use --out soviet-current for the vanilla overlay or --out soviet-workshop
--workshop for the installed 0.1.18 viewer. Run run.ps1 with -Tag SOV and
the reported marker, then invoke this script with the same --out and --check.
"""
from __future__ import annotations

import argparse
from decimal import Decimal
import hashlib
import json
import mmap
from pathlib import Path
import re
import uuid

from check import UNRESOLVED, plain, percent
from prepare import parse_script

RUNS = Path(__file__).resolve().parent / "runs"
PATCH = RUNS / "audit-vanilla-current/patch"
WORKSHOP = Path("E:/Steam/steamapps/workshop/content/394360/3826858105")
PLAN = "SOV_second_five_year_plan_dynamic_modifier"
DRIVER = "SOV_fyp_production_speed_industrial_complex_factor"
FIRMS = ("SOV_gosproyektstroy_1", "SOV_gosproyektstroy_2_usa", "SOV_gosproyektstroy_3_usa_civ")
METRICS = {104: "production_speed_industrial_complex_factor", 101: "production_factory_max_efficiency_factor",
           95: "consumer_goods_factor", 100: "production_factory_efficiency_gain_factor"}
# Contributions are in thousandths. Company upgrades replace the previous
# idea; counting all three would inflate a stat even though their names match.
PLAN_VALUES = {104: 50, 101: 50, 95: 100, 100: -150}
COMPANY = {0: {}, 1: {104: 50}, 2: {104: 50, 101: 100}, 3: {104: 100, 101: 100, 95: -150}}
SLOTS = {(0, key): PLAN for key in PLAN_VALUES}
SLOTS.update({(stage, key): source for stage, source in enumerate(FIRMS, 1) for key in COMPANY[stage]})
DONE = "NBX_SOV_DONE"
NOTICE = "变量值，结算前可能不同"


def _upgrade(stage):
    # Same flags and swap as the USA/civil branches of common/decisions/SOV.txt.
    return (f"set_country_flag = {{ flag = SOV_gosproyektstroy_level_{stage}_flag value = 1 }} "
            f"swap_ideas = {{ remove_idea = {FIRMS[stage - 2]} add_idea = {FIRMS[stage - 1]} }}")


# phase -> applied plan input (None if absent), active company and test action.
# The pending phase intentionally omits force_update_dynamic_modifier.
STEPS = {
    "initial": (50, 0, ""),
    "pending": (50, 0, f"set_variable = {{ {DRIVER} = 0.12 }}"),
    "applied": (120, 0, ""),
    "removed": (None, 0, f"remove_dynamic_modifier = {{ modifier = {PLAN} }}"),
    "restored": (120, 0, f"add_dynamic_modifier = {{ modifier = {PLAN} }}"),
    "hired": (50, 1, f"set_variable = {{ {DRIVER} = 0.05 }} add_ideas = {FIRMS[0]}"),
    "experts": (50, 2, _upgrade(2)),
    "civil": (50, 3, _upgrade(3)),
    "dismissed": (50, 0, f"remove_ideas = {FIRMS[2]} clr_country_flag = SOV_gosproyektstroy_level_2_flag "
                         "clr_country_flag = SOV_gosproyektstroy_level_3_flag"),
}


def read_json(path):
    return json.loads(path.read_bytes())


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def put(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as stream:
        stream.write(text.encode("utf-8"))


def bindings(report):
    if report["inputs"]["mods"]:
        raise ValueError("Expected a vanilla-only overlay")
    result = {}
    for (stage, ident), source in SLOTS.items():
        row, = [r for r in report["rows"] if r["source_id"] == source and r["key"] == METRICS[ident]]
        if (row["source_type"] != ("idea" if stage else "dynamic")
                or not re.fullmatch(r"nbv_trace_[a-f0-9]{20}", row["mirror"])
                or not re.fullmatch(r"nbvt_values\^\d+", row["snapshot"])
                or not re.fullmatch(r"NBVTSource\d+", row["function"])):
            raise ValueError(f"Unexpected binding for {source} / {ident}")
        result[f"{stage}_{ident}"] = {k: row[k] for k in ("mirror", "snapshot", "function")}
    for key in ("mirror", "snapshot", "function"):
        if len({row[key] for row in result.values()}) != len(result):
            raise ValueError(f"Duplicate {key}")
    return result


def workshop_bindings(script):
    # Read the installed assignments. 0.1.18 has no has_idea check for these
    # companies. Their actual visibility is checked from the full UI tooltip.
    if any(re.search(rf"\bhas_idea\s*=\s*{name}\b", script) for name in FIRMS):
        raise ValueError("The installed company's bindings have changed. Recheck this viewer.")
    result = {}
    for ident, key in METRICS.items():
        index, = re.findall(rf"has_dynamic_modifier\s*=\s*{PLAN}\b[^\n]*\n\s*set_variable\s*=\s*"
                            rf"\{{\s*nbv_snapshot_source_values\^(\d+)\s*=\s*ROOT\.SOV_fyp_{key}\s*\}}", script)
        result[f"0_{ident}"] = dict(snapshot=f"nbv_snapshot_source_values^{index}",
                                    function=f"NBVSnapshotSource{index}")
    return result


def event_text(rows, marker):
    script = ["add_namespace = nbx_sov", "country_event = { id = nbx_sov.1 hidden = yes",
              " is_triggered_only = yes immediate = {"]
    for phase, (_, _, action) in STEPS.items():
        if action:
            script.append(action)
        if phase != "pending":
            script.append("force_update_dynamic_modifier = yes")
        script.append("nbv_refresh = yes")
        flags = [f"has_dynamic_modifier = {PLAN}"] + [f"has_idea = {name}" for name in FIRMS]
        for i, condition in enumerate(flags):
            script.extend([f"set_temp_variable = {{ nbx_sov_flag_{i} = 0 }}",
                           f"if = {{ limit = {{ {condition} }} set_temp_variable = {{ nbx_sov_flag_{i} = 1 }} }}"])
        bits = "".join(f"[?nbx_sov_flag_{i}|0]" for i in range(4))
        script.append(f'log = "NBX_SOV_FLAGS {phase} {bits} [?ROOT.{DRIVER}|5] END_FLAGS"')
        for ident, key in METRICS.items():
            script.append(f'log = "NBX_SOV_TABLE {phase} {ident} [?ROOT.modifier@{key}|5] '
                          f'[?nbv_snapshot_total_{ident}|5] [NBXSovTable{ident}] END_TABLE"')
        for slot, row in rows.items():
            raw = f'[?ROOT.modifier@{row["mirror"]}|5]' if "mirror" in row else "none"
            script.append(f'log = "NBX_SOV_SOURCE {phase} {slot} {raw} [?{row["snapshot"]}|5] '
                          f'[{row["function"]}] END_SOURCE"')
    script.extend([f'log = "{marker}"', "} }", ""])
    return "\n".join(script)


def standalone_bindings(path):
    # The merged viewer manifest is hundreds of MB. Read just the vanilla
    # records for our four source IDs rather than materialising the whole tree.
    result = {}
    wanted = {(name, key): f"{stage}_{key}" for (stage, key), name in SLOTS.items()}
    with path.open("rb") as stream, mmap.mmap(stream.fileno(), 0, access=mmap.ACCESS_READ) as mapping:
        for source in (PLAN, *FIRMS):
            needle = f'"source_id": "{source}"'.encode()
            pos = mapping.find(needle)
            while pos >= 0:
                start = mapping.rfind(b"\n    {", 0, pos)
                end = mapping.find(b"\n    }", pos)
                if start < 0 or end < 0:
                    raise ValueError("Expected an indented viewer manifest")
                record = json.loads(mapping[start:end + 6])
                slot = wanted.get((source, record["metric_id"]))
                if slot and record["profile"] == "vanilla":
                    index = record["index"]
                    if (slot in result or not isinstance(index, int) or record["key"] != METRICS[record["metric_id"]]
                            or record["snapshot_variable"] != f"nbv_snapshot_source_values^{index}"
                            or record["snapshot_function"] != f"NBVSnapshotSource{index}"
                            or (source in FIRMS and record["activation_script"] != f"has_idea = {source}")):
                        raise ValueError(f"Invalid standalone source for {slot}")
                    result[slot] = dict(snapshot=record["snapshot_variable"], function=record["snapshot_function"])
                pos = mapping.find(needle, pos + len(needle))
    if set(result) != set(wanted.values()):
        raise ValueError(f"Missing standalone bindings: {set(wanted.values()) - set(result)}")
    return result


def prepare(out, patch=None, workshop=False, standalone=None):
    profile, addon = out / "profile", out / "addon"
    viewer = (WORKSHOP if workshop else standalone or patch or PATCH).resolve(strict=True)
    descriptor = (viewer / "descriptor.mod").read_text(encoding="utf-8-sig").strip()
    if re.search(r'(?m)^\s*(path|archive)\s*=', descriptor) or '"' in viewer.as_posix():
        raise ValueError("Unexpected viewer descriptor")
    if workshop:
        if not re.search(r'(?m)^version\s*=\s*"0\.1\.18"', descriptor):
            raise ValueError("Expected Workshop version 0.1.18")
        origin = viewer / "common/scripted_effects/nbv_source_snapshot_effects.txt"
        rows = workshop_bindings(origin.read_text(encoding="utf-8-sig"))
        registration = "mod/ugc_3826858105.mod"
    elif standalone:
        if "remote_file_id" in descriptor:
            raise ValueError("Use a local copy without Workshop ID")
        origin = viewer.parent / "tools/data/source-display-manifest.json"
        rows = standalone_bindings(origin)
        registration = "mod/nbx_sov_fixed.mod"
    else:
        origin = viewer / "nbv-trace-manifest.json"
        rows = bindings(read_json(origin))
        registration = "mod/nbv_trace_patch.mod"
    marker = DONE + " " + uuid.uuid4().hex
    enabled = [registration, "mod/nbx_sov.mod"]
    scripts = {
        "common/on_actions/zzz_nbx_sov.txt": "on_actions = { on_startup = { effect = { "
                                             "SOV = { country_event = { id = nbx_sov.1 } } } } }\n",
        "common/scripted_localisation/nbx_sov.txt": "".join(
            f"defined_text = {{ name = NBXSovTable{i} text = {{ localization_key = nbv_row_tooltip_{i} }} }}\n"
            for i in METRICS),
        "events/nbx_sov.txt": event_text(rows, marker),
    }
    for path, text in scripts.items():
        parse_script(text, path)
    out.mkdir(exist_ok=False)
    for path, text in scripts.items():
        put(addon / path, text)
    desc = 'name="NBV isolated Soviet test"\nsupported_version="1.20.2.*"\n'
    put(addon / "descriptor.mod", desc)
    put(profile / enabled[0], descriptor + f'\npath="{viewer.as_posix()}"\n')
    put(profile / enabled[1], desc + f'path="{addon.as_posix()}"\n')
    put(profile / "dlc_load.json", json.dumps(dict(enabled_mods=enabled, disabled_dlcs=[])))
    put(profile / "settings.txt", 'language="l_simp_chinese"\ngraphics={ size={ x=1280 y=720 } '
        'min_gui={ x=1280 y=720 } gui_scale=1.000000 fullScreen=no borderless=no shadows=no '
        'multi_sampling=0 maxanisotropy=4 gamma=50.000000 vsync=yes }\nmaster_volume=0.000000\n'
        'autosave="NEVER"\nautosave_tocloud=no\nsave_career_to_cloud=no\nhints=no\n')
    meta = dict(marker=marker, tag="SOV", profile=str(profile), workshop=workshop, standalone=bool(standalone),
                enabled_mods=enabled,
                origin=str(origin), origin_sha256=digest(origin), rows=rows)
    put(out / "soviet.json", json.dumps(meta, indent=2))
    return {k: meta[k] for k in ("marker", "profile", "tag", "workshop")}


def run_path(arg):
    path = (RUNS / arg).resolve()
    if path.parent != RUNS.resolve() or not re.fullmatch(r"soviet-[A-Za-z0-9_-]+", path.name):
        raise ValueError("Use a fresh soviet-* directory inside trace-probe/runs")
    return path


def contribution(phase, stage, ident):
    plan, hired, _ = STEPS[phase]
    if stage:
        n = COMPANY[stage].get(ident, 0) if stage == hired else 0
    elif plan is None:
        n = 0
    else:
        n = plan if ident == 104 else PLAN_VALUES[ident]
    return Decimal(n) / 1000


def _records(content, kind, keys, failures):
    number = r"[+-]?\d+(?:\.\d+)?"
    pattern = rf"NBX_SOV_{kind} (\w+) (\w+) ({number}|none) ({number}) (.*?) END_{kind}"
    data = {}
    for phase, key, raw, snapshot, body in re.findall(pattern, content, re.S):
        pair = (phase, key)
        if pair in data:
            failures.append([kind, phase, key, "duplicate"])
        data[pair] = dict(raw=raw, snapshot=snapshot, text=plain(body))
    if list(data) != [(phase, str(k)) for phase in STEPS for k in keys]:
        failures.append([kind, "missing_unexpected_or_misordered", len(data)])
    return data


def check_log(log, meta):
    """Keep native action failures separate from missing or inaccurate UI rows."""
    failures, gaps, observed, unsettled = [], [], [], []
    standalone = meta.get("standalone", False)
    if re.findall(rf"{DONE} \w+", log) != [meta["marker"]]:
        failures.append(["wrong_or_missing_completion_marker"])
    flags = re.findall(r"NBX_SOV_FLAGS (\w+) ([01]{4}) ([-+]?\d+(?:\.\d+)?) END_FLAGS", log)
    if [p for p, _, _ in flags] != list(STEPS):
        failures.append(["missing_or_misordered_flags"])
    presence = {p: (bits, value) for p, bits, value in flags}
    tables = _records(log, "TABLE", METRICS, failures)
    sources = _records(log, "SOURCE", meta["rows"], failures)
    for phase, (applied, hired, _) in STEPS.items():
        flags, value = presence.get(phase, ("", "0"))
        want = str(int(applied is not None)) + "".join(str(int(i == hired)) for i in range(1, 4))
        driver = Decimal(".12" if phase in ("pending", "applied", "removed", "restored") else ".05")
        if flags != want or Decimal(value) != driver:
            failures.append([phase, "native_activation", flags, value, want, str(driver)])
        sample = dict(phase=phase, flags=flags, input=value, tables={}, sources={})
        for ident in METRICS:
            key = str(ident)
            row, initial = tables.get((phase, key)), tables.get(("initial", key))
            if not row or not initial or "none" in (row["raw"], initial["raw"]):
                failures.append([phase, ident, "missing_total"])
                continue
            sample["tables"][key] = row
            native = Decimal(row["raw"])
            plan = contribution(phase, 0, ident)
            company = contribution(phase, hired, ident) if hired else Decimal(0)
            expected = Decimal(initial["raw"]) + plan + company - contribution("initial", 0, ident)
            if native != expected:
                failures.append([phase, ident, "native_total", str(native), str(expected)])
            text = row["text"]
            if Decimal(row["snapshot"]) != native or percent(text) != native or UNRESOLVED.search(text):
                gaps.append([phase, ident, "displayed_total", str(native), str(percent(text))])
            if standalone and plan:
                if not re.search(r"五年计划\s*[-+.\d]+%\s*（" + NOTICE + "）", text):
                    gaps.append([phase, ident, "missing_table_input_notice"])
                if phase == "pending" and ident == 104:
                    unsettled.append(dict(phase=phase, metric=ident, applied=str(plan), input=str(driver), text=text))
                    plan = driver
            for label, amount in (("五年计划", plan), ("国家建筑设计局", company)):
                # The first percent in the tooltip is the total. Read each named
                # source independently and reject stale or duplicated upgrades.
                amounts = re.findall(re.escape(label) + r"\s*([+-]?\d+(?:\.\d+)?)\s*%", text)
                actual = [Decimal(v) / 100 for v in amounts]
                if text.count(label) != int(bool(amount)) or actual != ([amount] if amount else []):
                    gaps.append([phase, ident, "tooltip_source", label, str(amount), amounts])
        for slot in meta["rows"]:
            row = sources.get((phase, slot))
            if not row:
                continue
            sample["sources"][slot] = row
            stage, ident = map(int, slot.split("_"))
            expected = contribution(phase, stage, ident)
            if not meta["workshop"] and not standalone and (
                    row["raw"] == "none" or Decimal(row["raw"]) != expected):
                gaps.append([phase, slot, "live_mirror", row["raw"], str(expected)])
            label = "国家建筑设计局" if stage else "五年计划"
            text = row["text"]
            if standalone:
                if (NOTICE in text) != (stage == 0 and expected != 0):
                    gaps.append([phase, slot, "incorrect_source_input_notice"])
                if phase == "pending" and slot == "0_104":
                    expected = driver
            if (Decimal(row["snapshot"]) != expected or UNRESOLVED.search(text)
                    or (expected and (label not in text or percent(text) != expected))
                    or (not expected and text)):
                gaps.append([phase, slot, "snapshot_source", row["snapshot"], str(expected), text])
        observed.append(sample)
    result = dict(workshop=meta["workshop"], native_failures=failures, display_gaps=gaps,
                  tables=len(tables), sources=len(sources), observed=observed)
    if standalone:
        result["labelled_unsettled_inputs"] = unsettled
    return result


def analyse(out):
    meta = read_json(out / "soviet.json")
    logs = out / "profile/logs"
    result = check_log((logs / "game.log").read_text(encoding="utf8", errors="replace"), meta)
    if digest(Path(meta["origin"])) != meta["origin_sha256"]:
        result["native_failures"].append(["changed_viewer_source"])
    errors = logs / "error.log"
    lines = errors.read_text(encoding="utf8", errors="replace").splitlines() if errors.exists() else []
    related = [s for s in lines if re.search(r"nbx_sov|NBXSov|nbv_|nbvt_|NBVTSource|NBVSnapshot", s, re.I)]
    result.update(error_log_present=errors.exists(), error_log_lines=len(lines), related_errors=related)
    result["passed"] = not (result["native_failures"] or result["display_gaps"] or related)
    return result


def compare(current, workshop):
    if current["workshop"] or not workshop["workshop"]:
        raise ValueError("Compare a current probe against a separate --workshop run")
    mismatches = []
    if len(current["observed"]) != len(STEPS) or len(workshop["observed"]) != len(STEPS):
        raise ValueError("Both observations must include every phase")
    for left, right in zip(current["observed"], workshop["observed"]):
        for ident in map(str, METRICS):
            a = left["tables"].get(ident, {}).get("raw")
            b = right["tables"].get(ident, {}).get("raw")
            if not a or a != b:
                mismatches.append([left["phase"], ident, a, b])
    return dict(total_pairs=len(STEPS) * len(METRICS), mismatches=mismatches,
                native_failures=workshop["native_failures"], workshop_display_gaps=workshop["display_gaps"],
                workshop_related_errors=workshop.get("related_errors", []))


def check_run(out, other=None):
    result = analyse(out)
    if other is not None:
        pair = compare(result, analyse(other))
        result["comparison"] = pair
        if pair["mismatches"] or pair["native_failures"] or pair["workshop_related_errors"]:
            result["passed"] = False
    target = out / ("soviet-comparison.json" if other else "soviet-checks.json")
    text = json.dumps(result, indent=2, ensure_ascii=False) + "\n"
    if not target.exists() or target.read_text(encoding="utf8") != text:
        put(target, text)
    print(json.dumps({k: v for k, v in result.items() if k != "observed"}, ensure_ascii=False))
    return int(not result["passed"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=run_path)
    options = parser.add_mutually_exclusive_group()
    options.add_argument("--workshop", action="store_true")
    options.add_argument("--patch", type=Path)
    options.add_argument("--standalone", type=Path, help="Isolated rebuilt viewer with sibling tools/data")
    options.add_argument("--check", action="store_true")
    parser.add_argument("--compare", type=run_path, help="Compare against a completed Workshop probe")
    args = parser.parse_args()
    if args.check:
        return check_run(args.out, args.compare)
    if args.compare:
        parser.error("--compare needs --check")
    print(json.dumps(prepare(args.out, args.patch, args.workshop, args.standalone)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
