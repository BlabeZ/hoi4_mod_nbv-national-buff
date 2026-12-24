"""Validate the isolated D2/D3 logs without retaining a catalog of game objects.

python -B check_filters.py --out evidence/discovery-controls.json
python -B check_filters.py --replay evidence/discovery-controls.json
"""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re

from check_routes import BASE, PREFIX, require


DLC = "incorrect checksum for DLC"
TECH = "basic_machine_tools"
OOS = ("Token {} is a dynamic token, this can cause OOS depending on how it's used, "
       "please add it as a synchronized dynamic token to prevent OOS:es")
SCREENS = {"probe-d2": ("valid", "hidden", "tech", "flag"),
           "probe-d3": ("fixed", "mixed", "meta", "tech")}
EVIDENCE = BASE / "evidence/discovery-controls.json"


def compact(game, marker):
    """Only retain diagnostic lines, not the catalog of source names."""
    log = PREFIX.sub("", game.decode("utf-8-sig").replace("\r\n", "\n"))
    require(re.fullmatch(r"NBR_DONE_[a-f0-9]{32}", marker) and
            re.findall("^NBR_DONE_.*$", log, re.M) == [marker], "completion marker")
    return [line for line in log.splitlines()
            if line.startswith(("NBD_", "NBR_DONE_")) and not line.startswith("NBD_NAME ")]


def survey(game, samples):
    """Check uninterrupted numeric traversal before discarding unrelated names."""
    log = PREFIX.sub("", game.decode("utf-8-sig").replace("\r\n", "\n"))
    rows = [line.split(" ", 2) for line in log.splitlines() if line.startswith("NBD_NAME ")]
    bounds = re.findall(r"^NBD_RANGE (\d+) (\d+) (\d+)$", log, re.M)
    require(len(bounds) == 1, "missing or repeated survey bounds")
    lo, hi, span = map(int, bounds[0])
    require(0 < span < 25000 and hi - lo == span == len(rows)
            and rows[0][2] == "nbd_range_first", "survey bounds changed")
    hits = {}
    for index, (_, number, name) in enumerate(rows, lo):
        require(number == str(index), "nonconsecutive survey")
        if name in samples:
            require(name not in hits, "repeated control name")
            hits[name] = index
    return dict(first=lo, end_exclusive=hi, count=span, controls=hits)


def read_run(root):
    profile = root / "profile"
    m = json.loads((root/"prepared.json").read_text(encoding="utf-8-sig"))
    result = json.loads((profile/"result.json").read_text(encoding="utf-8-sig"))
    require(all(result[key] is True for key in (
        "process_stopped", "launcher_restored", "user_playset_unchanged", "completed",
        "ui_review", "review_done")), "incomplete UI test")
    require(Path(m["profile"]).resolve() == profile.resolve() == Path(result["profile"]).resolve(),
            "profile changed")
    require(result["version"] == "1.20.2.0" and result["tag"] == "GER"
            and result["failure"] is None and not result["dry_run"], "unexpected test version or state")
    event = (root/"fixture/events/nbr.txt").read_text(encoding="utf-8-sig")
    require(event.count(f'log = "{m["marker"]}"') == 1, "fixture marker changed")
    game = (profile/"logs/game.log").read_bytes()
    errors = (profile/"logs/error.log").read_bytes()
    error_lines = PREFIX.sub("", errors.decode("utf-8-sig").replace("\r\n", "\n")).splitlines()
    keys = m["keys"]["a"]
    if root.name == "probe-d2":
        require(event.count("text = { has_dynamic_modifier = { modifier = [NAME] } }") == 4
                and "text = { has_idea = [ITEM] }" in event
                and "array = global.technology value = nbd_key" in event, "mixed query changed")
        gate = (root/"a/common/dynamic_modifiers/nbd_a.txt").read_text(encoding="utf-8-sig")
        for field, flag, rate in [("dyn", "yes", "0.08"), ("off", "no", "0.39")]:
            require(f"{keys[field]} = {{ enable = {{ always = {flag} }} supply_consumption_factor = {rate} }}"
                    in gate.splitlines(), "dynamic control changed")
        hits = survey(game, {*keys.values(), m["control_flag"], TECH})
    else:
        require(root.name == "probe-d3" and "NBD_NAME " not in game.decode("utf-8-sig")
                and event.count("meta_effect = {") == 2
                and all(f"name = nbd_{key}" in event for key in ("compare", "variable", "meta", "techname"))
                and "activate_advisor = hjalmar_schacht" in event, "event controls changed")
        hits = None
    return dict(run=root.name, version=result["version"], game_log_sha256=sha256(game).hexdigest(),
                error_log_sha256=sha256(errors).hexdigest(), marker=m["marker"],
                lines=compact(game, m["marker"]), errors=error_lines,
                samples=keys, control_flag=m.get("control_flag"), survey=hits,
                screenshots={p.name: sha256(p.read_bytes()).hexdigest() for p in sorted(root.glob("*.jpg"))})


def validate_run(data, run):
    require(data["run"] == run and data["version"] == "1.20.2.0", "unexpected run")
    marker = data["marker"]
    require(re.fullmatch(r"NBR_DONE_[a-f0-9]{32}", marker)
            and data["lines"].count(marker) == 1, "completion marker")
    keys = list(data["samples"].values())
    if run == "probe-d2":
        keys.append(data["control_flag"])
    require(len(set(keys)) == len(keys) and all(re.fullmatch(r"nbd_[a-f0-9]{10}", k) for k in keys),
            "invalid control keys")
    images = data["screenshots"]
    require(set(images) == {name+".jpg" for name in SCREENS[run]}, "missing or extra screenshots")
    hashes = [data["game_log_sha256"], data["error_log_sha256"], *images.values()]
    require(len(set(hashes)) == len(hashes) and all(re.fullmatch("[0-9a-f]{64}", h) for h in hashes),
            "missing or duplicate file hash")


def filters(data):
    validate_run(data, "probe-d2")
    lines, keys = data["lines"], data["samples"]
    flag = data["control_flag"]
    band = data["survey"]
    first, end, count = (band[k] for k in ("first", "end_exclusive", "count"))
    hits = band["controls"]
    require(first > 0 and 0 < count == end-first < 25000
            and set(hits) == {keys[k] for k in ("normal", "hidden", "absent", "dyn", "off")} | {flag}
            and len(set(hits.values())) == len(hits)
            and all(first < i < end for i in hits.values()), "survey control mismatch")
    ideas = [keys[k] for k in ("normal", "hidden", "synced")]
    invalid = [TECH, flag, keys["dyn"]]
    expected = []
    for phase, value in (("base", "0.15000"), ("owned", "0.23000"),
                         ("partial", "0.19000"), ("clear", "0.15000")):
        expected.append(f"NBD_PHASE {phase} {value}")
        for field in ("dyn", "off"):
            expected.append(f"NBD_DYN {phase} {keys[field]} {int(phase == 'owned')}")
        if phase == "owned":
            expected.extend(f"NBD_FILTER {k} tech={int(k == TECH)} meta={int(k in ideas)}"
                            for k in ideas + invalid)
            expected.append(f"NBD_RANGE {first} {end} {count}")
    expected.append(data["marker"])
    expected.extend(f"NBD_CLICK {k} 0.15000" for k in ("valid", "hidden", "foreign", "flag"))
    require(lines == expected, "D2 query, phase, total or button sequence changed")
    anchors = ["nbd_range_first", "nbd_range_last"]
    warnings = anchors + [*ideas[:2], flag, keys["dyn"], keys["off"]] + anchors
    errors = [DLC, *(OOS.format(k) for k in warnings), "2 errors.", "============================="]
    errors.extend(f"memfile:1: has_idea: {k} is not A valid Idea" for k in invalid)
    require(data["errors"] == errors, "D2 invalid ideas or diagnostic lines changed")
    return dict(dynamic_queries=8, disabled_also_attached=True, clicks=4, idea_positives=3,
                invalid_idea_inputs=invalid, technology_hits=[TECH], unsynced_token_warnings=len(warnings),
                dlc_checksum_warnings=1)


def descriptions(data):
    validate_run(data, "probe-d3")
    lines, keys = data["lines"], data["samples"]
    require(data["errors"] == [DLC] and data["survey"] is None and data["control_flag"] is None,
            "D3 unexpected diagnostic or survey")
    # The final space comes from the empty GetTokenKey after the advisor's name.
    advisor = re.fullmatch(r"NBD_ADVISOR ([1-9]\d*) (亚尔马·沙赫特) ", lines[0])
    require(advisor and lines[1:] == [
        f"NBD_CHARACTER {advisor[1]} {advisor[2]}",
        f"NBD_SETUP {keys['synced']} {keys['noise']} {TECH} 0.15000",
        data["marker"], "NBD_OPEN 0.15000", "NBD_CLOSE 0.15000"],
        "D3 advisor, control names, event sequence or net total changed")
    return dict(advisor_id=int(advisor[1]), advisor_name=advisor[2], advisor_token_key="",
                setup_open_close_total="0.15000", dlc_checksum_warnings=1)


def replay(data):
    require(set(data) == {"d2", "d3"} and data["d2"]["marker"] != data["d3"]["marker"],
            "expected two separate runs")
    return dict(d2=filters(data["d2"]), d3=descriptions(data["d3"]),
                limits="Screenshot hashes identify files only. Displayed text requires visual review. "
                       "Offline replay checks retained diagnostics, not the original files.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--out", type=Path, help="save compact evidence from isolated D2 and D3 runs")
    mode.add_argument("--replay", type=Path, nargs="?", const=EVIDENCE, help="use compact evidence only")
    args = parser.parse_args()
    if args.replay:
        report = json.loads(args.replay.read_text(encoding="utf-8-sig"))
        result = replay(report["inputs"])
        require(result == report["summary"], "summary mismatch")
    else:
        inputs = {key: read_run(BASE/"runs"/("probe-"+key)) for key in ("d2", "d3")}
        result = replay(inputs)
        if args.out:
            args.out.write_text(json.dumps(dict(summary=result, inputs=inputs), ensure_ascii=False, indent=2)
                                + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(result, indent=2))
