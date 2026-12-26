"""Offline fixture timings of fixed totals and explicit modifier definitions.

The fixture does not load the game, expand engine-generated rows, or model the
cost of drawing the interface. Each sweep reads all fixed totals separately.
"""
import argparse
from collections import Counter
import json
from math import ceil
from pathlib import Path
from statistics import median

import check_catalog as catalog
from catalog_ui import EXISTING, GROUPS, SLOTS
from live_image import require
import release_target as target

SAMPLES = 21
REPEATS = 200
FIXED = 528


def timings(ns):
    """Each observation is one batch's elapsed nanoseconds divided by its repeat count."""
    require(ns and all(type(x) is int and x > 0 for x in ns), "Missing or invalid timing")
    return dict(median_us=median(ns) / 1000, p95_us=sorted(ns)[ceil(0.95 * len(ns)) - 1] / 1000)


def fixed_timings(samples):
    """Report one complete synthetic sweep in microseconds, not the cost per metric."""
    require(len(samples) == SAMPLES and
            all(s.get("base") == FIXED and s.get("iterations") == REPEATS for s in samples),
            "Incomplete fixed-metric benchmark")
    return dict(resolve_render=timings([s.get("fixed_ns") for s in samples]),
                render_only=timings([s.get("fixed_render_ns") for s in samples]))


def summarize(entries, samples):
    require(samples and all(s.get("iterations") == REPEATS for s in samples), "Wrong batch size")
    counts = Counter(d.group for d in entries if d.key not in EXISTING and d.group)
    counts[0] = sum(counts.values())
    groups = {}
    for index, (_, name) in enumerate(GROUPS):
        prefix = f"g{index}_"
        require(all(s.get(prefix + "rows") == counts[index] for s in samples), f"Wrong {name} count")
        keys = (prefix + "list_ns", prefix + "detail_ns")
        if not counts[index]:
            require(not any(k in s for s in samples for k in keys), f"Unexpected timing for empty {name}")
            continue
        groups[name] = dict(rows=counts[index], last_page_rows=(counts[index] - 1) % SLOTS + 1,
                            list=timings([s.get(keys[0]) for s in samples]),
                            detail=timings([s.get(keys[1]) for s in samples]))
    require("All" in groups, "No eligible rows for this profile")
    return groups


def measure(game, workshop):
    settings = json.loads((game / "launcher-settings.json").read_bytes())
    require(settings["rawVersion"] == target.VERSION and
            (game / "hoi4_rev.txt").read_text().strip() == target.REVISION, "Unexpected game revision")
    # Check input coverage only. The text layers do not establish in-game DLC activation.
    inventory = target.inventory(game)
    rows, payload = catalog.build.make_payload()
    require(len(rows) == len({r["key"] for r in rows}) == FIXED, "Incomplete or duplicate fixed totals")
    profiles = []
    for mod in (None, *catalog.DEFAULT_MODS):
        meta, _, entries, _, fingerprint = catalog.profile(game, workshop / str(mod) if mod else None)
        profiles.append(dict(name=meta.get("name", "Base"), workshop=mod, inputs_sha256=fingerprint,
                             definitions=len(entries), entries=list(entries.values()), samples=[]))
    with catalog.fixture() as exe:
        # Rotate profile order. Exclude the first round and all compilation / process startup costs.
        for n in range(SAMPLES + 1):
            start = n % len(profiles)
            for p in profiles[start:] + profiles[:start]:
                result = catalog.exercise(exe, rows, p["entries"], bench=True)
                if n:
                    p["samples"].append(result)
    for p in profiles:
        p["fixed"] = fixed_timings(p["samples"])
        p["groups"] = summarize(p.pop("entries"), p.pop("samples"))
    return dict(scope="offline-mock", game_started=False, release=catalog.build.RELEASE,
                version=target.VERSION, samples=SAMPLES, iterations=REPEATS,
                dlc_files=len(inventory), mod_bytes=sum(map(len, payload.values())),
                fixed_rows=FIXED, fixed_scenario="NBVCalc, one sweep of 528 totals, fixed entries first",
                statistic="median and nearest-rank p95 across batch means",
                scenario="explicit definitions only, previous from page one, first row on final page, empty groups omitted",
                list_properties=1 + 2 * SLOTS, detail_properties=5, profiles=profiles)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("game", type=Path)
    parser.add_argument("workshop", type=Path)
    args = parser.parse_args()
    print(json.dumps(measure(args.game, args.workshop), ensure_ascii=False, indent=2))
