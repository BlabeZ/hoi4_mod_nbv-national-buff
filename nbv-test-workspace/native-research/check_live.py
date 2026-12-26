"""Verify the actual isolated 0.7 scripted runs. Only retain short conclusions."""
import argparse
from collections import Counter
from decimal import Decimal
import json
from pathlib import Path
import re

from build_live import make_payload
from live_image import require, sha256
from probe import metrics
from probe_live import KEYS, LABELS, TARGET

STAGES = ("before", "pair", "repeat", "four", "unsettled", "settled", "removed")
NUMBER = r"([+-]?\d+(?:\.\d+)?)(%?)"


def plain(text):
    return re.sub(r"\x11.|\x13\w+ ?", "", text).strip()


def as_value(text, fmt):
    match = re.match(NUMBER + r"(?:\s|$)", plain(text))
    require(match and bool(match[2]) == ("%" in fmt), f"Unexpected number or unit: {text!r}")
    return Decimal(match[1]) / (100 if fmt.count("%") == 1 else 1)


def keyed(records, expected, label):
    records = list(records)
    mapped = {k: tuple(data) for k, *data in records}
    require(len(records) == len(mapped) and set(mapped) == set(expected),
            f"{label}: missing, duplicate or unexpected records")
    return mapped


def check_samples(text, lang, tag):
    names = {k: labels[int(lang == "english")] for k, labels in LABELS.items()}
    rows = re.findall(r"NBL ROW (\w+) (\w+) ([\d.-]+) <(.*?)> ENDROW", text, re.S)
    samples = keyed((((step, k), Decimal(value), body) for step, k, value, body in rows),
                    [(step, k) for step in STAGES for k in KEYS], "sample")
    require(re.findall(r"NBL AGENCY (\w+) (\w+)", text) == [(s, "no") for s in STAGES],
            "Expected no agency throughout the sample")
    countries = re.findall(r"NBL COUNTRY (\w+) (\w+) (.+)", text)
    require([(s, k) for s, k, _ in countries] == [(s, tag) for s in STAGES], "Country changed")
    require(names["inactive"] not in text, "Disabled source was listed")
    require(re.findall(r"NBL UNKNOWN <(.*?)> ENDROW", text) == ["?"], "Unknown key not distinguished")
    require(samples["before", TARGET] == (Decimal(0), "—"), "Target not initially empty")
    for key in KEYS:
        before, original = samples["before", key]
        require(samples["before", key] == samples["removed", key], f"Removal failed: {key}")
        require(samples["repeat", key] == samples["pair", key], f"Unstable on repeat: {key}")
        require(samples["four", key] == samples["unsettled", key], f"Unsettled change leaked: {key}")
        for step in STAGES:
            amount, body = samples[step, key]
            if key == KEYS[-1] or step in ("before", "removed"):
                require((amount, body) == (before, original), f"Control changed: {key}")
                continue
            expected = Counter([] if original == "—" else plain(original).splitlines())
            expected.update([names["hidden"] + ": +5%",
                             names["plain"] + (": -3%" if step == "settled" else ": -5%")])
            if step not in ("pair", "repeat"):
                expected.update([names["visible"] + ": +17%", names["icon"] + ": -17%"])
            require(Counter(plain(body).splitlines()) == expected, f"Source error: {key} {step}")
            delta = Decimal("0.02") if step == "settled" else Decimal(0)
            require(amount == before + delta, f"Aggregate mismatch: {key} {step}")
    return {step: {"total": str(samples[step, TARGET][0]),
                   "lines": plain(samples[step, TARGET][1]).splitlines()} for step in STAGES}


def check_external_keys(text):
    records = re.findall(r"NBL EXTRA (\w+) (nbtest_[a-f0-9]{8}_(?:rate|flat)) ([\d.-]+) "
                         r"<(.*?)> <(.*?)> <(.*?)> ENDEXTRA", text)
    require(len(records) == 6 and len({r[1] for r in records}) == 2, "Missing new-key checks")
    observed = {}
    for step, key, raw, total, body, other in records:
        suffix = key.split("_")[-1]
        expected = ("+0.001%", "0.00001", "0%") if suffix == "rate" else ("-0.00017", "-0.00017", "0")
        require(other == "—", "Sources crossed country scopes")
        if step == "added":
            require((plain(total), raw, plain(body)) == (expected[0], expected[1], "NBV-Extra: " + expected[0]),
                    "Novel modifier or decimal precision failed")
            observed[suffix] = plain(body)
        else:
            require((raw, plain(total), body) == ("0.00000", expected[2], "—"), "Stale new-key data")
    require(Counter((s, k.split("_")[-1]) for s, k, *_ in records) ==
            Counter((s, k) for s in ("empty", "added", "removed") for k in ("rate", "flat")),
            "Bad new-key sample order or duplication")
    return observed


def check_registry(text, items, rows):
    ids = [i for i, _ in items]
    fmt = {str(row["id"]): row["fmt"] for row in rows}
    require(len(ids) == len(fmt) == 528 and set(ids) == set(fmt), "Registry mismatch")

    def read(phase):
        return keyed(re.findall(r"NBL " + phase + r" (\d+) ([\d.-]+) <(.*?)> END" + phase,
                                text, re.S), ids, phase)

    base, active, after, end = (read(k) for k in ("BASE", "CHECK", "AFTER", "END"))
    require(end == base, "Removing the controls must restore each prior total and source list")
    require(active == after, "Viewing entries changed the observed totals or sources")
    pins = re.findall(r"NBL PIN (\d+) (\d+) <(.*?)> ENDPIN", text, re.S)
    selected = keyed(((i, page, body) for page, i, body in pins), ids, "pins")
    pages = keyed(re.findall(r"NBL PAGE (\d+) (\d+ / \d+) <(.*?)> ENDPAGE", text, re.S), ids, "pages")
    panels = keyed(re.findall(r"NBL PANEL (\d+) <(.*?)> <(.*?)> ENDPANEL", text), ids, "panels")
    groups = Counter(page for page, _, _ in pins)
    require(set(groups) == set("123456"), "Not all six categories were exercised")

    # These particular untouched 1936 baselines are additive. Future fixtures
    # with caps should have separate expectations, never change the UI total.
    cancellations = {}
    for n, (i, key) in enumerate(items):
        value, body = active[i]
        raw, original = base[i]
        original_lines = [] if original == "—" else original.splitlines()
        contributions = [as_value(line.rsplit(": ", 1)[-1], fmt[i]) for line in original_lines]
        require(sum(contributions) == Decimal(raw), f"Initial contributions do not add up: {key}")
        if contributions and Decimal(raw) == 0:
            cancellations[key] = plain(original).splitlines()
        require(value == raw and selected[i][1] == body, f"Pin mismatch: {key}")
        lines = body.splitlines()
        require(pages[i] == (f"1 / {(len(lines) + 4) // 5}", "\n".join(lines[:5])),
                f"First page mismatch: {key}")
        for label, sign, expected in ((f"A{n // 24:02d}", "+", "0.01"), (f"B{n % 24:02d}", "-", "-0.01")):
            pair = [line for line in lines if f"NBV-{label}: " in line]
            require(len(pair) == 1, f"Wrong contributor: {label} for {key}")
            number = plain(pair[0]).split(": ", 1)[1]
            require(number.startswith(sign) and as_value(number, fmt[i]) == Decimal(expected),
                    f"Wrong amount: {key} {number}")
            lines.remove(pair[0])
        require(Counter(lines) == Counter(original_lines),
                f"Other sources changed: {key}")
        title, saved = panels[i]
        require(plain(title.rsplit("    ", 1)[-1]) and as_value(title.rsplit("    ", 1)[-1], fmt[i])
                == as_value(saved, fmt[i]) == Decimal(raw), f"Wrong panel amount: {key}")

    sums = re.findall(r"NBL SUM (\w+) (\d+) ([\d.-]+) <(.*?)> <(.*?)> <(.*?)> ENDSUM", text)
    matrix = keyed((((step, i), *fields) for step, i, *fields in sums),
                   [(step, i) for step in ("positive", "balanced") for i in ids], "totals")
    for (step, i), (raw, amount, saved, display) in matrix.items():
        require(as_value(amount, fmt[i]) == as_value(display, fmt[i]) == Decimal(raw) == Decimal(saved),
                f"Totals differ from game getter: {step} {i}")
        if step == "balanced":
            require(raw == base[i][0], f"Balanced total changed: {i}")

    return {"rows": len(ids), "categories": dict(sorted(groups.items())),
            "natural_nonempty": sum(body != "—" for _, body in base.values()),
            "natural_totals_checked": len(base), "natural_cancellations": cancellations,
            "pairs_with_zero_total": sum(Decimal(v) == 0 for v, _ in active.values()),
            "matched_signed_pairs": len(ids), "checked_totals_and_snapshots": len(matrix),
            "viewed_unchanged": len(after), "restored": len(end)}


def check_pages(text):
    all_lines = re.findall(r"NBL LONG <(.*?)> ENDLONG", text, re.S)
    require(len(all_lines) == 1, "Missing long-list sample")
    lines = all_lines[0].splitlines()
    require([plain(line) for line in lines] == [f"Test {i:02d}: +1%" for i in range(1, 13)],
            "Long-list sample did not contain exactly twelve entries")
    cursors = re.findall(r"NBL CURSOR (-?\d+) (\d+ / \d+) <(.*?)> ENDCURSOR", text, re.S)
    require([int(row[0]) for row in cursors] == [0, 1, 2, 3, -1, -2, -3, 200, -200], "Bad cursor test")
    for pos, count, page in cursors:
        index = int(pos) % 3
        require(count == f"{index+1} / 3" and page == "\n".join(lines[5*index:5*index+5]),
                f"Wrong page at {pos}")
    require(text.count("NBL SHORT 1 / 1 <—> ENDSHORT") == 1, "Cursor left a blank or stale page")
    return {"rows": len(lines), "pages": 3, "positions_checked": len(cursors), "short_after_long": True}


def check_run(root, player, lang, *, payload_builder=make_payload):
    profile = root / "profile"
    result = json.loads((profile / "result.json").read_bytes())
    tag = result["tag"]
    require(result["version"] == "1.20.2.1" and not result["dry_run"] and not result["failure"],
            "Expected a real run on the supported build")
    require(all(result[key] is True for key in ("completed", "launcher_restored", "process_stopped",
                                                 "restored_before_exit", "user_playset_unchanged")),
            "Incomplete run or restoration")
    require(result["marker_seen"] or (result["ui_review"] and result["review_done"]), "No completion")
    require(Path(result["profile"]).resolve() == profile.resolve(), "Wrong profile")
    marker = (root / "marker.txt").read_text(encoding="utf8").strip()
    require(re.fullmatch(r"NBL_DONE_[a-f0-9]{32}", marker), "Bad run marker")
    if result["marker_seen"]:
        require(result["marker"] == marker, "Wrong automatic completion marker")
    require(json.loads((profile / "dlc_load.json").read_bytes())["enabled_mods"] ==
            ["mod/live.mod", "mod/test.mod"], "Wrong isolated playset")
    for registration, folder in (("live", player), ("test", root / "fixture")):
        data = (profile / f"mod/{registration}.mod").read_text(encoding="utf-8-sig")
        require(f'path="{folder.resolve().as_posix()}"' in data, f"Wrong path: {registration}")
    rows, files = payload_builder()
    require({p.relative_to(player).as_posix(): p.read_bytes() for p in player.rglob("*") if p.is_file()}
            == files, "Mod differs from the current player build")
    raw_log = (profile / "logs/game.log").read_bytes()
    log = raw_log.decode("utf8").replace("\r\n", "\n")
    require(log.count(marker) == 1, "Missing or duplicate run marker")
    text, interaction = log.split(marker)
    errors = (profile / "logs/error.log").read_text(encoding="utf8").splitlines()
    warnings = []
    for line in errors:
        if "The game has loc key collisions" in line and lang == "english":
            collisions = (profile / "logs/text.log").read_text(encoding="utf8").splitlines()
            require(collisions and all("key: march_of_the_eagles," in line and
                    "la_resistance_preorder_bonus_l_english.yml" in line for line in collisions),
                    "Unexpected localization conflict")
            warnings.append("march_of_the_eagles (base game)")
        elif line.strip():
            raise ValueError(f"Unexpected error: {line}")
    buttons = re.findall(r"NBL BUTTON (\w+)", interaction)
    if buttons:
        require(buttons == ["clear", "long", "pair", "clear"], "Unexpected interaction sequence")
        require(interaction.count(f"NBL ROW cleared {TARGET} 0.00000 <—> ENDROW") == 2,
                "Manual removal failed")
    return {"country": tag, "language": lang, "pid": result["pid"], "started": result["started"],
            "game_log_sha256": sha256(raw_log).hexdigest(), "warnings": warnings,
            "no_agency": True, "sample": check_samples(text, lang, tag),
            "custom_keys": check_external_keys(text), "registry": check_registry(text, metrics(player), rows),
            "paging": check_pages(text), "fixture_buttons": buttons,
            "launcher_restored": True, "daily_playset_unchanged": True, "stopped": True}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("player", type=Path)
    parser.add_argument("--language", default="simp_chinese", choices=["simp_chinese", "english"])
    args = parser.parse_args()
    print(json.dumps(check_run(args.run, args.player, args.language), ensure_ascii=False, indent=2))
