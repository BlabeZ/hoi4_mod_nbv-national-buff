"""Offline, fixed-sample reference checks. Reads Workshop files only, never a player data source."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import sys

from probe import BASE, metrics

sys.path.insert(0, str(BASE.parents[1] / "nbv-national-buff" / "tools"))
from validate_mod import children, one, parse_script, scalar


EAW, KR, TNO = "1826643372", "1521695605", "2438003901"
YAK = "tech_yak_logistics_of_legend"
PROJECT = "sp_magical_supply_organisation"
MAGIC = "tech_magical_supply_organisation"
LOGISTICS, CIPHER = "tech_improved_logistics", "tech_improved_encryption"
INFRA = "military_infrastructure4"


def require(ok, why):
    if not ok:
        raise ValueError(why)


def branch(entries, *path):
    for key in path:
        entries = one(entries, key).value
        require(isinstance(entries, list), f"expected block {key}")
    return entries


def workshop_mod(root, workshop_id):
    folder = root / workshop_id
    hashes = {}

    def load(name):
        raw = (folder / name).read_bytes()
        hashes[name] = sha256(raw).hexdigest()
        return parse_script(raw.decode("utf-8-sig"), name)

    descriptor = load("descriptor.mod")
    paths = [item.value for item in children(descriptor, "replace_path") if item.value.startswith(
        ("common/technolog", "common/modifier_definitions", "common/special_projects", "history/countries"))]
    require("common/technologies" in paths, "review technology replacement")
    require(scalar(descriptor, "remote_file_id") in (None, workshop_id), "wrong workshop id")
    meta = {field: scalar(descriptor, field) for field in ("name", "version", "supported_version")}
    return load, dict(**meta, selected_replace_paths=paths, sha256=hashes, technologies={})


def technology(mod, source, entries, key, metrics_by_key, unit_scopes=()):
    """Only numeric modifiers on these samples. Fail on a new unclassified field."""
    node = one(branch(entries, "technologies"), key)
    body = node.value
    nested = {}
    country = {}
    skip = {"allow", "start_year", "research_cost", "folder", "path", "categories",
            "ai_will_do", "special_project_specialization", "xp_research_type",
            "xp_boost_cost", "xp_research_bonus"}
    for item in body:
        if item.key in skip:
            continue
        require(item.op == "=" and item.key not in country and item.key not in nested,
                f"ambiguous field {key}.{item.key}")
        if isinstance(item.value, list):
            require(item.key in unit_scopes, f"unknown scope {key}.{item.key}")
            values = {s.key: float(s.value) for s in item.value if s.op == "="}
            require(len(values) == len(item.value), "unrecognized nested item")
            nested[item.key] = values
        else:
            country[item.key] = float(item.value)
    allow = scalar(body, "allow", [])
    folder = scalar(body, "folder", [])
    info = dict(source=source, line=node.line, folder=scalar(folder, "name"),
                allow_always_no=scalar(allow, "always") == "no",
                country=country, country_count=len(country),
                metric_ids={k: metrics_by_key.get(k) for k in country},
                unit_scopes=nested, unit_modifier_count=sum(map(len, nested.values())))
    if scalar(body, "start_year") is not None:
        info["start_year"] = int(one(body, "start_year").value)
    if allow and not info["allow_always_no"]:
        info["allow"] = {s.key: s.value for s in allow}
    mod["technologies"][key] = info
    return info


def grant(effects):
    """A single direct grant, kept distinct from conditional prototype choices."""
    assigned = branch(effects, "set_technology")
    tech, = [s for s in assigned if s.key != "popup"]
    require(tech.value == "1", "unexpected grant level")
    require(one(effects, "custom_effect_tooltip").value == "tech_effect|" + tech.key,
            "project tooltip differs from grant")
    return dict(technology=tech.key, line=tech.line, effect_tooltip_matches=True)


def equestria(root, ids):
    read, mod = workshop_mod(root, EAW)
    file = "common/technologies/yak_tech.txt"
    yak = technology(mod, file, read(file), YAK, ids)
    require(yak["folder"] == "yak_folder", "race tree moved")
    file = "common/special_projects/projects/magical_projects.txt"
    project = one(read(file), PROJECT)
    guaranteed = grant(branch(project.value, "project_output", "country_effects"))
    require(guaranteed["technology"] == MAGIC, "unexpected regular research output")
    reward, = branch(project.value, "unique_prototype_rewards")
    choices = [grant(branch(option.value, "iteration_output", "country_effects"))
               for option in children(reward.value, "option")]
    require(len(choices) == 3, "review prototype rewards")
    mod["project"] = dict(key=PROJECT, source=file, line=project.line,
                          specialization=one(project.value, "specialization").value,
                          completion=guaranteed, prototype_options=choices)
    file = "common/technologies/special_projects_tech.txt"
    hidden = read(file)
    for record in [guaranteed, *choices]:
        tech = technology(mod, file, hidden, record["technology"], ids)
        require(tech["allow_always_no"] and tech["folder"] is None, "not hidden")
    return mod


def kaiserreich(root, ids):
    read, mod = workshop_mod(root, KR)
    file = "common/technologies/hidden.txt"
    hidden = read(file)
    script = "common/scripted_effects/00_hidden_tech_effects.txt"
    effects = read(script)
    for key in (LOGISTICS, CIPHER):
        tech = technology(mod, file, hidden, key, ids, ("logistics_company", "helicopter_transport"))
        require(tech["allow_always_no"] and tech["folder"] is None, "not hidden")
        wrapper = branch(effects, "enable_" + key, "custom_override_tooltip")
        assigned = one(branch(wrapper, "set_technology"), key)
        require(assigned.value == "1" and one(branch(wrapper, "tooltip"), "EFFECT").value ==
                "tech_effect|" + key, "hidden technology grant or tooltip changed")
        tech["grant"] = dict(effect="enable_" + key, source=script, line=assigned.line)
    require(mod["technologies"][LOGISTICS]["country_count"] == 0, "check unit-only control")
    return mod


def new_order(root, ids):
    read, mod = workshop_mod(root, TNO)
    file = "common/technologies/support.txt"
    tech = technology(mod, file, read(file), INFRA, ids)
    file = "common/modifier_definitions/TNO_economic_modifiers_definition.txt"
    definitions = read(file)
    custom = {}
    for key in ("military_expenditures_factor", "barracks_coverage_modifier"):
        entry = one(definitions, key)
        require(key in tech["country"] and scalar(entry.value, "category") == "country",
                "review country scope")
        custom[key] = dict(source=file, line=entry.line, value_type=scalar(entry.value, "value_type"),
                           category="country")
    tech["custom_modifiers"] = custom
    file = "history/countries/GER - Germany.txt"
    ger = read(file)
    granted = {item.key: item.line for block in children(ger, "set_technology") for item in block.value
               if item.key and re.fullmatch(r"military_infrastructure\d+", item.key) and item.value == "1"}
    # Check literal references elsewhere (including startup actions and scripted effects).
    # Neither file names nor the thousands of unrelated technology names are saved.
    mentions = {}
    folder = root / TNO
    needle = re.compile(rb"\b" + INFRA.encode("ascii") + rb"\b", re.I)
    count = 0
    for path in folder.rglob("*.txt"):
        if not path.is_file():
            continue
        count += 1
        raw = path.read_bytes()
        if INFRA.encode("ascii") in raw.lower():
            hits = [i for i, line in enumerate(raw.splitlines(), 1) if needle.search(line.split(b"#", 1)[0])]
            if hits:
                mentions[path.relative_to(folder).as_posix()] = hits
    mod["germany_history"] = dict(source=file, direct_grants=granted, target_directly_granted=INFRA in granted,
                                  txt_files_checked=count, target_literal_lines=dict(sorted(mentions.items())))
    return mod


def audit(root, payload):
    ids = {key: int(number) for number, key in metrics(payload)}
    require(len(ids) == 528, "check build and metric ids")
    return dict(mods={EAW: equestria(root, ids), KR: kaiserreich(root, ids), TNO: new_order(root, ids)},
                limits="Local loose files, selected samples only. Missing descriptor version or NBV metric "
                       "is null. Country and unit values are raw definition numbers, not verified net effects. "
                       "Prototype choices are separate from completion. German direct grants cover top-level "
                       "set_technology only. Literal line scan ignores text after # and cannot exclude runtime "
                       "grants from generated scripts, other mods, history dates, saves or engine code.")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("workshop", type=Path, help="local workshop/content/394360 directory")
    p.add_argument("--payload", type=Path, default=BASE / "runs/science/nbv-science")
    p.add_argument("--out", type=Path)
    args = p.parse_args()
    data = json.dumps(audit(args.workshop, args.payload), indent=2, ensure_ascii=False) + "\n"
    if args.out:
        args.out.write_text(data, encoding="utf-8", newline="\n")
    else:
        print(data, end="")
