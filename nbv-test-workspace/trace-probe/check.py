"""Verify one isolated HOI4 trace log, optionally against an unpatched control."""
from __future__ import annotations

import argparse
from collections import defaultdict
from decimal import Decimal
import json
from pathlib import Path
import re


# Independent expectations in thousandths. The two identical stability totals
# at 'both' and 'equal' must have different contributors. At 'pending' the
# variable has changed but the engine has not applied the new value yet.
STATES = {
    #           input  law  law2 trait dyn dyn2
    "base":     (0,     0,   0,   0,   0,   0),
    "law":      (0,   170, 123,   0,   0,   0),
    "minister": (0,   170, 123,  30,   0,   0),
    "both":     (70,  170, 123,  30,  70,  70),
    "equal":    (240,   0,   0,  30, 240, 240),
    "pending":  (310,   0,   0,  30, 240, 240),
    "applied":  (310,   0,   0,  30, 310, 310),
    "dismiss":  (310,   0,   0,   0, 310, 310),
    "end":      (310,   0,   0,   0,   0,   0),
}
INDICES = {"stability_factor": (0, 2, 3), "nbx_prosperity": (1, 4)}
LABELS = ("Trace law", "Trace law", "Trace trait", "Trace policy", "Trace policy")
NUMBER = re.compile(r"([+-]?\d+(?:\.\d+)?)\s*%")
UNRESOLVED = re.compile(r"\$[^$\n]+\$|\[\?|\[NBV|nbv_trace_|nbvt_|\bNBVT(?:Source|Metric)\w*|Unlocalized", re.I)


def plain(raw):
    return " ".join(re.sub(r"[§\x11].", "", raw).replace("\\n", " ").split())


def percent(text):
    match = NUMBER.search(text)
    return Decimal(match[1]) / 100 if match else None


def read_values(log, failures):
    records = {}
    for phase, fields in re.findall(r"NBV_TRACE_VALUES (\w+) ([^\n]*?) END_VALUES", log):
        if phase in records:
            failures.append([phase, "duplicate_values"])
        pairs = re.findall(r"(\w+)=([+-]?\d+(?:\.\d+)?)(?=\s|$)", fields)
        records[phase] = {k: Decimal(value) for k, value in pairs}
        if len(records[phase]) != len(fields.split()):
            failures.append([phase, "invalid_or_duplicate_field", fields])
    if list(records) != list(STATES):
        failures.append(["phase_order", list(records)])
    return records


def read_texts(log, kind, failures):
    # Tooltips containing newlines can span multiple raw log lines.
    matches = defaultdict(list)
    pattern = rf"NBV_TRACE_{kind} (\w+) (\w+) (.*?) END_{kind}"
    for phase, key, raw in re.findall(pattern, log, re.S):
        matches[phase, key].append(plain(raw))
    result = {}
    for pair, texts in matches.items():
        if len(texts) != 1 or UNRESOLVED.search(texts[0]):
            failures.append([*pair, "invalid_" + kind, texts])
        result[pair] = texts[0]
    return result


def check_log(log, meta):
    failures, observed = [], []
    baseline = meta["baseline"]
    if re.findall(r"NBV_TRACE_PROBE_DONE run=(\w+)", log) != [meta["run_id"]]:
        failures.append(["completion_marker_missing_duplicate_or_wrong_run"])
    values = read_values(log, failures)
    lines = read_texts(log, "LINE", failures)
    tips = read_texts(log, "TIP", failures)
    expected_lines = set() if baseline else {(p, f"m{i}") for p in STATES for i in range(5)}
    expected_tips = set() if baseline else {(p, k) for p in STATES for k in INDICES}
    for name, actual, expected in (("lines", lines, expected_lines), ("tips", tips, expected_tips)):
        if set(actual) != expected:
            failures.append([name + "_missing_or_unexpected", sorted(expected ^ set(actual))])
    compared = 0
    for phase, series in STATES.items():
        row = values.get(phase, {})
        value, *parts = [Decimal(n) / 1000 for n in series]
        expected = {"input": value}
        for key, indices in INDICES.items():
            initial = values.get("base", {}).get(key, Decimal(0))
            expected[key] = initial + sum(parts[i] for i in indices)
        if not baseline:
            expected.update({f"m{i}": part for i, part in enumerate(parts)})
        for key, target in expected.items():
            compared += 1
            if row.get(key) != target:
                failures.append([phase, key, str(target), str(row.get(key))])
        if set(row) - set(expected):
            failures.append([phase, "extra_fields", sorted(set(row) - set(expected))])
        expanded, tooltips = {}, {}
        if not baseline:
            for i, part in enumerate(parts):
                line = lines.get((phase, f"m{i}"), "")
                expanded[f"m{i}"] = line
                if (part and (LABELS[i] not in line or percent(line) != part)) or (not part and line):
                    failures.append([phase, "line", f"m{i}", LABELS[i], str(part), line])
            for key, indices in INDICES.items():
                tip = tips.get((phase, key), "")
                tooltips[key] = tip
                if not tip or percent(tip) != expected[key]:
                    failures.append([phase, "incorrect_tooltip_total", key, tip])
                active = {LABELS[i]: expanded[f"m{i}"] for i in indices if parts[i]}
                for label in sorted(set(LABELS)):
                    if tip.count(label) != int(label in active) or (label in active and active[label] not in tip):
                        failures.append([phase, "tooltip_source", key, label, tip])
        observed.append(dict(state=phase, values={k: str(v) for k, v in row.items()},
                             lines=expanded, tooltips=tooltips))
    return dict(run_id=meta["run_id"], baseline=baseline, observed=observed,
                numeric_checks=compared, source_lines=len(lines), tooltips=len(tips), failures=failures)


def check_run(out):
    meta = json.loads((out / "prepared.json").read_text(encoding="utf-8"))
    logs = out / "profile/logs"
    game = logs / "game.log"
    result = check_log(game.read_text(encoding="utf-8", errors="replace") if game.is_file() else "", meta)
    errors = logs / "error.log"
    entries = errors.read_text(encoding="utf-8", errors="replace").splitlines() if errors.is_file() else []
    related = [line for line in entries if re.search(r"nbv[_ -]?trace|nbvt_|NBVT(?:Source|Metric)|nbx_", line, re.I)]
    result.update(error_log_present=errors.is_file(), error_log_lines=len(entries), trace_errors=related)
    if related:
        result["failures"].append(["errors_related_to_probe", len(related)])
    return meta, result


def compare_control(meta, result, control):
    other, baseline = check_run(control)
    if (not other["baseline"] or meta["baseline"] or baseline["failures"]
            or meta["disabled_dlcs"] != other["disabled_dlcs"]
            or meta["enabled_mods"] != [*other["enabled_mods"], "mod/nbv_trace_patch.mod"]):
        result["failures"].append(["invalid_control_or_mod_order"])
        return
    result.update(control_run_id=other["run_id"], control_comparisons=0)
    for actual, reference in zip(result["observed"], baseline["observed"]):
        for key in INDICES:
            result["control_comparisons"] += 1
            if actual["values"].get(key) != reference["values"][key]:
                result["failures"].append([actual["state"], "control_mismatch", key])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--compare-baseline", type=Path)
    args = parser.parse_args()
    meta, result = check_run(args.out)
    if args.compare_baseline:
        compare_control(meta, result, args.compare_baseline)
    result["passed"] = not result["failures"]
    (args.out / "checks.json").write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n",
                                         encoding="utf-8")
    print(json.dumps({k: v for k, v in result.items() if k not in {"observed", "trace_errors"}}))
    return int(not result["passed"])


if __name__ == "__main__":
    raise SystemExit(main())
