"""Disposable KR, EaW and RT56 default-budget regression. Never starts HOI4.

python -B coverage_probe.py --mod kr [--out coverage-kr-2]
Run run.ps1 separately with the emitted profile, tag and marker, then add --check.
"""
from __future__ import annotations

import argparse
from decimal import Decimal
import json
from pathlib import Path
import re
import uuid

from check import plain, UNRESOLVED
from prepare import GAME, PATCH, parse_script
from soviet_probe import digest, put, read_json
import build_trace_patch as builder
from trace_playset import _descriptor


RUNS = Path(__file__).resolve().parent / "runs"
WORKSHOP = GAME.parents[1] / "workshop/content/394360"
ADDON = "mod/nbv_coverage_test.mod"
PHASES = ("before", "absent", "restored")
# Expected deltas are independent of the patch manifest, in thousandths.
# The first entries were previously missing. Keep the positive controls too.
CASES = {
    "kr": dict(id="1521695605", tag="GER", language="english", idea="GER_march_to_april",
               name="March Leads to April", values=dict(political_power_factor=-750, stability_weekly=-5)),
    "rt56": dict(id="2129897125", tag="GER", language="simp_chinese",
                 idea="r56_GER_economic_uncertainty", name="不稳定的经济",
                 values=dict(industrial_concern_cost_factor=250, fuel_gain_factor=-250,
                             faction_trade_opinion_factor=-250)),
    "eaw": dict(id="1826643372", tag="EQS", language="english", idea="harmonic_stagnation",
                name="Stagnation of Harmony", values=dict(war_support_factor=-150, consumer_goods_factor=700,
                                                         stability_factor=100, political_power_gain=-750,
                                                         research_speed_factor=-350)),
}


def run_path(mod, name=None):
    name = name or f"coverage-{mod}"
    if mod not in CASES or not re.fullmatch(rf"coverage-{mod}(?:-[a-zA-Z0-9_-]+)?", name):
        raise ValueError("Use a fresh coverage-<mod>[-suffix] inside trace-probe/runs")
    path = RUNS / name
    if path.resolve() != path:
        raise ValueError("Linked output path")
    return path


def _register(profile, registration, root):
    desc = root / "descriptor.mod"
    meta = _descriptor(desc)
    if ("archive" in meta or '"' in root.as_posix()
            or (registration != PATCH and (registration != f'mod/ugc_{root.name}.mod'
                                            or meta.get("remote_file_id", root.name) != root.name))):
        raise ValueError(f"Unexpected descriptor {desc}")
    # Some Workshop descriptors still contain their author's development path.
    text = desc.read_text(encoding="utf-8-sig").rstrip()
    if "path" in meta:
        text, replaced = re.subn(r'(?m)^[ \t]*path[ \t]*=[ \t]*"[^"\n]*"[ \t]*$', '', text)
        if replaced != 1:
            raise ValueError("Ambiguous descriptor path")
    if registration != PATCH and not meta.get("remote_file_id"):
        text += f'\nremote_file_id="{root.name}"'
    put(profile / registration, text + f'\npath="{root.as_posix()}"\n')


def build_patch(mod, out):
    case = CASES[mod]
    profile, addon = out / "profile", out / "addon"
    workshop = (WORKSHOP / case["id"]).resolve(strict=True)
    registration = f'mod/ugc_{case["id"]}.mod'
    out.mkdir(parents=True, exist_ok=True)
    if any(out.iterdir()):
        raise FileExistsError(out)
    _register(profile, registration, workshop)
    descriptor = 'name="NBV isolated coverage test"\nsupported_version="1.20.2.*"\n'
    put(addon / "descriptor.mod", descriptor)
    put(profile / ADDON, descriptor + f'path="{addon.as_posix()}"\n')
    playset = dict(enabled_mods=[registration, ADDON], disabled_dlcs=[])
    # No focus, country, key selection or budget override.
    report = builder.build(GAME, profile, playset, out / "patch")
    _register(profile, PATCH, out / "patch")
    playset["enabled_mods"].insert(1, PATCH)
    put(profile / "dlc_load.json", json.dumps(playset))
    put(profile / "settings.txt", f'language="l_{case["language"]}"\ngraphics={{ size={{ x=1280 y=720 }} '
        'min_gui={ x=1280 y=720 } gui_scale=1.000000 fullScreen=no borderless=no shadows=no '
        'multi_sampling=0 maxanisotropy=4 gamma=50.000000 vsync=yes }\nmaster_volume=0.000000\n'
        'autosave="NEVER"\nautosave_tocloud=no\nsave_career_to_cloud=no\nhints=no\n')
    return report


def bindings(case, report):
    if (report["keys"] or report["focus"] or report.get("country") or report["all_metrics"]
            or report["limit"] != builder.DEFAULT_LIMIT):
        raise ValueError("Expected an unprioritized, default-budget build")
    result = {}
    for key, amount in case["values"].items():
        row, = [r for r in report["rows"] if r["key"] == key and r["source_id"] == case["idea"]
                and r["source_type"] == "idea"]
        metric, = [m for m in report["metrics"] if m["key"] == key]
        if (row["workshop_id"] != case["id"] or Decimal(row["value"]) != Decimal(amount)/1000
                or not re.fullmatch(r"nbv_trace_[0-9a-f]{20}", row["mirror"])
                or not re.fullmatch(r"nbvt_values\^\d+", row["snapshot"])
                or not re.fullmatch(r"NBVTSource\d+", row["function"])
                or not re.fullmatch(r"NBVTMetric\d+", metric["tip"]) or type(metric["id"]) is not int):
            raise ValueError(f"Unexpected source {case['idea']} / {key}")
        result[key] = dict(mirror=row["mirror"], snapshot=row["snapshot"], function=row["function"],
                           tip=metric["tip"], ident=metric["id"])
    for field in ("mirror", "snapshot", "function", "tip", "ident"):
        if len({r[field] for r in result.values()}) != len(result):
            raise ValueError(f"Duplicate {field}")
    return result


def event_text(case, rows, marker):
    lines = ["add_namespace = nbx_coverage", "country_event = { id = nbx_coverage.1",
             " hidden = yes is_triggered_only = yes immediate = {"]
    for phase, action in zip(PHASES, ("", "remove_ideas", "add_ideas")):
        if action:
            lines.append(f'{action} = {case["idea"]}')
        lines.extend(["force_update_dynamic_modifier = yes", "nbv_refresh = yes",
                      "set_temp_variable = { nbx_cov_has = 0 }",
                      f'if = {{ limit = {{ has_idea = {case["idea"]} }} set_temp_variable = {{ nbx_cov_has = 1 }} }}',
                      f'log = "NBX_COV_FLAG {phase} [ROOT.GetTag] [?nbx_cov_has|0] END_FLAG"'])
        for key, row in rows.items():
            lines.append(f'log = "NBX_COV_TOTAL {phase} {key} [?ROOT.modifier@{key}|5] '
                         f'[?nbv_snapshot_total_{row["ident"]}|5] [{row["tip"]}] END_TOTAL"')
            lines.append(f'log = "NBX_COV_ROW {phase} {key} [?ROOT.modifier@{row["mirror"]}|5] '
                         f'[?{row["snapshot"]}|5] [{row["function"]}] END_ROW"')
    lines.extend([f'log = "{marker}"', "} }", ""])
    return "\n".join(lines)


def finish(mod, out, report):
    case = CASES[mod]
    rows = bindings(case, report)
    marker = "NBX_COVERAGE_DONE " + uuid.uuid4().hex
    event = event_text(case, rows, marker)
    startup = ("on_actions = { on_startup = { effect = { " + case["tag"]
               + " = { country_event = { id = nbx_coverage.1 } } } } }\n")
    for rel, text in (("events/nbx_coverage.txt", event), ("common/on_actions/zzz_nbx_coverage.txt", startup)):
        parse_script(text, rel)
        put(out / "addon" / rel, text)
    summary = dict(mod=mod, marker=marker, profile=str(out / "profile"), tag=case["tag"])
    meta = dict(summary, rows=rows, limit=report["limit"], schema=report["schema"],
                manifest_sha256=digest(out / "patch" / builder.MANIFEST))
    put(out / "coverage.json", json.dumps(meta, indent=2))
    return summary


_NUMBER = r"[+-]?\d+(?:\.\d+)?"


def _records(log, kind, required, failures):
    pattern = rf"NBX_COV_{kind} (\w+) (\w+) ({_NUMBER}) ({_NUMBER}) ((?:(?!NBX_COV_).)*?) END_{kind}"
    result = {}
    for phase, key, raw, saved, text in re.findall(pattern, log, re.S):
        pair = phase, key
        if pair not in required or pair in result:
            failures.append([phase, key, "unexpected_or_duplicate_" + kind])
        result[pair] = Decimal(raw), Decimal(saved), plain(text)
    for phase, key in sorted(required - result.keys()):
        failures.append([phase, key, "missing_" + kind])
    return result


def _displayed(text, key, label=""):
    # Political power is a flat daily amount. Every other sampled key is a ratio.
    pattern = (re.escape(label) + r"\s+" if label else r"(?<![\w.])") + rf"({_NUMBER})(%?)"
    found = re.search(pattern, text)
    percent = key != "political_power_gain"
    if not found or bool(found[2]) != percent:
        return None
    return Decimal(found[1]) / (100 if percent else 1)


def evaluate(mod, log, marker):
    case = CASES[mod]
    failures, observations = [], []
    if log.count(marker) != 1:
        failures.append(["completion_marker"])
    flags = re.findall(r"NBX_COV_FLAG (\w+) (\w+) (\d+) END_FLAG", log)
    if flags != [(p, case["tag"], "0" if p == "absent" else "1") for p in PHASES]:
        failures.append(["idea_state", flags])
    required = {(p, k) for k in case["values"] for p in PHASES}
    tables = _records(log, "TOTAL", required, failures)
    sources = _records(log, "ROW", required, failures)
    name = case["name"]
    for key, amount in case["values"].items():
        for phase in PHASES:
            if (phase, key) not in tables or (phase, key) not in sources:
                continue
            total, snapshot, tip = tables[phase, key]
            mirror, saved, source = sources[phase, key]
            active = phase != "absent"
            expected = Decimal(amount if active else 0) / 1000
            observations.append(dict(phase=phase, key=key, total=str(total), snapshot=str(snapshot),
                                     mirror=str(mirror), saved=str(saved), expected=str(expected),
                                     source=source, tip=tip))
            if ("absent", key) in tables and total != tables["absent", key][0] + expected:
                failures.append([phase, key, "total_delta"])
            if mirror != expected or saved != expected:
                failures.append([phase, key, "contribution"])
            shown = _displayed(tip, key)
            tolerance = Decimal("0.01" if key == "political_power_gain" else "0.0001")
            if snapshot != total or shown is None or abs(shown - total) >= tolerance:
                failures.append([phase, key, "displayed_total"])
            for kind, text in (("source", source), ("tooltip", tip)):
                if (UNRESOLVED.search(text) or text.count(name) != int(active)
                        or (active and _displayed(text, key, name) != expected)
                        or (not active and kind == "source" and text)):
                    failures.append([phase, key, kind])
    return observations, failures


def check(mod, out):
    profile = out / "profile"
    meta = read_json(out / "coverage.json")
    runner = read_json(profile / "result.json")
    log = (profile / "logs/game.log").read_text(encoding="utf-8-sig", errors="replace")
    observations, failures = evaluate(mod, log, meta["marker"])
    manifest = out / "patch" / builder.MANIFEST
    expected = [f'mod/ugc_{CASES[mod]["id"]}.mod', PATCH, ADDON]
    if (meta["mod"] != mod or meta["tag"] != CASES[mod]["tag"]
            or digest(manifest) != meta["manifest_sha256"]
            or read_json(profile / "dlc_load.json")["enabled_mods"] != expected
            or (out / "addon/events/nbx_coverage.txt").read_text(encoding="utf-8")
            != event_text(CASES[mod], meta["rows"], meta["marker"])):
        failures.append(["profile_or_patch_changed"])
    if (not runner.get("completed") or not runner.get("marker_seen")
            or runner.get("marker") != meta["marker"] or runner.get("tag") != meta["tag"]
            or Path(runner["profile"]).resolve() != profile):
        failures.append(["runner", runner.get("failure")])
    result = dict(mod=mod, passed=not failures, failures=failures, observations=observations)
    output = out / "checks.json"
    text = json.dumps(result, indent=2, ensure_ascii=False)
    if not output.exists():
        put(output, text)
    elif output.read_text(encoding="utf-8") != text:
        raise ValueError("Existing checks differ. Keep the old evidence and prepare a fresh run.")
    return dict(passed=not failures, failures=failures, mod=mod, observations=len(observations))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mod", required=True, choices=CASES)
    parser.add_argument("--out", help="Run directory name inside trace-probe/runs")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    out = run_path(args.mod, args.out)
    if args.check:
        result = check(args.mod, out)
    else:
        result = finish(args.mod, out, build_patch(args.mod, out))
    print(json.dumps(result, ensure_ascii=False))
    return int(result.get("passed") is False)


if __name__ == "__main__":
    raise SystemExit(main())
