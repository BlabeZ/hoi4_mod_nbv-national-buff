"""Read snapshot probe evidence; report assertions, expanded UI and frozen text."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re

BASE = Path(__file__).resolve().parent


def expanded(value):
    return bool(value.strip()) and not re.search(r"nbv_(?:row|source|snapshot)_|\[NBV|\[\?|Unlocalized|\$[^$\r\n]+\$|\bNBV(?:Snapshot|Source|High|Low|Row)\w*\b", value)


def plain(value):
    return " ".join(re.sub(r"[§\x11].", "", value).replace("\\n", "\n").split())


def analyze(prepared_path):
    prepared = json.loads(prepared_path.read_text(encoding="utf-8-sig"))
    profile = Path(prepared["profile"])
    log_path = profile / "logs/game.log"
    content = log_path.read_text(encoding="utf-8-sig", errors="replace")
    checks = []
    def check(name, passed, **details):
        checks.append(dict(check=name, passed=bool(passed), **details))
    run_id = prepared["run_id"]
    sync_complete = f"NBV_SNAPSHOT_SYNC_END run={run_id}" in content
    timed_complete = f"NBV_SNAPSHOT_END run={run_id}" in content
    check("Synchronous acceptance completed", sync_complete)
    check("Unpaused observation completed", timed_complete)
    assertions = re.findall(r"NBV_SNAPSHOT_ASSERT (\w+) (PASS|FAIL)", content)
    actual = Counter(name for name, status in assertions)
    expected = Counter(prepared["expected_assertions"])
    failures = [name for name, status in assertions if status == "FAIL"]
    check("Every planned engine assertion ran exactly once and passed", actual == expected and not failures,
          count=len(assertions), expected=sum(expected.values()), failures=failures,
          missing=list((expected - actual).elements()), unexpected=list((actual - expected).elements()))
    cells = re.findall(r"NBV_SNAPSHOT_CELL page=(\d+) expected=(\d+) resolved=(\d+) name=(.*?) value=(.*?) END_NBV_SNAPSHOT_CELL", content)
    tips = re.findall(r"NBV_SNAPSHOT_CELL_TOOLTIP page=(\d+) metric=(\d+) text=(.*?) END_NBV_SNAPSHOT_CELL_TOOLTIP", content, re.S)
    ids = Counter(prepared["expected_cell_ids"])
    check("All displayed cell IDs, names and values expand", len(cells) == prepared["expected_cells"]
          and Counter(int(c[1]) for c in cells) == ids and all(c[1] == c[2] and expanded(c[3]) and expanded(c[4]) for c in cells), count=len(cells))
    check("All displayed source tooltips expand", len(tips) == prepared["expected_cells"]
          and Counter(int(t[1]) for t in tips) == ids and all(expanded(t[2]) for t in tips), count=len(tips))
    source_rows = re.findall(r"NBV_SNAPSHOT_SOURCE phase=(\w+) case=(\w+) value=([\d.+-]+) text=(.*?) END_NBV_SNAPSHOT_SOURCE", content, re.S)
    sources = {(phase, case): (float(value), text) for phase, case, value, text in source_rows}
    full_rows = re.findall(r"NBV_SNAPSHOT_TOOLTIP phase=(\w+) text=(.*?) END_NBV_SNAPSHOT_TOOLTIP", content, re.S)
    full = dict(full_rows)
    expectations = {"initial": (.15, .07), "stale": (.15, .07), "after_navigation": (.15, .07),
                    "refreshed": (0, .19), "zero_before_refresh": (0, .19), "zero_refreshed": (0, 0),
                    "removed_refreshed": (0, 0), "reopened": (.15, .07),
                    "unpaused_1h": (.15, .07), "unpaused_25h": (.15, .07), "unpaused_49h": (.15, .07)}
    lifecycle = []
    for phase, values in expectations.items():
        for case, expected_value in zip(("idea", "dynamic"), values):
            item = sources.get((phase, case))
            value, leaf = item if item else (None, "")
            tooltip = full.get(phase, "")
            leaf_plain = plain(leaf)
            percentages = re.findall(r"([+-][\d.]+)%", leaf_plain)
            numeric_ok = value is not None and abs(value - expected_value) < .00001
            if expected_value:
                display_ok = expanded(leaf) and len(percentages) == 1 and abs(float(percentages[0]) / 100 - expected_value) < .00001 and plain(tooltip).count(leaf_plain) == 1
            else:
                display_ok = not leaf_plain
            detail = dict(phase=phase, case=case, expected=expected_value, actual=value, source=leaf_plain)
            lifecycle.append(detail)
            check(f"Snapshot source and tooltip {phase}/{case}", numeric_ok and display_ok and expanded(tooltip), **detail)
    for phase in ("stale", "after_navigation"):
        check(f"Complete tooltip frozen through {phase}", bool(full.get("initial")) and full.get("initial") == full.get(phase))
    check("Manual refresh updates complete tooltip", bool(full.get("refreshed")) and full.get("refreshed") != full.get("initial"))
    for phase in ("unpaused_1h", "unpaused_25h", "unpaused_49h"):
        check(f"Complete tooltip frozen while time runs: {phase}", bool(full.get("reopened")) and full.get("reopened") == full.get(phase))
    check("Zeroing without refresh preserves tooltip", bool(full.get("refreshed")) and full.get("refreshed") == full.get("zero_before_refresh"))
    errors_path = profile / "logs/error.log"
    errors = errors_path.read_text(encoding="utf-8-sig", errors="replace") if errors_path.exists() else ""
    relevant = [line for line in errors.splitlines() if re.search(r"nbv_|NBV", line)]
    check("No NBV production/probe engine errors", not relevant, errors=relevant[:30], count=len(relevant))
    runtime = Path(prepared["mod_root"])
    mismatches = [name for name, digest in prepared["frozen_runtime_sha256"].items()
                  if not (runtime / name).is_file() or hashlib.sha256((runtime / name).read_bytes()).hexdigest() != digest]
    check("Frozen runtime still matches prepared build", not mismatches, mismatches=mismatches)
    return dict(run_id=run_id, prepared=str(prepared_path), profile=str(profile),
                sync_complete=sync_complete, timed_complete=timed_complete,
                all_checks_passed=all(c["passed"] for c in checks), checks=checks,
                lifecycle=lifecycle, log_sha256=hashlib.sha256(log_path.read_bytes()).hexdigest(),
                limitations="Scripted correctness and dirty-revision observation; UI visibility, foreground state and smoothness require the separately recorded interactive observation.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prepared", type=Path, default=BASE / "manual-snapshot/prepared.json")
    args = parser.parse_args()
    print(json.dumps(analyze(args.prepared), ensure_ascii=False, indent=2))
