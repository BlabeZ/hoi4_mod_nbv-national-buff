"""Build audited source packs against effective mod stacks, without changing them."""
import argparse
from collections import Counter
import importlib
import json
from pathlib import Path

from build_source_bindings import DEFAULT_GAME, ROOT, digest
from major_mod_profiles import MARKERS, PROFILES, SOURCE_PROFILES, WORKSHOP
from mod_source_overlay import OverlayRoot
from validate_mod import ParseError, parse_script

DATA = ROOT / "tools/data/major-mods"
BUILDERS = (
    ("ideas", "build_source_bindings", {}),
    ("leaders", "build_leader_source_bindings", {}),
    ("advisors", "build_advisor_source_bindings", {"vanilla_evidence": False}),
    ("legacy_advisors", "build_legacy_idea_source_bindings", {}),
    ("doctrines_technologies", "build_doctrine_technology_source_bindings", {}),
    ("dynamic_decisions", "build_dynamic_source_bindings", {"vanilla_name_functions": False}),
    ("dynamic_variables", "build_dynamic_spirit_source_bindings", {"vanilla_name_functions": False}),
    ("ideologies", "build_ideology_source_bindings", {}),
    ("factions", "build_faction_source_bindings", {}),
    ("country_status", "build_special_source_bindings", {}),
)


def technology_ids(root):
    result = set()
    for path in (root / "common/technologies").glob("*.txt"):
        try:
            for outer in parse_script(path.read_text()):
                if outer.key == "technologies" and isinstance(outer.value, list):
                    result.update(node.key for node in outer.value if isinstance(node.value, list))
        except ParseError:
            continue
    return result


def build(profile, game, workshop):
    config = PROFILES[profile]
    layers = [game] + [workshop / ident for ident in config["ids"]]
    for path in layers:
        if not path.is_dir():
            raise FileNotFoundError(path)
    root = OverlayRoot(profile, layers)
    technologies = technology_ids(root)
    markers = {name: all(token in technologies for token in tokens) for name, tokens in MARKERS.items()}
    expected = {profile.split("_")[0]}
    if "_" in profile:
        expected.add(profile.split("_")[1])
    assert {name for name, present in markers.items() if present} == expected, (profile, markers)
    by_modifier, audits = {}, {}
    files = {}
    for label, module_name, options in BUILDERS:
        if label == "legacy_advisors" and profile not in {"kx", "kx_kxx"}:
            continue
        print(f"{profile}: {label}", flush=True)
        table = importlib.import_module(module_name).build(root, ROOT / "tools/data/metric-index.json", **options)
        for key, rows in table["by_modifier"].items():
            by_modifier.setdefault(key, []).extend(rows)
        for relative in table.get("source_files", {}):
            files[relative] = root.provenance(relative)
        audits[label] = dict(statistics=table.get("statistics"),
                            parse_failures=table.get("parse_failures", table.get("failures", [])),
                            excluded_by_reason=dict(Counter(row["reason"] for row in table.get("excluded", []))))
    # Labels are resolved from the actual stack. Flattening at build time avoids
    # collisions with another pack's source IDs; native dynamic labels remain live.
    names = root.localizations()
    from build_dynamic_source_bindings import source_display_names
    from build_source_bindings import number
    omitted = []
    for key, rows in by_modifier.items():
        accepted, identities = [], set()
        for row in rows:
            if not row.get("display_name_zh") and not row.get("native_dynamic_name"):
                try:
                    row.update(source_display_names(names, row["name_loc_key"]))
                except ValueError as error:
                    omitted.append(dict(key=key, id=row["id"], reason=str(error)))
                    continue
            identity = (row["source_type"], row["source_id"])
            if identity in identities:
                raise ValueError(f"Duplicate contribution: {profile}/{key}/{identity}")
            identities.add(identity)
            row["profile"] = profile
            row["source"]["layer"] = files[row["source"]["file"]]["layer"]
            accepted.append(row)
        by_modifier[key] = accepted
    rows = [row for entries in by_modifier.values() for row in entries]
    displayed = {row["key"] for row in json.loads((ROOT / "tools/data/display-layout.json").read_text(encoding="utf-8"))["records"]}
    result = dict(schema_version=1, profile=profile, title=config["title"],
                  layers=[dict(path=str(path), descriptor_sha256=digest(path / "descriptor.mod")
                               if (path / "descriptor.mod").exists() else None) for path in layers],
                  database_markers=markers, marker_tokens=MARKERS,
                  file_precedence="later layer replaces same file; replace_path removes lower-layer files",
                  replacements=root.replacements, source_files=files, audits=audits,
                  omitted_labels=omitted, by_modifier=by_modifier,
                  statistics=dict(binding_count=len(rows), covered_modifiers=sum(bool(rows) for rows in by_modifier.values()),
                                  displayed_covered_modifiers=sum(bool(rows) and key in displayed for key, rows in by_modifier.items()),
                                  binding_count_by_type=dict(Counter(row["source_type"] for row in rows))),
                  limitations=["Candidate source mappings are not an exhaustive decomposition of engine totals.",
                               "Conflicting IDs, conditional/ambiguous source values and unverified scope are omitted.",
                               "Dynamic values are live inputs; native daily modifier caches may lag.",
                               "Database markers identify the audited family, not every future version or third-party override."])
    DATA.mkdir(parents=True, exist_ok=True)
    (DATA / (profile + ".json")).write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(dict(profile=profile, **result["statistics"]), ensure_ascii=False), flush=True)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profiles", nargs="+", choices=PROFILES, default=SOURCE_PROFILES)
    parser.add_argument("--game-root", type=Path, default=DEFAULT_GAME)
    parser.add_argument("--workshop-root", type=Path, default=WORKSHOP)
    args = parser.parse_args()
    for profile in args.profiles:
        build(profile, args.game_root, args.workshop_root)
