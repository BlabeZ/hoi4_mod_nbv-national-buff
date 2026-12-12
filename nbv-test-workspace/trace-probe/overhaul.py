"""Prepare or check a fresh KX/TNO trace probe. Never launch HOI4 or install mods."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import uuid


TOOLS = Path(__file__).resolve().parents[2] / "nbv-national-buff/tools"
sys.dont_write_bytecode = True
sys.path.insert(0, str(TOOLS))
from validate_mod import parse_script


GAME = Path("E:/Steam/steamapps/common/Hearts of Iron IV")
DAILY = Path.home() / "Documents/Paradox Interactive/Hearts of Iron IV"
IDS = {"kx": "2142407679", "tno": "2438003901"}
TRAIT = "hog_flamboyant_tough_guy"
MINISTER = "YAK_Maksim_Ammosov_hog_rso"
INCUMBENT = "GER_Kuno_von_Westarp_hog_ade"
IDEA = "BLZ_The_Fading_Order"
TRADE = "TNO_trade_laws_policy_dynamic_modifier"
DRIVER = "tno_trade_laws_production_speed_buildings_factor"
CONSTRUCTION = "production_speed_buildings_factor"
GER_TECHS = ("building_construction_1", "administration_construction_1")
DONE = "NBV_TRACE_OVERHAUL_DONE"
SAMPLES = {
    "kx": {TRAIT: {"stability_factor": .05, "political_power_gain": -.08, "war_support_factor": .15}},
    "tno": {TRADE: {CONSTRUCTION: .11},
            IDEA: {"annual_gdp_growth_factor": -.25, "stability_factor": -.15}},
}


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8", newline="\n") as handle:
        handle.write(text)


def load(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def select_rows(manifest, mod):
    tips = {m["key"]: m["tip"] for m in manifest["metrics"]}
    rows = []
    for source, values in SAMPLES[mod].items():
        for key, value in values.items():
            selected = [r for r in manifest["rows"] if r["source_id"] == source and r["key"] == key]
            if len(selected) != 1:
                raise ValueError(f"Expected exactly one trace row for {source}/{key}, got {len(selected)}")
            row = selected[0]
            for token in (row["function"], row["mirror"], tips[key]):
                if not re.fullmatch(r"\w+", token, re.ASCII):
                    raise ValueError(f"Unexpected generated token {token!r}")
            if source == TRADE:
                if row["value"] != DRIVER:
                    raise ValueError("TNO trade law input changed")
            elif float(row["value"]) != value:
                raise ValueError(f"Update the independent sample expectation for {source}/{key}")
            rows.append(dict(row, tip=tips[key], expected=value))
    return rows


def construction_techs(manifest, mod, auto):
    """Old probes predate technology rows. When present, require both German starting techs."""
    if not auto or mod != "tno":
        return []
    candidates = [r for r in manifest["rows"]
                  if r.get("source_type") == "technology" and r["key"] == CONSTRUCTION]
    if not candidates:
        return []
    rows = []
    for source in GER_TECHS:
        matches = [r for r in candidates if r["source_id"] == source]
        if len(matches) != 1 or float(matches[0]["value"]) != .05:
            raise ValueError(f"Expected exactly one +5% construction row for {source}")
        if not re.fullmatch(r"\w+", matches[0]["function"], re.ASCII):
            raise ValueError(f"Unexpected generated function for {source}")
        rows.append(matches[0])
    if rows[0]["function"] == rows[1]["function"]:
        raise ValueError("Expected distinct German construction technology functions")
    return rows


def event_text(mod, rows, run, status=(), technologies=(), landmark=None, goal=None):
    """The test mod is last in this isolated load order. Never override real events."""
    lines = ["add_namespace = nbv_trace_overhaul",
             "country_event = { id = nbv_trace_overhaul.1 hidden = yes is_triggered_only = yes",
             " immediate = {"]

    def sample(phase):
        lines.append("  force_update_dynamic_modifier = yes")
        lines.append("  nbv_refresh = yes")
        if landmark:
            lines.append(f'  log = "NBV_KX_STATUS {run} {phase} '
                         f'building=[?ROOT.modifier@{landmark["mirror"]}|5] '
                         f'fulfillment=[?ROOT.faction_manifest_fulfillment|5] threat=[?global.threat|5] '
                         f'source=[{landmark["function"]}] NBV_KX_END"')
        if goal:
            lines.append(f'  log = "NBV_KX_GOAL {run} {phase} '
                         f'goal=[?ROOT.modifier@{goal["mirror"]}|5] '
                         f'progress=[?ROOT.faction_manifest_fulfillment|5] '
                         f'source=[{goal["function"]}] NBV_GOAL_END"')
        if status:
            fields = " ".join(f'{band}=[?ROOT.modifier@{mirror}|6]' for band, mirror in status)
            lines.append(f'  log = "NBV_TNO_STATUS {run} {phase} stability=[?ROOT.has_stability|6] {fields} END_STATE"')
        for tech in technologies:
            # Read the actual localisation without changing researched technologies.
            lines.append(f'  log = "NBV_TNO_TECH {run} {phase} {tech["source_id"]} '
                         f'source=[{tech["function"]}] NBV_TECH_END"')
        for i, row in enumerate(rows):
            lines.append(
                f'  log = "NBV_TRACE_SAMPLE {run} {phase} {i} tag=[ROOT.GetTag] '
                f'total=[?ROOT.modifier@{row["key"]}|5] trace=[?ROOT.modifier@{row["mirror"]}|5] '
                f'source=[{row["function"]}] NBV_TRACE_TIP [{row["tip"]}] NBV_TRACE_END"')

    if mod == "kx":
        # Germany starts with another head of government. Remove its contribution
        # before measuring the isolated trait, then put it back if it was present.
        lines.extend(["  set_temp_variable = { nbv_had_incumbent = 0 }",
                      f"  if = {{ limit = {{ has_idea = {INCUMBENT} }}",
                      "   set_temp_variable = { nbv_had_incumbent = 1 }",
                      f"   remove_ideas = {INCUMBENT} }}"])
        sample("before")
        lines.append(f"  add_ideas = {MINISTER}")
        sample("active")
        lines.append(f"  remove_ideas = {MINISTER}")
        sample("removed")
        lines.append("  if = { limit = { check_variable = { nbv_had_incumbent = 1 } }"
                     f" add_ideas = {INCUMBENT} }}")
    else:
        # Preserve the actual trade policy and feed two distinct inputs to it.
        lines.extend(["  set_temp_variable = { nbv_had_input = 0 }",
                      "  set_temp_variable = { nbv_added_trade = 0 }",
                      f"  if = {{ limit = {{ has_variable = {DRIVER} }}",
                      "   set_temp_variable = { nbv_had_input = 1 }",
                      f"   set_temp_variable = {{ nbv_old_input = {DRIVER} }} }}",
                      f"  if = {{ limit = {{ NOT = {{ has_dynamic_modifier = {TRADE} }} }}",
                      "   set_temp_variable = { nbv_added_trade = 1 }",
                      f"   add_dynamic_modifier = {{ modifier = {TRADE} }} }}",
                      f"  set_variable = {{ {DRIVER} = 0 }}"])
        sample("before")
        lines.append(f"  add_ideas = {IDEA}")
        if status:
            # The idea also changes effective stability, which affects TNO construction.
            # Measure that path separately before modifying the independent trade policy.
            sample("idea_only")
        lines.append(f"  set_variable = {{ {DRIVER} = 0.11 }}")
        sample("active")
        lines.append(f"  set_variable = {{ {DRIVER} = 0.19 }}")
        sample("updated")
        lines.extend([f"  remove_ideas = {IDEA}", f"  set_variable = {{ {DRIVER} = 0 }}"])
        sample("removed")
        lines.extend(["  if = { limit = { check_variable = { nbv_had_input = 1 } }",
                      f"   set_variable = {{ {DRIVER} = nbv_old_input }} }}",
                      f"  else = {{ clear_variable = {DRIVER} }}",
                      "  if = { limit = { check_variable = { nbv_added_trade = 1 } }",
                      f"   remove_dynamic_modifier = {{ modifier = {TRADE} }} }}",
                      "  force_update_dynamic_modifier = yes"])
    lines.extend([f'  log = "{DONE} {run}"', " }", "}", ""])
    return "\n".join(lines)


def prepare(out, mod, auto=False):
    profile, patch, addon = out / "profile", out / "patch", out / "addon"
    registration = DAILY / f"mod/ugc_{IDS[mod]}.mod"
    original = registration.read_bytes()
    paths = re.findall(r'(?m)^\s*path\s*=\s*"([^"]+)"', original.decode("utf-8-sig"))
    if len(paths) != 1 or not Path(paths[0]).is_absolute() or not Path(paths[0]).is_dir():
        raise ValueError(f"Expected an installed Workshop folder in {registration}")
    for root in (DAILY, GAME, GAME.parents[1] / "workshop", Path(paths[0])):
        if out == root.resolve() or root.resolve() in out.parents:
            raise ValueError("Output must be separate from everyday data and installed sources.")
    builder = TOOLS / "build_trace_patch.py"
    if not builder.is_file():
        raise FileNotFoundError(builder)
    out.mkdir(parents=True, exist_ok=False)
    (profile / "mod").mkdir(parents=True)
    enabled = ["mod/" + registration.name]
    with (profile / enabled[0]).open("xb") as stream:
        stream.write(original)
    # Register the event harness before generation so it is included in the
    # patch's playset receipt. Its events do not supply any modifier definitions.
    addon_descriptor = 'name="NBV trace isolated overhaul event"\nsupported_version="1.20.*"\n'
    write(addon / "descriptor.mod", addon_descriptor)
    enabled.append("mod/nbv_trace_overhaul.mod")
    write(profile / enabled[-1], addon_descriptor + f'path="{addon.as_posix()}"\n')
    playset = profile / "dlc_load.json"
    write(playset, json.dumps(dict(enabled_mods=enabled, disabled_dlcs=[])))
    keys = [key for group in SAMPLES[mod].values() for key in group]
    focus = [TRAIT] if mod == "kx" else [IDEA, TRADE]
    options = [] if auto else ["--keys", ",".join(keys), "--limit", "120", "--focus", ",".join(focus)]
    subprocess.run([sys.executable, "-B", "-X", "utf8", str(builder), "--game-root", str(GAME),
                    "--user-dir", str(profile), "--output", str(patch), *options], check=True, stdout=sys.stderr)
    manifest = patch / "nbv-trace-manifest.json"
    report = load(manifest)
    rows = select_rows(report, mod)
    technologies = construction_techs(report, mod, auto)
    status = []
    if auto and mod == "tno":
        for band in ("good", "bad"):
            mirror, = [r["mirror"] for r in report["rows"] if r["source_id"] == f"stability_{band}_modifier"
                       and r["source_type"] == "status" and r["key"] == "production_speed_buildings_factor"]
            status.append((band, mirror))
    run = uuid.uuid4().hex
    landmark = goal = None
    if auto and mod == "kx":
        landmark, = [r for r in report["rows"] if r["source_id"] == "landmark_berlin_reichstag"
                     and r["key"] == "stability_factor"]
        if not all(re.fullmatch(r"\w+", landmark[k], re.ASCII) for k in ("mirror", "function")):
            raise ValueError("Invalid building trace token")
        if report["schema"] >= 8:
            goal, = [r for r in report["rows"] if r["source_id"] == "faction_manifest_global_hegemony"
                     and r["key"] == "war_support_factor"]
            if not all(re.fullmatch(r"\w+", goal[k], re.ASCII) for k in ("mirror", "function")):
                raise ValueError("Invalid faction trace token")
    events = event_text(mod, rows, run, status, technologies, landmark, goal)
    parse_script(events, "events/nbv_trace_overhaul.txt")
    write(addon / "events/nbv_trace_overhaul.txt", events)
    write(addon / "common/on_actions/zzz_nbv_trace_overhaul.txt",
          "on_actions = { on_startup = { effect = { GER = { country_event = { id = nbv_trace_overhaul.1 } } } } }\n")
    descriptor = (patch / "descriptor.mod").read_text(encoding="utf-8-sig")
    if re.search(r"(?m)^\s*(path|remote_file_id)\s*=", descriptor):
        raise ValueError("Unexpected registration fields in patch descriptor")
    enabled.insert(1, "mod/nbv_trace_patch.mod")
    write(profile / enabled[1], descriptor.rstrip() + f'\npath="{patch.as_posix()}"\n')
    # This file was created above in a new, exclusively owned directory.
    playset.write_text(json.dumps(dict(enabled_mods=enabled, disabled_dlcs=[])), encoding="utf-8")
    language = "simp_chinese" if mod == "kx" else "english"
    write(profile / "settings.txt", f'language="l_{language}"\n' +
          'graphics={ size={ x=1366 y=768 } fullScreen=no borderless=no shadows=no vsync=yes }\n'
          'master_volume=0.000000\nautosave="NEVER"\nautosave_tocloud=no\nsave_career_to_cloud=no\nhints=no\n')
    receipt = dict(run=run, mod=mod, auto=auto, status=bool(status), profile=str(profile), marker=DONE, tag="GER", enabled=enabled,
                   manifest_sha256=digest(manifest), registration_sha256=digest(registration), rows=rows)
    if technologies:
        receipt["technologies"] = [r["source_id"] for r in technologies]
    write(out / "prepared.json", json.dumps(receipt, ensure_ascii=False, indent=2))
    return {k: v for k, v in receipt.items() if k != "rows"}


def clean(text):
    return " ".join(re.sub(r"[\x11§].", "", text).replace("\\n", " ").split())


def displayed(text, key):
    """Only political power is an unscaled number in these two test cases."""
    tokens = re.findall(r"([+-]?\d+(?:\.\d+)?)\s*(%?)", text)
    if not tokens:
        return None
    number, unit = tokens[0]
    if bool(unit) != (key != "political_power_gain"):
        return None
    return float(number) / (100 if unit else 1)


def check_construction(checks, observation, technologies, text, run):
    """Check visible source lines independently of the raw, five-decimal change checks."""
    phase, tip = observation["phase"], observation["tip"]
    label = f"{CONSTRUCTION}/{phase}/"
    sources = {}
    for tech in technologies:
        source = tech["source_id"]
        found = re.findall(rf"NBV_TNO_TECH {run} {phase} {source} source=((?:(?!NBV_).)*?) NBV_TECH_END",
                           text, re.S)
        actual = clean(found[0]) if len(found) == 1 else ""
        sources[source] = actual
        value = re.search(r"\+(\d+(?:\.\d+)?)%$", actual)
        checks[label + source] = bool(
            value and float(value[1]) == 5 and tip.count(actual) == 1
            and not re.search(r"\[\?|\[NBVT|nbv_trace_|\$[^$]+\$", actual, re.I))
    checks[label + "distinct_techs"] = len(set(sources.values())) == len(GER_TECHS)
    # The first percentage is the header total. Each following line can lose
    # up to 0.01 percentage point, plus the raw total's last logged decimal.
    parts = re.findall(r"([+-]?\d+(?:\.\d+)?)\s*%", tip)[1:]
    shown_sum = sum(float(n) for n in parts) / 100
    tolerance = len(parts) * .0001 + .00001
    checks[label + "displayed_sum"] = len(parts) >= len(GER_TECHS) and abs(
        shown_sum - observation["total"]) <= tolerance
    observation.update(technologies=sources, displayed_sum=shown_sum, displayed_sum_tolerance=tolerance)


def check(out, requested_mod=None):
    receipt = load(out / "prepared.json")
    mod, run = receipt["mod"], receipt["run"]
    if requested_mod and requested_mod != mod:
        raise ValueError("Requested mod does not match the prepared probe")
    manifest = out / "patch/nbv-trace-manifest.json"
    profile = out / "profile"
    result = load(profile / "result.json")
    log = profile / "logs/game.log"
    text = log.read_text(encoding="utf-8-sig", errors="replace") if log.exists() else ""
    checks = {
        "runner": all(result.get(k) is True for k in ("completed", "process_stopped", "launcher_restored",
                                                     "user_playset_unchanged")),
        "manifest": digest(manifest) == receipt["manifest_sha256"],
        "marker": text.count(f"{DONE} {run}") == 1,
        "registration": digest(profile / receipt["enabled"][0]) == receipt["registration_sha256"],
        "playset": load(profile / "dlc_load.json")["enabled_mods"] == receipt["enabled"],
    }
    report = load(manifest)
    rows = select_rows(report, mod)
    technologies = construction_techs(report, mod, receipt.get("auto"))
    phases = ["before", "active"] + (["updated"] if mod == "tno" else []) + ["removed"]
    if mod == "kx" and receipt.get("auto") and report.get("schema", 0) >= 7:
        for phase in phases:
            hits = re.findall(rf"NBV_KX_STATUS {run} {phase} building=([-+.\d]+) "
                              r"fulfillment=[^ ]+ threat=[^ ]+ source=(.*?) NBV_KX_END", text, re.S)
            checks[phase + "/building"] = (len(hits) == 1 and float(hits[0][0]) == .05
                                         and displayed(clean(hits[0][1]), "stability_factor") == .05
                                         and "帝国议会" in hits[0][1])
    goal_lines = {}
    if mod == "kx" and receipt.get("auto") and report.get("schema", 0) >= 8:
        for phase in phases:
            goals = re.findall(rf"NBV_KX_GOAL {run} {phase} goal=([-+.\d]+) progress=([-+.\d]+) "
                               r"source=(.*?) NBV_GOAL_END", text, re.S)
            checks[phase + "/goal"] = False
            if len(goals) == 1:
                value, progress, line = goals[0]
                line = clean(line)
                shown = displayed(line, "war_support_factor")
                # Reference coefficient from KX. Only the isolated test uses it.
                checks[phase + "/goal"] = (float(progress) > 0 and abs(float(value) - .10 * float(progress)) < .00002
                                           and "全球霸权" in line and shown is not None
                                           and abs(shown - float(value)) <= .00010001)
                goal_lines[phase] = line
    stability_effect = {}
    if receipt.get("status"):
        phases.insert(1, "idea_only")
        for phase in phases:
            found = re.findall(rf"NBV_TNO_STATUS {run} {phase} stability=([-+.\d]+) good=([-+.\d]+) "
                               r"bad=([-+.\d]+) END_STATE", text)
            checks[phase + "/status_present"] = len(found) == 1
            if len(found) == 1:
                value, good, bad = map(float, found[0])
                # Independently read TNO fixture values from 00_static_modifiers.txt.
                up, down = .2 * max(0, 2 * value - 1), -.05 * max(0, 1 - 2 * value)
                checks[phase + "/status_coefficients"] = max(abs(good-up), abs(bad-down)) <= .00002
                stability_effect[phase] = up + down
    observations = []
    for i, row in enumerate(rows):
        base = None
        for phase in phases:
            matches = re.findall(rf"NBV_TRACE_SAMPLE {run} {phase} {i} tag=GER total=([+-]?\d+(?:\.\d+)?) "
                                 r"trace=([+-]?\d+(?:\.\d+)?) source=(.*?) NBV_TRACE_TIP (.*?) NBV_TRACE_END",
                                 text, re.S)
            label = f'{row["key"]}/{phase}'
            if len(matches) != 1:
                checks[label + "/unique"] = False
                continue
            total, trace, source, tip = matches[0]
            total, trace, source, tip = float(total), float(trace), clean(source), clean(tip)
            if phase == "before":
                base = total
            active = phase in ("active", "updated") or (phase == "idea_only" and row["source_id"] == IDEA)
            expected = row["expected"] if active else 0
            if row["source_id"] == TRADE and phase == "updated":
                expected = .19
            checks[label + "/mirror"] = abs(trace - expected) < .00002
            indirect = 0
            if row["source_id"] == TRADE and receipt.get("status"):
                indirect = stability_effect.get(phase, 0) - stability_effect.get("before", 0)
            checks[label + "/total"] = base is not None and abs(total - base - expected - indirect) < .00002
            shown = displayed(tip, row["key"])
            # HOI4 may truncate the last displayed digit (e.g. .06428 -> +6.42%).
            # Accept rounding or truncation at display precision only. The two
            # raw checks above still compare all five logged decimals.
            tolerance = .010001 if row["key"] == "political_power_gain" else .00010001
            checks[label + "/displayed_total"] = shown is not None and abs(shown - total) <= tolerance
            checks[label + "/text"] = (
                not re.search(r"\[\?|\[NBVT|nbv_trace_|\$[^$]+\$", source + tip, re.I)
                and ((displayed(source, row["key"]) == expected and tip.count(source) == 1)
                     if expected else not source))
            observations.append(dict(key=row["key"], source_id=row["source_id"], phase=phase,
                                     expected=expected, indirect=indirect, total=total, trace=trace, source=source, tip=tip))
            if phase + "/building" in checks and row["key"] == "stability_factor":
                checks[phase + "/landmark_in_tip"] = tip.count("建筑 · 帝国议会 +5.00%") == 1
            if phase in goal_lines and row["key"] == "war_support_factor":
                checks[phase + "/goal_in_tip"] = tip.count(goal_lines[phase]) == 1
            if technologies and row["source_id"] == TRADE:
                check_construction(checks, observations[-1], technologies, text, run)
    failures = [k for k, v in checks.items() if not v]
    error_log = profile / "logs/error.log"
    errors = error_log.read_text(encoding="utf-8-sig", errors="replace").splitlines() if error_log.exists() else []
    trace_errors = [line for line in errors if re.search(r"nbv_trace|nbvt(?:_|source|metric|slot|race)", line, re.I)]
    return dict(mod=mod, passed=not failures and not trace_errors, failures=failures,
                runner_failure=result.get("failure"), observations=observations,
                error_log_lines=len(errors), trace_error_lines=trace_errors, run=run,
                game_log_sha256=digest(log) if log.exists() else None)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--mod", choices=IDS)
    parser.add_argument("--auto", action="store_true", help="Use normal discovery without key or source hints")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    if not args.out.is_absolute() or not (args.mod or args.check):
        parser.error("Use --out ABSOLUTE_PATH with --mod kx|tno or --check")
    output = args.out.resolve()
    data = check(output, args.mod) if args.check else prepare(output, args.mod, args.auto)
    if args.check and not (output / "checks.json").exists():
        write(output / "checks.json", json.dumps(data, ensure_ascii=False, indent=2))
    print(json.dumps(data, ensure_ascii=sys.stdout.encoding.lower() != "utf-8", indent=2))
    if args.check and not data["passed"]:
        raise SystemExit(1)
