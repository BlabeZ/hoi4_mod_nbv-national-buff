"""Offline fallback only. Build a new vanilla GER lab profile, never launch or install.

python -B probe_samples.py probe-s99 --preview
python -B probe_samples.py probe-s99
python -B probe_samples.py probe-s99 --check runs/science/nbv-science.zip
"""
import argparse
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
import re
from zipfile import ZipFile

from check import PREFIX, read
from check_science import state
from probe import BASE, metrics, prepare, put
from probe_science import OUTPUT, MOD, METRIC, operation, projects, sample
from workshop_research import (EAW, KR, TNO, YAK, MAGIC, PROJECT, LOGISTICS, CIPHER, INFRA,
                               branch, equestria, grant, kaiserreich, one, parse_script,
                               require, technology, workshop_mod)

PAYLOAD = (OUTPUT / MOD).resolve()
KEYS = (YAK, MAGIC, LOGISTICS, CIPHER, INFRA)
ACTIONS = (YAK, "sp:" + PROJECT, LOGISTICS, CIPHER, INFRA)
LABELS = {
    (EAW, "eaw_yak_techs_l_english.yml"): [YAK],
    (EAW, "eaw_special_projects_l_english.yml"): [PROJECT, MAGIC],
    (KR, "KR_common/00 Main l_english.yml"): [LOGISTICS, CIPHER],
    (TNO, "research_l_english.yml"): [INFRA],
    (TNO, "TNO_Modifiers_l_english.yml"): ["military_expenditures_factor", "barracks_coverage_modifier"],
}


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def labels(workshop):
    names, refs = {}, {}
    for (wid, file), keys in LABELS.items():
        rel = "localisation/english/" + file
        raw = (workshop / wid / rel).read_bytes()
        text = raw.decode("utf-8-sig")
        for key in keys:
            found = list(re.finditer(rf'(?m)^[ \t]*{key}:\d*[ \t]*"([^"\r\n]+)"', text))
            require(len(found) == 1 and not re.search(r"[$\[\]\\]", found[0][1]),
                    f"Expected a single literal English label for {key} in {rel}")
            names[key] = found[0][1]
            refs[key] = dict(workshop_id=wid, file=rel, line=text.count("\n", 0, found[0].start()) + 1,
                             sha256=sha256(raw).hexdigest())
    return names, refs


def extract(workshop):
    """Re-parse only the fixed controls. A changed Workshop version requires a new reference."""
    reference = json.loads(read(BASE / "evidence/workshop_research.json"))["mods"]
    for wid, mod in reference.items():
        for file, checksum in mod["sha256"].items():
            require(digest(workshop / wid / file) == checksum,
                    f"Changed source {wid}/{file}. Recheck workshop_research.py first.")
    ids = {key: int(i) for i, key in metrics(PAYLOAD)}
    ea, kr = equestria(workshop, ids), kaiserreich(workshop, ids)
    require(ea == reference[EAW] and kr == reference[KR], "EaW/KR sample or metric mapping changed")
    load, tno = workshop_mod(workshop, TNO)
    expected = reference[TNO]["technologies"][INFRA]
    infra = technology(tno, expected["source"], load(expected["source"]), INFRA, ids)
    require(infra == {k: v for k, v in expected.items() if k != "custom_modifiers"},
            "TNO sample or metric mapping changed")
    selected = {k: ea["technologies"][k] for k in (YAK, MAGIC)}
    selected.update(kr["technologies"])
    selected[INFRA] = infra
    require(tuple(selected) == KEYS, "sample selection changed")
    defs = {}
    for k, meta in expected["custom_modifiers"].items():
        items = branch(load(meta["source"]), k)
        props = {item.key: item.value for item in items}
        require(set(props) == {"color_type", "precision", "value_type", "category"} and
                props["value_type"] == "percentage" and props["category"] == "country",
                f"Cannot reuse TNO modifier {k}")
        defs[k] = props
    fields = {k: v for tech in selected.values() for k, v in tech["metric_ids"].items() if v is not None}
    require(len(ids) == 528 and len(fields) == 5 and all(METRIC.get(k) == v for k, v in fields.items()),
            "metric coverage changed")
    units = branch(parse_script(read(BASE / "runs/game/common/units/logistics.txt")), "sub_units")
    for scope in selected[LOGISTICS]["unit_scopes"]:
        one(units, scope)
    names, refs = labels(workshop)
    return dict(case="samples", tag="GER", workshop_id=None, lang="english", actions=list(ACTIONS),
                fields=list(fields), metric_ids=fields, technologies=selected, custom_modifiers=defs,
                project=ea["project"]["completion"], labels=names, label_sources=refs,
                source_sha256={wid: m["sha256"] for wid, m in reference.items()},
                limits="Vanilla GER effect samples only. No overhaul, tree placement, prerequisites, "
                       "or prototype rewards. Hidden direct grants. EaW completion uses specialization_air "
                       "in place of specialization_magical. No unit or tooltip rendering proof from logs.")


def block(values):
    def literal(v):
        if isinstance(v, dict):
            return "{ " + block(v) + " }"
        return str(int(v)) if isinstance(v, float) and v.is_integer() else str(v)
    return " ".join(f"{key} = {literal(value)}" for key, value in values.items())


def event(spec, marker):
    extra = " ".join(f"[?modifier@{k}|5]" for k in spec["custom_modifiers"])
    fields = spec["fields"]
    body = 'log = "NBS_START [ROOT.GetTag]"\nforce_update_dynamic_modifier = yes\nnbv_open = yes\n'
    body += sample("base", fields)
    for i, key in enumerate(ACTIONS):
        if key == INFRA:
            body += f'log = "NBS_EXTRA before {extra}"\n'
        body += operation(key) + "force_update_dynamic_modifier = yes\n"
        body += sample(f"lag{i}", fields) + "nbv_refresh = yes\n" + sample(f"fresh{i}", fields)
    body += f'log = "NBS_EXTRA after {extra}"\n' + projects()
    body += '''nbn_show_techs = yes
for_each_loop = {
 array = nbn_rows index = nbs_i value = nbs_item
 log = "NBS_TECH [?nbs_i|0] [?nbs_item.GetTokenKey] [?nbs_item.GetTokenLocalizedKey]"
}
'''
    return ("add_namespace = nbr\ncountry_event = { id = nbr.1 hidden = yes is_triggered_only = yes immediate = {\n"
            + body + f'log = "{marker}"\n' + "} }\n")


def render(spec, marker):
    data = {}
    selected = spec["technologies"]
    techs = {k: {"allow": {"always": "no"}, **t["country"], **t["unit_scopes"]} for k, t in selected.items()}
    data["common/technologies/000_nbs.txt"] = "technologies = { " + block(techs) + " }\n"
    data["common/modifier_definitions/nbs.txt"] = block(spec["custom_modifiers"]) + "\n"
    hidden = spec["project"]["technology"]
    project = f"""{PROJECT} = {{
 specialization = specialization_air
 prototype_time = sp_time.prototype.short
 complexity = sp_complexity.medium
 ai_will_do = {{ base = 0 }}
 project_output = {{ country_effects = {{
  {operation(hidden).strip()}
  custom_effect_tooltip = tech_effect|{hidden}
 }} }}
}}
"""
    require(grant(branch(parse_script(project), PROJECT, "project_output", "country_effects"))["technology"] == MAGIC,
            "completion grant missing")
    data["common/special_projects/projects/000_nbs.txt"] = project
    data["events/nbr.txt"] = event(spec, marker)
    data["localisation/english/nbr_l_english.yml"] = "l_english:\n" + "".join(
        f' {key}:0 "{name}"\n' for key, name in spec["labels"].items())
    # The comparison event explicitly reads these two test-only modifier keys.
    data["common/synchronized_dynamic_tokens/nbr.txt"] = "\n".join(sorted(spec["custom_modifiers"])) + "\n"
    for folder in ("ideas", "bop", "dynamic_modifiers", "scripted_localisation"):
        data[f"common/{folder}/nbr.txt"] = "# unused\n"
    for filename, text in data.items():
        if filename.endswith(".txt") and not filename.startswith("common/synchronized_dynamic_tokens/"):
            parse_script(text, filename)
    return data


def fixture_hashes(root):
    return {p.relative_to(root).as_posix(): digest(p) for p in sorted(root.rglob("*")) if p.is_file()}


def build(name, spec):
    render(spec, "PREFLIGHT")
    meta = prepare(name, folder=PAYLOAD)
    run = BASE / "runs" / name
    fixture = run / "fixture"
    for path, text in render(spec, meta["marker"]).items():
        put(fixture / path, text, bom=path.endswith(".yml"))
    meta.update(**spec, fixture_sha256=fixture_hashes(fixture))
    put(run / "prepared.json", json.dumps(meta, ensure_ascii=False, indent=2))
    return meta


def replay(spec, log, marker):
    def rows(key):
        return [re.sub("\x11.", "", x) for x in re.findall(rf"^NBS_{key} (.*)$", log, re.M)]

    require(re.findall("^NBR_DONE_.*$", log, re.M) == [marker] and rows("START") == ["GER"],
            "missing GER run or repeated marker")
    states = rows("STATE")
    initial, *steps = map(state, states)
    stage, n, live, p, records, saved, actual = initial
    require(stage == "base" and n == live and p == records == 0 and saved == actual
            and len(steps) == 2 * len(ACTIONS), "unclean baseline or incomplete events")
    for i, key in enumerate(KEYS):
        mods = spec["technologies"][key]["country"]
        after = tuple(val + Decimal(str(mods.get(k, 0))) for val, k in zip(actual, spec["fields"], strict=True))
        count = p + int(key == MAGIC)
        require(steps[2*i] == (f"lag{i}", n, n+1, p, count, actual, after), f"live or early cache change at {key}")
        n, p, actual = n+1, count, after
        require(steps[2*i+1] == (f"fresh{i}", n, n, p, p, actual, actual), f"refresh mismatch at {key}")
    techs, completed, extras = rows("TECH"), rows("PROJECT"), rows("EXTRA")
    require(len(techs) == n == len({r.split()[1] for r in techs}) and
            all(r.split()[0] == str(i) for i, r in enumerate(techs)), "incomplete technology list")
    targets = [r for r in techs if r.split()[1] in KEYS]
    require({k: text for _, k, text in (r.split(maxsplit=2) for r in targets)}
            == {k: spec["labels"][k] for k in KEYS}, "technology labels changed")
    require(len(completed) == p and completed[0].startswith("0 ") and
            completed[0].endswith(" " + spec["labels"][PROJECT] + " GER"), "project label or owner mismatch")
    before, after = [r.split() for r in extras]
    require([before[0], after[0]] == ["before", "after"] and
            [Decimal(b)-Decimal(a) for a, b in zip(before[1:], after[1:], strict=True)]
            == [Decimal(str(spec["technologies"][INFRA]["country"][k])) for k in spec["custom_modifiers"]],
            "custom modifier mismatch")
    return dict(states=states, projects=completed, custom_values=extras, tech_rows=n, targets=targets)


def check(name, spec, archive):
    run = BASE / "runs" / name
    meta = json.loads(read(run / "prepared.json"))
    profile = run / "profile"
    result = json.loads(read(profile / "result.json"))
    launch = json.loads(read(profile / "launch.json"))
    require(all(meta[k] == v for k, v in spec.items()) and
            all(result[k] is True for k in ("completed", "process_stopped", "restored_before_exit",
                                           "launcher_restored", "user_playset_unchanged")) and
            all(result[k] == launch[k] for k in ("profile", "pid", "started", "process_start",
                                                 "original_hash", "playset_hash")) and
            Path(result["profile"]) == profile == Path(meta["profile"]) and result["tag"] == "GER",
            "wrong sample version, run metadata or incomplete cleanup")
    require(json.loads(read(profile / "dlc_load.json"))["enabled_mods"] == ["mod/light.mod", "mod/fixture.mod"]
            and fixture_hashes(run / "fixture") == meta["fixture_sha256"]
            and all(read(run / "fixture" / f) == text for f, text in render(spec, meta["marker"]).items()),
            "wrong fixture or playset")
    with ZipFile(archive) as z:
        require(not z.testzip() and len(z.namelist()) == len(meta["files"]) and
                {f: sha256(z.read(f)).hexdigest() for f in z.namelist()} == meta["files"] == fixture_hashes(PAYLOAD),
                "archive differs from tested files")
    logs = profile / "logs"
    errors = "\n".join((logs / f"{key}.log").read_text(encoding="utf-8-sig", errors="replace")
                       for key in ("error", "text"))
    pattern = r"\bnb[cpqgvnrs]_|nbv\.gui|nb[crs]\.txt|000_nbs|nbr_l_english|" + "|".join(spec["labels"])
    relevant = [s for s in errors.splitlines() if re.search(pattern, s, re.I)]
    require(not relevant, f"fixture or payload errors {relevant[:3]}")
    log = (logs / "game.log").read_text(encoding="utf-8-sig", errors="replace")
    report = replay(spec, PREFIX.sub("", log), meta["marker"])
    report.update(name=name, tag="GER", case=spec["case"], fields=spec["fields"], limits=spec["limits"],
                  zip_sha256=digest(archive), log_sha256=digest(logs / "game.log"),
                  prepared_sha256=digest(run / "prepared.json"), payload_errors=relevant,
                  screenshots={p.stem:digest(p) for p in sorted(run.glob("*.jpg"))})
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("name")
    parser.add_argument("--workshop", type=Path, default=Path("E:/Steam/steamapps/workshop/content/394360"))
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", type=Path, metavar="ZIP")
    mode.add_argument("--preview", action="store_true", help="parse the fixture entirely in memory")
    args = parser.parse_args()
    require(re.fullmatch(r"probe-s[0-9]+", args.name), "Use a new probe-s<number> run name")
    controls = extract(args.workshop)
    if args.check:
        report = check(args.name, controls, args.check)
    elif args.preview:
        render(controls, "PREFLIGHT")
        report = controls
    else:
        built = build(args.name, controls)
        report = {k: built[k] for k in ("case", "tag", "actions", "marker", "profile", "limits")}
    print(json.dumps(report, indent=2, ensure_ascii=False))
