"""Read-only acceptance for generic snapshot runs; print a JSON evidence report."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re


def expanded(value):
    return bool(value.strip()) and not re.search(r"nbv_(?:row|source|snapshot|generic)_|\[NBV|\[\?|Unlocalized|\$[^$\r\n]+\$|\bNBV(?:Generic|Snapshot|Source|High|Low|Row)\w*\b", value)


def decode(value):
    return value.decode("utf-8-sig", errors="replace")


def plain(value):
    return " ".join(re.sub(r"[§\x11].", "", decode(value)).replace("\\n", "\n").split())


def analyze(prepared_path):
    prepared = json.loads(prepared_path.read_text(encoding="utf-8-sig"))
    profile = Path(prepared["profile"])
    path = profile / "logs/game.log"
    raw = path.read_bytes()
    content = decode(raw)
    checks = []
    def check(name, passed, **details):
        checks.append(dict(check=name, passed=bool(passed), **details))
    run_id, dataset = prepared["run_id"], prepared["dataset"]
    begins = re.findall(r"NBV_GENERIC_BEGIN run=(\w+) dataset=(\w+) country=([A-Z]{3})", content)
    ends = re.findall(r"NBV_GENERIC_END run=(\w+) dataset=(\w+)", content)
    check("Expected run completed in GER", begins == [(run_id, dataset, "GER")] and ends == [(run_id, dataset)], begins=begins, ends=ends)
    assertions = re.findall(r"NBV_GENERIC_ASSERT (\w+) (PASS|FAIL)", content)
    actual = Counter(name for name, status in assertions)
    expected = Counter(prepared["expected_assertions"])
    failures = [name for name, status in assertions if status == "FAIL"]
    check("Every aggregate engine assertion ran once and passed", actual == expected and not failures,
          count=len(assertions), expected=sum(expected.values()), failures=failures,
          missing=list((expected - actual).elements()), unexpected=list((actual - expected).elements()))
    # Compare original byte strings, before replacement decoding can collapse
    # distinct non-UTF-8 names into the same replacement character.
    pair_rows = re.findall(rb"NBV_GENERIC_PAIR metric=(\d+) kind=(live|snapshot) text=(.*?) END_NBV_GENERIC_PAIR", raw, re.S)
    pair_counts = Counter((int(metric), kind.decode("ascii")) for metric, kind, text in pair_rows)
    expected_pairs = Counter((ident, kind) for ident in prepared["expected_metric_ids"] for kind in ("live", "snapshot"))
    pairs = {(int(metric), kind.decode("ascii")): text for metric, kind, text in pair_rows}
    check("Every registered metric has exactly one live/snapshot tooltip pair", pair_counts == expected_pairs,
          metric_count=prepared["metric_count"], actual_tooltips=len(pair_rows), expected_tooltips=2 * prepared["metric_count"],
          missing=[list(item) for item in (expected_pairs - pair_counts).elements()],
          unexpected=[list(item) for item in (pair_counts - expected_pairs).elements()])
    mismatch_ids = []
    mismatch_samples = []
    unexpanded = []
    for ident in prepared["expected_metric_ids"]:
        live, snapshot = pairs.get((ident, "live")), pairs.get((ident, "snapshot"))
        if live is None or snapshot is None or live != snapshot:
            mismatch_ids.append(ident)
            if len(mismatch_samples) < 30:
                mismatch_samples.append(dict(metric_id=ident, live=decode(live or b""), snapshot=decode(snapshot or b"")))
        for kind, value in (("live", live), ("snapshot", snapshot)):
            if value is None or not expanded(decode(value)):
                unexpanded.append(dict(metric_id=ident, kind=kind))
    check("All complete live/snapshot tooltip strings are byte-for-byte equal", not mismatch_ids,
          equal_count=prepared["metric_count"] - len(mismatch_ids), mismatch_ids=mismatch_ids, samples=mismatch_samples)
    check("All live and snapshot tooltips fully expand", not unexpanded, failures=unexpanded)
    cells = re.findall(r"NBV_GENERIC_CELL page=(\d+) expected=(\d+) resolved=(\d+) name=(.*?) value=(.*?) END_NBV_GENERIC_CELL", content)
    tips = re.findall(r"NBV_GENERIC_CELL_TOOLTIP page=(\d+) metric=(\d+) text=(.*?) END_NBV_GENERIC_CELL_TOOLTIP", content, re.S)
    expected_ids = Counter(prepared["expected_cell_ids"])
    cell_failures = [dict(page=p, expected=e, resolved=r, name=n, value=v) for p, e, r, n, v in cells
                     if e != r or not expanded(n) or not expanded(v)]
    check("All displayed cell IDs, names and values expand", len(cells) == prepared["expected_cells"]
          and Counter(int(c[1]) for c in cells) == expected_ids and not cell_failures, count=len(cells), failures=cell_failures[:30])
    check("All displayed tooltips expand", len(tips) == prepared["expected_cells"]
          and Counter(int(t[1]) for t in tips) == expected_ids and all(expanded(t[2]) for t in tips), count=len(tips))
    page_counts = Counter(int(c[0]) for c in cells)
    expected_pages = {p["page"]: p["high"] + p["low"] for p in prepared["pages"]}
    check("All six page populations match the frozen layout", dict(page_counts) == expected_pages,
          actual=dict(page_counts), expected=expected_pages)
    metric_failures = re.findall(r"NBV_GENERIC_(?:METRIC|CELL|PAGE)_FAIL[^\r\n]*", content)
    check("No detailed metric/cell/page assertion failures", not metric_failures, failures=metric_failures[:30])
    foreign_rows = re.findall(rb"NBV_KX_FOREIGN profile=(\w+) kind=(live|snapshot) text=(.*?) END_NBV_KX_FOREIGN", raw, re.S)
    expected_foreign = Counter((r["profile"], kind) for r in prepared.get("foreign", []) for kind in ("live", "snapshot"))
    actual_foreign = Counter((p.decode("ascii"), k.decode("ascii")) for p, k, text in foreign_rows)
    check("Inactive source families stay empty in both live and snapshot views",
          actual_foreign == expected_foreign and all(not text.strip() for p, k, text in foreign_rows),
          expected_count=sum(expected_foreign.values()), count=len(foreign_rows))
    source_rows = re.findall(rb"NBV_KX_SOURCE case=(\w+) phase=(\w+) value=([\d.+-]+) text=(.*?) END_NBV_KX_SOURCE", raw, re.S)
    full_rows = re.findall(rb"NBV_KX_TOOLTIP case=(\w+) phase=(\w+) text=(.*?) END_NBV_KX_TOOLTIP", raw, re.S)
    sources = {(c.decode("ascii"), p.decode("ascii")): (float(v), text) for c, p, v, text in source_rows}
    full = {(c.decode("ascii"), p.decode("ascii")): text for c, p, text in full_rows}
    lifecycle_details = []
    expected_lifecycle = Counter((p["case"], phase) for p in prepared.get("lifecycle", []) for phase in p["expectations"])
    check("Every lifecycle phase emitted one source and one full tooltip",
          Counter((c.decode("ascii"), p.decode("ascii")) for c, p, v, text in source_rows) == expected_lifecycle
          and Counter((c.decode("ascii"), p.decode("ascii")) for c, p, text in full_rows) == expected_lifecycle,
          expected_count=sum(expected_lifecycle.values()), source_count=len(source_rows), tooltip_count=len(full_rows))
    for probe in prepared.get("lifecycle", []):
        case, row = probe["case"], probe["row"]
        for phase, target in probe["expectations"].items():
            value, text = sources.get((case, phase), (None, b""))
            tooltip = full.get((case, phase), b"")
            normalized = plain(text)
            numeric = re.findall(r"([+-][\d.]+)%?", normalized)
            factor = 100 if "%" in row["source_format_code"] else 1
            numeric_ok = value is not None and abs(value - target) < .00001
            display_ok = (bool(numeric) and abs(float(numeric[-1]) / factor - target) < .0011
                          and expanded(decode(text)) and plain(tooltip).count(normalized) == 1) if target else not normalized
            detail = dict(case=case, phase=phase, source_id=row["source_id"], target=target, actual=value, source=normalized)
            lifecycle_details.append(detail)
            check(f"Lifecycle {case}/{phase}", numeric_ok and display_ok and expanded(decode(tooltip)), **detail)
        compare_pairs = [("added", "changed_stale"), ("added", "navigation_stale"), ("changed", "zero_stale")] if case == "dynamic" else [
            ("clean", "added_before_refresh"), ("added", "removed_stale"), ("added", "navigation_stale")]
        for left, right in compare_pairs:
            check(f"Complete tooltip freezes for {case}: {left}/{right}", bool(full.get((case, left))) and full.get((case, left)) == full.get((case, right)))
        refreshed = "changed" if case == "dynamic" else "removed"
        check(f"Explicit refresh changes complete tooltip for {case}", bool(full.get((case, refreshed))) and full.get((case, "added")) != full.get((case, refreshed)))
    deltas = {case: float(value) for case, value in re.findall(r"NBV_KX_DELTA case=(\w+) value=([\d.+-]+)", content)}
    for probe in prepared.get("lifecycle", []):
        if probe["case"] != "dynamic":
            value, target = deltas.get(probe["case"]), float(probe["row"]["value_literal"])
            check("Native contribution equals generated source: " + probe["case"], value is not None and abs(value - target) < .0011,
                  expected=target, actual=value, source_id=probe["row"]["source_id"])
    override_rows = re.findall(rb"NBV_KX_OVERRIDE_FOREIGN kind=(live|snapshot) text=(.*?) END_NBV_KX_OVERRIDE_FOREIGN", raw, re.S)
    needs_override = any(p["case"] == "overridden_idea" for p in prepared.get("lifecycle", []))
    check("Same-ID overridden idea never displays the opposite profile contribution",
          (Counter(kind for kind, text in override_rows) == Counter((b"live", b"snapshot")) and all(not text.strip() for kind, text in override_rows)) if needs_override else not override_rows)
    error_path = profile / "logs/error.log"
    errors = error_path.read_text(encoding="utf-8-sig", errors="replace") if error_path.exists() else ""
    relevant_errors = [line for line in errors.splitlines() if re.search(r"nbv_|NBV", line)]
    check("Engine error log exists and contains no NBV production/probe errors", error_path.exists() and not relevant_errors,
          errors=relevant_errors[:30], count=len(relevant_errors))
    runtime = Path(prepared["mod_root"])
    hashes = prepared["frozen_runtime_sha256"]
    mismatches = [name for name, digest in hashes.items() if not (runtime / name).is_file()
                  or hashlib.sha256((runtime / name).read_bytes()).hexdigest() != digest]
    check("Frozen runtime matches the prepared build", bool(hashes) and not mismatches, checked_files=len(hashes), mismatches=mismatches)
    system_path = profile / "logs/system.log"
    system = system_path.read_text(encoding="utf-8-sig", errors="replace") if system_path.exists() else ""
    actual_mods = re.findall(r"Active Mod: ([^\r\n]+)", system)
    expected_mods = []
    for registration in prepared["enabled_mods"]:
        descriptor = (profile / registration).read_text(encoding="utf-8-sig")
        match = re.search(r'(?m)^\s*name\s*=\s*"([^"]+)"', descriptor)
        if match:
            expected_mods.append(match.group(1))
    check("Actual loaded mod stack matches the isolated registrations", Counter(actual_mods) == Counter(expected_mods),
          actual=actual_mods, expected=expected_mods)
    return dict(run_id=run_id, dataset=dataset, mod_version=prepared["mod_version"], prepared=str(prepared_path),
                profile=str(profile), all_checks_passed=all(c["passed"] for c in checks), checks=checks,
                complete=ends == [(run_id, dataset)], log_sha256=hashlib.sha256(raw).hexdigest(), lifecycle=lifecycle_details,
                frozen_runtime_sha256=hashes,
                limitations="Same-tick GER snapshot correctness and complete text parity. Does not by itself measure rendering performance or prove all possible source states.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prepared", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(analyze(args.prepared), ensure_ascii=False, indent=2))
