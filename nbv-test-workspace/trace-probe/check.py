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


def check_status(log, failures):
    observations = []
    for driver, up, down in (("stability", .1, -.2), ("war_support", .3, -.5)):
        baseline = None
        for phase in ("initial", "low", "high"):
            matches = re.findall(rf"NBV_STATUS {driver} {phase} input=([-+.\d]+) total=([-+.\d]+) "
                                 r"good=([-+.\d]+) bad=([-+.\d]+) (.*?) END_STATUS", log, re.S)
            if len(matches) != 1:
                failures.append([driver, phase, "missing_or_duplicate_status"])
                continue
            value, total, good, bad = map(float, matches[0][:4])
            tip = plain(matches[0][-1])
            expected = (max(0, value * 2 - 1) * up, max(0, 1 - value * 2) * down)
            if baseline is None:
                baseline = total - sum(expected)
            if (max(abs(good - expected[0]), abs(bad - expected[1]),
                    abs(total - baseline - sum(expected))) > .00005 or
                    (phase == "high" and value <= .5) or (phase == "low" and value >= .5)):
                failures.append([driver, phase, "status_scaling", good, bad, total])
            if ("国家状态" not in tip or UNRESOLVED.search(tip)
                    or not any(abs(float(n) / 100 - sum(expected)) < .00011 for n in NUMBER.findall(tip))):
                failures.append([driver, phase, "status_text", tip])
            observations.append(dict(driver=driver, phase=phase, input=value, total=total,
                                     good=good, bad=bad, tip=tip))
    return observations


def check_filters(log, failures):
    observations = []
    for phase, visible, expected in (("offset", 1, Decimal(0)), ("inactive", 0, Decimal(0)),
                                     ("unknown", 1, Decimal("0.04"))):
        found = re.findall(rf"NBV_FILTER {phase} visible=(\d+) total=([-+.\d]+) (.*?) END_FILTER", log, re.S)
        if len(found) != 1:
            failures.append([phase, "missing_or_duplicate_filter"])
            continue
        shown, total, raw = found[0]
        tip = plain(raw)
        if (int(shown) != visible or Decimal(total) != expected or percent(tip) != expected
                or UNRESOLVED.search(tip) or ("合计为零" in tip) != (phase == "offset")
                or ("暂未找到生效来源" in tip) != (phase == "unknown")):
            failures.append([phase, "filter_or_tip", shown, total, tip])
        for label, value in (("Trace law", "+12.30%"), ("Trace policy", "-12.30%")):
            if tip.count(label) != int(phase == "offset") or (phase == "offset" and label + " " + value not in tip):
                failures.append([phase, "filter_source", label, tip])
        observations.append(dict(phase=phase, visible=int(shown), total=total, tip=tip))
    return observations


def check_manual(log, failures):
    observations = []
    for phase, actual, cached, expected in (
        ("open", ".123", ".123", "Trace law"),
        ("hold", ".31", ".123", "Trace law"),
        ("refresh", ".31", ".31", "Trace policy"),
        ("removed", "0", ".31", "Trace policy"),
        ("reopen", "0", "0", None),
    ):
        found = re.findall(rf"NBV_MANUAL {phase} actual=([-+.\d]+) (.*?) END_MANUAL", log, re.S)
        if len(found) != 1:
            failures.append([phase, "missing_or_duplicate_manual"])
            continue
        raw, text = found[0]
        tip = plain(text)
        if (Decimal(raw) != Decimal(actual) or percent(tip) != Decimal(cached) or UNRESOLVED.search(tip)
                or any(tip.count(label) != int(label == expected) for label in set(LABELS))
                or (expected and percent(tip.split(expected, 1)[1]) != Decimal(cached))):
            failures.append([phase, "manual_snapshot", raw, tip])
        observations.append(dict(phase=phase, actual=raw, tip=tip))
    return observations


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
    status = check_status(log, failures) if meta.get("status") else []
    filters = check_filters(log, failures) if meta.get("filters") else []
    manual = check_manual(log, failures) if meta.get("manual") else []
    extra = []
    if meta.get("extra"):
        import extra_sources
        extra = extra_sources.check(log, failures)
    return dict(run_id=meta["run_id"], baseline=baseline, observed=observed, status=status,
                filters=filters, manual=manual, extra=extra,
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
