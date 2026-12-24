"""Verify isolated discovery logs. Only synthetic test names leave this checker."""
import argparse
from hashlib import sha256
from itertools import combinations
import json
from pathlib import Path
import re
import sys

from check import BASE, PREFIX, read
from compare_band import classify, fixture_roots, observed_winner, pack_dirs
from probe_discovery import LOW, HIGH, RANGE, SURVEY, content_actions, idea


ROLES = "normal hidden absent synced shared dyn off reg noise".split()
DEFAULT_NAMES = {"a": "Discovery a", "b": "Discovery b"}
PHASES = {"base": "0.15000", "owned": "0.23000", "partial": "0.19000", "clear": "0.15000"}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def verify_reader(source, meta):
    packs = meta["keys"]
    require(set(packs) == {"a", "b"} and all(set(p) == set(ROLES) for p in packs.values()),
            "unexpected test roles")
    names = [key for pack in packs.values() for key in pack.values()]
    if "control_flag" in meta:
        names.extend([meta["control_flag"], "nbd_with_flag", "basic_machine_tools"])
    require(len(set(names)) == len(names), "overlapping fixture names")
    require(not any(name.casefold() in source.casefold() for name in names),
            "literal test key in reader")
    body = RANGE + SURVEY
    require(source == "nbd_reader = {\n" + body + "}\n" and
            sha256(body.encode()).hexdigest() == meta["reader_sha256"], "reader mismatch")


def replay(log, meta):
    """Return a JSON summary plus ephemeral index→name pairs for the offline check."""
    marker, order = meta["marker"], meta["order"]
    require(re.fullmatch(r"NBR_DONE_[a-f0-9]{32}", marker) and order in ("ab", "ba"),
            "unknown run marker or order")
    rows = [s for s in PREFIX.sub("", log).splitlines()
            if s.startswith(("NBD_PHASE", "NBD_RANGE", "NBD_NAME", "NBR_DONE_"))]
    phases = [f"NBD_PHASE {k} {v}" for k, v in PHASES.items()]
    require(len(rows) >= 7 and rows[:2] == phases[:2] and rows[-3:] == phases[2:] + [marker]
            and log.count(marker) == 1, "phase values, row order or marker mismatch")
    bounds = re.fullmatch(r"NBD_RANGE (\d+) (\d+) (\d+)", rows[2])
    require(bounds, "missing range")
    lo, hi, span = map(int, bounds.groups())
    require(0 < span < 25000 and hi - lo == span == len(rows) - 6, "range or row count mismatch")
    keys = {}
    for i, row in enumerate(rows[3:-3], lo):
        hit = re.fullmatch(rf"NBD_NAME {i} (\S+)", row)
        require(hit, f"unexpected index or empty key at {i}")
        keys[i] = hit[1]
    positions = {key: i for i, key in keys.items()}
    require(len(positions) == span and keys[lo] == LOW and HIGH not in positions,
            "non-unique names or broken interval boundaries")
    packs = meta["keys"]
    winner = observed_winner(packs, positions)
    for label, pack in packs.items():
        for role in ("normal", "hidden", "absent"):
            require(pack[role] in positions, f"missing {label}.{role}")
        for role in ("synced", "reg", "noise"):
            require(pack[role] not in positions, f"unexpected synchronized {label}.{role}")

    # A null index means outside this interval. It says nothing about ownership.
    def distribution(fields):
        return {role: {"name": key, "index": positions.get(key)} for role, key in fields.items()}

    dirs = pack_dirs(meta)
    band = "\n".join(rows[3:-3]) + "\n"
    shared = packs[winner]["shared"]
    masked = band.replace(f" {shared}\n", " <shared>\n")
    summary = dict(requested_order=order, pack_names=meta.get("pack_names", DEFAULT_NAMES), pack_dirs=dirs,
                   requested_mod_files=[f"mod/{dirs[p]}.mod" for p in order],
                   shared_winner=winner, shared_directory=dirs[winner], supply_consumption_factor=PHASES,
                   first=lo, end_exclusive=hi, rows=span, distinct=len(positions),
                   band_sha256=sha256(band.encode()).hexdigest(),
                   masked_band_sha256=sha256(masked.encode()).hexdigest(),
                   packs={label: distribution(pack) for label, pack in packs.items()})
    if "control_flag" in meta:
        summary["controls"] = distribution({"unowned_idea": "nbd_with_flag",
                                            "flag": meta["control_flag"]})
    return summary, keys


def check_order(summary, system_log):
    """Keep the system log's listing distinct from file precedence."""
    lines = PREFIX.sub("", system_log).splitlines()
    active = [s.removeprefix("Active Mod: ") for s in lines if s.startswith("Active Mod: ")]
    counts = [s for s in lines if s.startswith("Active Mod Count:")]
    require(counts == ["Active Mod Count: 4"] and len(active) == 4,
            "unexpected or incomplete active mod list")
    names = summary["pack_names"]
    labels = {name: label for label, name in names.items()}
    require(set(names) == {"a", "b"} and len(labels) == 2, "ambiguous display names")
    order = "".join(labels[s] for s in active if s in labels)
    require(order in ("ab", "ba"), "missing or ambiguous pair in system.log")
    requested = summary["requested_order"]
    winner = summary["shared_winner"]
    warnings = []
    if requested != order:
        warnings.append("Requested order differs from the system.log Active Mod listing.")
    if winner != requested[-1]:
        warnings.append("Observed shared marker differs from the last requested pack.")
    if winner != order[-1]:
        warnings.append("Observed shared marker differs from the last pack listed in system.log.")
    return dict(system_order=order, warnings=warnings)


def verify_completion(launch, result, marker):
    # A UI run ends via review.done. Its event marker still has to match the
    # prepared fixture and appear exactly once in game.log, checked separately.
    require(launch["ui_review"] == result["ui_review"] and isinstance(result["ui_review"], bool)
            and launch["marker"] == result["marker"],
            "launch mode or marker changed")
    if result["ui_review"] is True:
        require(result["review_done"] is True and result["marker"] in ("", None), "UI run not confirmed")
    else:
        require(result["marker_seen"] is True and result["marker"] == marker, "marker not confirmed")
    for key in ("profile", "version", "tag", "started", "pid", "process_start",
                "original_hash", "changed_hash", "playset_hash"):
        require(result[key] and result[key] == launch[key], "launch mismatch " + key)
    for key in ("process_stopped", "completed", "restored_before_exit",
                "launcher_restored", "user_playset_unchanged"):
        require(result[key] is True, "unconfirmed " + key)
    require(result["dry_run"] is False and not result["failure"] and result["tag"] == "GER",
            "wrong country or failed run")


def fixture_content(run, meta):
    """Bind file hashes to logical names regardless of physical pack directory."""
    manifest = {}
    for label, root in fixture_roots(run, meta):
        if label == "light":
            continue
        for path in root.rglob("*"):
            if not path.is_file() or path.name == "descriptor.mod":
                continue
            key = label + "/" + path.relative_to(root).as_posix()
            data = path.read_bytes()
            if key == "fixture/events/nbr.txt":
                data = data.replace(meta["marker"].encode(), b"<marker>")
            manifest[key] = sha256(data).hexdigest()
    content = json.dumps(manifest, sort_keys=True, separators=(",", ":")).encode()
    return dict(files=len(manifest), sha256=sha256(content).hexdigest())


def check_run(run):
    profile = run / "profile"
    meta = json.loads(read(run / "prepared.json"))
    result = json.loads(read(profile / "result.json"))
    launch = json.loads(read(profile / "launch.json"))
    verify_completion(launch, result, meta["marker"])
    require(Path(result["profile"]) == profile == Path(meta["profile"]), "wrong profile")
    backup = (profile / "launcher-settings.original.json").read_bytes()
    require(sha256(backup).hexdigest() == result["original_hash"].lower() and
            result["original_hash"] != result["changed_hash"] and
            json.loads(backup)["gameDataPath"] == "%USER_DOCUMENTS%/Paradox Interactive/Hearts of Iron IV",
            "launcher backup mismatch")
    dirs = pack_dirs(meta)
    mods = ["mod/light.mod", "mod/fixture.mod"] + [f"mod/{dirs[k]}.mod" for k in meta["order"]]
    dlc = (profile / "dlc_load.json").read_bytes()
    require(mods == meta["mods"] == json.loads(dlc)["enabled_mods"],
            "unexpected isolated mod order")
    for label, pack in meta["keys"].items():
        expected = meta.get("pack_names", DEFAULT_NAMES)[label]
        root = run / dirs[label]
        registration = profile / f"mod/{dirs[label]}.mod"
        require(re.findall(r'^path="([^"]+)"$', read(registration), re.M) == [root.as_posix()],
                "registration path mismatch " + label)
        for descriptor in (registration, root / "descriptor.mod"):
            require(re.findall(r'^name="([^"]+)"$', read(descriptor), re.M) == [expected],
                    "display name mismatch " + label)
        shared = root / "common/ideas/nbd_shared.txt"
        require(read(shared) == idea(pack["shared"], "0.11"), "shared fixture mismatch " + label)
    reader = run / "fixture/common/scripted_effects/nbd.txt"
    event = run / "fixture/events/nbr.txt"
    verify_reader(read(reader), meta)
    actions = read(event)
    require(actions.count(f'log = "{meta["marker"]}"') == actions.count("nbd_reader = yes") == 1,
            "event marker or reader call mismatch")
    for op, labels in (("add", "ab"), ("remove", "a"), ("remove", "b")):
        block = content_actions([meta["keys"][label] for label in labels], op)
        require(actions.count(block) == 1, "changed fixture actions " + op + labels)

    game_log = (profile / "logs/game.log").read_bytes()
    errors = (profile / "logs/error.log").read_bytes()
    system = (profile / "logs/system.log").read_bytes()
    summary, keys = replay(game_log.decode("utf-8-sig"), meta)
    summary.update(check_order(summary, system.decode("utf-8-sig")))
    summary["fixture_content"] = fixture_content(run, meta)
    cross = classify(run.parent / "game", run, keys)
    winner = summary["shared_winner"]
    shadow = dict(file="nbd_shared.txt", previous=meta["order"].replace(winner, ""), winner=winner)
    require(cross["shared_winner"] == winner and shadow in cross["shadowed_files"],
            "offline override mismatch")
    cross.pop("examples")
    summary["loose_files"] = cross
    summary["run"] = {k: result[k] for k in ("ui_review", "review_done", "version", "pid", "started", "finished",
                      "original_hash", "playset_hash", "marker_seen", "process_stopped",
                      "launcher_restored", "restored_before_exit", "user_playset_unchanged", "completed")}
    summary["run"].update(marker=meta["marker"], log_marker_verified=True)
    summary.update(reader_sha256=meta["reader_sha256"], literal_test_keys_in_reader=0,
                   game_log_sha256=sha256(game_log).hexdigest(), error_log_sha256=sha256(errors).hexdigest(),
                   system_log_sha256=sha256(system).hexdigest(), dlc_load_sha256=sha256(dlc).hexdigest(),
                   event_sha256=sha256(event.read_bytes()).hexdigest(),
                   result_sha256=sha256((profile / "result.json").read_bytes()).hexdigest())
    return summary


def compare(first, second):
    require(first["run"]["marker"] != second["run"]["marker"] and
            first["run"]["version"] == second["run"]["version"] and
            first["reader_sha256"] == second["reader_sha256"], "incomparable trials")
    changed = []
    same_names = True
    for pack in ("a", "b"):
        for role in ROLES:
            a, b = (report["packs"][pack][role] for report in (first, second))
            if a["index"] != b["index"]:
                changed.append(f"{pack}.{role}")
            if a["name"] != b["name"]:
                same_names = False
    requested_reversed = first["requested_order"] == second["requested_order"][::-1]
    system_reversed = first["system_order"] == second["system_order"][::-1]
    winner_changed = first["shared_winner"] != second["shared_winner"]
    paths_changed = first["pack_dirs"] != second["pack_dirs"]
    same_content = first["fixture_content"] == second["fixture_content"]
    warnings = []
    if requested_reversed and not system_reversed:
        warnings.append("The requested reversal did not reverse the system.log listing.")
    if requested_reversed and not winner_changed:
        warnings.append("The requested reversal did not change the observed shared-file winner.")
    if system_reversed and not winner_changed:
        warnings.append("The system.log listing reversed while the observed shared-file winner stayed the same.")
    if paths_changed:
        warnings.append("Directory and .mod filename changed together. Their effects cannot be separated.")
    return dict(requested_reversed=requested_reversed, system_reversed=system_reversed,
                winner_changed=winner_changed, warnings=warnings, same_reader=True,
                pack_dirs_changed=paths_changed, same_fixture_content=same_content,
                same_winning_directory=first["shared_directory"] == second["shared_directory"],
                same_indexed_names=first["band_sha256"] == second["band_sha256"],
                same_except_shared_name=first["masked_band_sha256"] == second["masked_band_sha256"],
                same_pack_names=first["pack_names"] == second["pack_names"],
                same_test_keys=same_names, same_flag_controls=("controls" in first) == ("controls" in second),
                row_delta=second["rows"] - first["rows"],
                roles_with_index_change=changed)


def comparisons(reports):
    require(len({report["run"]["marker"] for report in reports.values()}) == len(reports),
            "reused event marker")
    first = next(iter(reports))
    return {name: compare(reports[first], report) for name, report in reports.items() if name != first}


def path_comparisons(reports):
    """Match a path-swapped trial to its control with unchanged display names and order."""
    pairs = {}
    for (previous, control), (name, current) in combinations(reports.items(), 2):
        if control["pack_dirs"] == current["pack_dirs"]:
            continue
        if any(control[k] != current[k] for k in ("pack_names", "requested_order")):
            continue
        result = compare(control, current)
        require(result["same_fixture_content"], "fixture payload changed in path swap")
        pairs[f"{previous} vs {name}"] = result
    return pairs


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("names", nargs="*", default=["probe-d1", "probe-d2", "probe-d4", "probe-d5"])
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    if not (1 <= len(args.names) <= 4 and len(set(args.names)) == len(args.names)
            and all(re.fullmatch(r"[\w-]+", name) for name in args.names)):
        parser.error("expected one to four distinct run names")
    reports = {name: check_run(BASE / "runs" / name) for name in args.names}
    output = dict(runs=reports, baseline=args.names[0], comparisons=comparisons(reports),
                  path_comparisons=path_comparisons(reports),
                  fixture_hash_input="Logical a, b and fixture contents except descriptor.mod. "
                                     "The event completion marker is replaced with <marker>.",
                  band_hash_input="Timestamp-free NBD_NAME lines in logged order, UTF-8, LF after every line. "
                                  "The masked hash replaces the sole shared name with <shared>.",
                  limits="Single-player fixture only. Indices are observations, null means outside "
                         "this half-open interval. Names do not show ownership, type or enablement. "
                         "system_order denotes the Active Mod listing only. shared_winner is inferred "
                         "from the sole observed marker of the controlled file, not a general load order. "
                         "Diagnostic errors and UI behavior are outside this verification.")
    for prefix, group in (("", reports), (args.names[0] + " vs ", output["comparisons"]),
                          ("", output["path_comparisons"])):
        for name, report in group.items():
            for warning in report["warnings"]:
                label = prefix + name
                print(f"WARNING [{label}] {warning}", file=sys.stderr)
    data = json.dumps(output, indent=2, ensure_ascii=False) + "\n"
    if args.out:
        args.out.write_text(data, encoding="utf-8", newline="\n")
    else:
        print(data, end="")
