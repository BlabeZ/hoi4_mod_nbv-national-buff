"""Recheck a completed isolated --guesses run. No live profile or game access."""
import argparse
from collections import defaultdict
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
import re


BASE = Path(__file__).resolve().parent
LAYOUT = BASE.parents[1] / "nbv-national-buff/tools/data/display-layout.json"
STAGES = "empty stale static dynamic both lag settled removed range hired fired".split()
IDEA = "stale static both lag settled".split()
DYNAMIC = "dynamic both lag settled".split()
GUESSES = ("ideas country_ideas national_spirits dynamic_modifiers active_modifiers country_modifiers "
           "modifiers modifier_sources active_ideas national_spirit dynamic_modifier idea "
           "modifiers@political_power_factor modifier_sources@political_power_factor").split()
MODIFIER = "modifier@political_power_factor"
NUM = r"([+-]?\d+(?:\.\d+)?)"
PREFIX = re.compile(r"^(?:\[\d\d:\d\d:\d\d\]\[[^\]\n]+\]:[ \t]*)+", re.M)


def read(path):
    return path.read_text(encoding="utf-8-sig")


def check_run(root, failures):
    profile = root / "profile"
    prepared = json.loads(read(root / "prepared.json"))
    launch = json.loads(read(profile / "launch.json"))
    result = json.loads(read(profile / "result.json"))
    marker = prepared["marker"]
    event = read(root / "fixture/events/nbr.txt")
    if not (re.fullmatch("NBR_DONE_[0-9a-f]{32}", marker) and prepared["guesses"] is True
            and event.count(f'log = "{marker}"') == 1 and result["marker"] == marker):
        failures.append("probe marker or --guesses mismatch")
    if Path(prepared["profile"]) != profile or Path(result["profile"]) != profile:
        failures.append("profile mismatch")
    for key in ("marker", "profile", "original_hash", "changed_hash", "playset_hash",
                "started", "pid", "process_start", "tag", "version"):
        if not result[key] or launch[key] != result[key]:
            failures.append("launch mismatch: " + key)
    for key in ("marker_seen", "process_stopped", "launcher_restored", "user_playset_unchanged",
                "restored_before_exit", "completed"):
        if result[key] is not True:
            failures.append("missing run confirmation: " + key)
    if result["dry_run"] or result["failure"] or result["tag"] != "GER":
        failures.append("wrong run type or launcher failure")
    backup = (profile / "launcher-settings.original.json").read_bytes()
    if (sha256(backup).hexdigest() != result["original_hash"].lower()
            or result["original_hash"] == result["changed_hash"]
            or json.loads(backup)["gameDataPath"] != "%USER_DOCUMENTS%/Paradox Interactive/Hearts of Iron IV"):
        failures.append("launcher backup mismatch")
    effects = Path(prepared["folder"]) / "common/scripted_effects/nbv_effects.txt"
    if sha256(effects.read_bytes()).hexdigest() != prepared["effects_sha256"]:
        failures.append("totals script changed after preparation")
    metrics = [(str(row["id"]), row["key"]) for row in json.loads(read(LAYOUT))["records"]]
    if len({i for i, _ in metrics}) != 528 or len({k for _, k in metrics}) != 528 or len(metrics) != 528:
        failures.append("invalid display layout")
    if re.findall(r"set_variable = \{ nbv_snapshot_total_(\d+) = ROOT.modifier@(\w+) \}", read(effects)) != metrics:
        failures.append("totals capture mapping mismatch")
    rows = [f'log = "NBR_ROW {i} [?nbv_snapshot_total_{i}|5] [?ROOT.modifier@{key}|5]"' for i, key in metrics]
    if [line.strip() for line in event.splitlines() if "NBR_ROW " in line] != rows:
        failures.append("probe row mapping mismatch")
    evidence = {key: result[key] for key in ("marker", "version", "started", "finished", "pid",
                "original_hash", "playset_hash", "launcher_restored", "process_stopped",
                "user_playset_unchanged", "restored_before_exit", "marker_seen", "completed")}
    evidence["effects_sha256"] = prepared["effects_sha256"]
    return evidence, [i for i, _ in metrics]


def check_errors(errors, text_log, failures):
    # No blanket exemption for localization collisions. Check the individual keys too.
    unrelated, other = [], []
    for line in PREFIX.sub("", errors + "\n" + text_log).splitlines():
        if line.strip():
            known = (line in ("incorrect checksum for DLC",
                              "The game has loc key collisions. Check logs/text.log for more details")
                     or "Duplicate localization found, key: march_of_the_eagles, file: localisation/" in line
                     and line.endswith("la_resistance_preorder_bonus_l_english.yml, value: March of the Eagles"))
            (unrelated if known else other).append(line)
    if other:
        failures.append("probe or unclassified log errors")
    return dict(unrelated=unrelated, probe_or_unclassified=other)


def check_log(raw, marker, ids, failures):
    # HOI4 writes repeated time prefixes and multiline descriptions with color escapes.
    log = PREFIX.sub("", re.sub(r"[\x11§].", "", raw.replace("\r\n", "\n")))
    records = defaultdict(list)
    lines = re.findall(r"^NBR_.*$", log, re.M)
    for line in lines:
        key, _, value = line[4:].partition(" ")
        records[key].append(value)
    if [line for line in lines if line.startswith("NBR_DONE_")] != [marker] or lines[-1:] != [marker]:
        failures.append("missing, duplicate, stale or non-final completion marker")

    def parse(key, pattern):
        found = []
        for value in records[key]:
            match = re.fullmatch(pattern, value)
            if match:
                found.append(match.groups())
            else:
                failures.append("malformed " + key + ": " + value)
        return found

    samples = {}
    for step, live, saved, stability, advisors, techs in parse(
            "SAMPLE", rf"(\w+) live={NUM} saved={NUM} stability={NUM} advisors=(\d+) techs=(\d+)"):
        if step in samples:
            failures.append("duplicate sample: " + step)
        samples[step] = dict(live=Decimal(live), saved=Decimal(saved), stability=Decimal(stability),
                             advisors=int(advisors), techs=int(techs))
    if list(samples) != STAGES:
        failures.append("missing, extra or unordered samples")
    if records["IDEA"] != IDEA or records["DYNAMIC"] != DYNAMIC:
        failures.append("incorrect idea/dynamic membership")
    # Compare deltas only while the balance-of-power range stays constant.
    # The stability change can itself change political power.
    if list(samples) == STAGES:
        base = samples["empty"]
        for step, delta in zip(STAGES[:8], (0, 17, 17, 17, 24, 24, 48, 0)):
            if samples[step]["live"] != base["live"] + Decimal(delta) / 100:
                failures.append("unexpected political power delta: " + step)
        for step, sample in samples.items():
            if sample["saved"] != (base["live"] if step == "stale" else sample["live"]):
                failures.append("wrong snapshot timing: " + step)
            if sample["advisors"] != base["advisors"] + (step == "hired"):
                failures.append("wrong advisor count: " + step)
            if sample["techs"] != base["techs"] + (step in ("hired", "fired")):
                failures.append("wrong tech count: " + step)
        if samples["range"]["stability"] - samples["removed"]["stability"] != Decimal("-0.14"):
            failures.append("wrong stability delta at range switch")
        if samples["fired"]["live"] != samples["range"]["live"]:
            failures.append("political power did not revert on dismissal")

    arrays = parse("ARRAY", rf"(\w+) ([\w@]+)={NUM}")
    if [(s, k) for s, k, _ in arrays] != [(s, k) for s in STAGES for k in GUESSES + [MODIFIER]]:
        failures.append("incomplete, duplicate or reordered array probes")
    for step, key, value in arrays:
        if Decimal(value) != (samples.get(step, {}).get("live") if key == MODIFIER else 0):
            failures.append(f"unexpected {key}^num at {step}")
    indices = parse("INDEX", rf"(\w+) zero={NUM} one={NUM}")
    if [s for s, _, _ in indices] != STAGES or any(
            Decimal(a) != Decimal(b) or Decimal(a) != samples.get(s, {}).get("live") for s, a, b in indices):
        failures.append("missing or different modifier ^0 / ^1 readings")

    def texts(kind, end):
        hits = re.findall(rf"^NBR_{kind} (\w+) ((?:(?!^NBR_).)*?) {end}$", log, re.M | re.S)
        if len(hits) != len(records[kind]):
            failures.append("incomplete " + kind)
        return [(s, " ".join(t.split())) for s, t in hits]

    descriptions = texts("DESC", "END_DESC")
    if [s for s, _ in descriptions] != STAGES or any(
            "Probe static" not in t or "Political Power Gain: +17%" not in t for _, t in descriptions):
        failures.append("fixed idea description missing when active or inactive")
    ranges = texts("BOP", "END_BOP")
    if [s for s, _ in ranges] != STAGES:
        failures.append("incomplete range descriptions")
    for step, tip in ranges:
        name, delta = ("Upper", "-3.00%") if step in STAGES[8:] else ("Middle", "+11.00%")
        if not tip.startswith(name + " ") or "Stability: " + delta not in tip or not tip.endswith("END_RANGE"):
            failures.append("wrong active range effect or nonempty balance trend: " + step)
    fixed = texts("FORMAT", "END_FORMAT")
    if len(fixed) != 1 or fixed[0][0] != "fixed" or "Production Efficiency Cap: +10.00%" not in fixed[0][1]:
        failures.append("wrong fixed technology tooltip")
    advisors = records["ADVISOR"]
    if (not advisors or len(advisors) != samples.get("hired", {}).get("advisors")
            or not set(advisors) <= set(records["CHARACTER"]) or len(records["HEAD"]) != 1
            or any(not x or "[" in x for x in advisors + records["HEAD"] + records["CHARACTER"])):
        failures.append("advisor array and hired characters disagree or unresolved names")
    techs = parse("TECH", r"(\d+) (\w+) \| (.+)")
    tokens = {token: name for _, token, name in techs}
    if ([int(i) for i, _, _ in techs] != list(range(len(techs))) or len(tokens) != len(techs)
            or len(techs) != samples.get("hired", {}).get("techs") or "basic_machine_tools" not in tokens):
        failures.append("missing, duplicate or unordered researched technology")
    if records["PAGE"] != list("123456"):
        failures.append("page sequence mismatch")
    rows = parse("ROW", rf"(\d+) {NUM} {NUM}")
    if [i for i, _, _ in rows] != ids:
        failures.append("missing, duplicate or reordered metric IDs")
    mismatches = [i for i, a, b in rows if Decimal(a) != Decimal(b)]
    if mismatches:
        failures.append("snapshot differs from engine: " + ", ".join(mismatches))
    return dict(samples=samples, idea=records["IDEA"], dynamic=records["DYNAMIC"],
                pages=records["PAGE"], rows=len(rows), nonzero_rows=sum(Decimal(b) != 0 for _, _, b in rows),
                mismatches=mismatches, guesses=GUESSES, array_checks=len(arrays), index_pairs=len(indices),
                idea_description=dict(descriptions).get("empty"), ranges=dict(ranges),
                tech_description=dict(fixed).get("fixed"), tech_count=len(techs),
                untranslated_tech_keys=[k for k, v in tokens.items() if k == v],
                advisors=advisors, characters=records["CHARACTER"], leader=records["HEAD"])


def check(root):
    failures = []
    evidence, ids = check_run(root, failures)
    prepared = json.loads(read(root / "prepared.json"))
    folder = Path(prepared["folder"])
    files = {p.relative_to(folder).as_posix(): sha256(p.read_bytes()).hexdigest()
             for p in sorted(folder.rglob("*")) if p.is_file()}
    if files != prepared.get("files"):
        failures.append("different runtime payload or missing file evidence")
    logs = root / "profile/logs"
    errors = check_errors(read(logs / "error.log"), read(logs / "text.log"), failures)
    log = (logs / "game.log").read_bytes()
    data = check_log(log.decode("utf-8-sig"), evidence["marker"], ids, failures)
    check_cache(PREFIX.sub("", log.decode("utf-8-sig").replace("\r\n", "\n")), failures)
    return dict(passed=not failures, failures=failures, run=evidence, errors=errors,
                game_log_sha256=sha256(log).hexdigest(), runtime_files=len(files), **data)


def check_cache(log, failures):
    def rows(tag):
        return re.findall("^NBR_" + tag + r" (.+)$", log, re.M)

    expected = []
    for stage, src in (("before", "range"), ("hired", "hired"), ("fired", "fired")):
        sizes = re.findall(r"^NBR_SAMPLE " + src + r" .* (advisors=\d+ techs=\d+)$", log, re.M)
        if len(sizes) != 1:
            failures.append("missing roster reference: " + src)
            return
        expected.append(stage + " " + sizes[0])
    if rows("CACHE") != (expected[:2] + ["advisor " + s for s in rows("CHARACTER")] +
                         ["tech " + s.partition(" ")[2] for s in rows("TECH")] + [expected[2]]):
        failures.append("roster snapshot or displayed rows differ from native data")
    if (rows("META") != ["start basic_machine_tools", "end"] or
            "\ntech_effect|basic_machine_tools\nNBR_META end" not in log):
        failures.append("meta_effect log behavior changed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("name")
    args = parser.parse_args()
    try:
        if not re.fullmatch(r"probe-[a-zA-Z0-9_-]+", args.name):
            raise ValueError("Expected probe-<name>")
        report = check(BASE / "runs" / args.name)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        report = dict(passed=False, failures=[str(exc)])
    print(json.dumps(report, indent=2, default=str))
    raise SystemExit(0 if report["passed"] else 1)
