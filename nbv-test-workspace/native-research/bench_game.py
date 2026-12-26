"""Summarize external midnight samples from a 1936 GER HOI4 run.

The isolated benchmark adds the same on_daily_GER log line to both builds.
Each row records wall milliseconds, monotonic elapsed seconds, the two game
log timestamps, cumulative process CPU seconds and memory sizes in bytes.
This tool reads only the capture. It cannot measure frame rate or prove that
the game ran unpaused. Inspect the viewport, speed, log and long gaps too.
"""
import argparse
import csv
from hashlib import sha256
from io import StringIO
import json
import math
from pathlib import Path
from statistics import mean, median

FIELDS = "real,s,clock,day,cpu,private,ws".split(",")
MONTHS = (31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)


def summarize(data, processors, days=360):
    if processors <= 0 or days not in (180, 360):
        raise ValueError("Expected the logical processor count and 180 or 360 days")
    reader = csv.DictReader(StringIO(data.decode("utf-8-sig")))
    if reader.fieldnames != FIELDS:
        raise ValueError("Unexpected timing CSV header")
    records = list(reader)
    if len(records) < days + 1:
        raise ValueError(f"{days} full intervals need {days + 1} readings")
    times, cpu, private, ws = [], [], [], []
    dates = (f"1936.{month:02d}.{day:02d}.24" for month, size in enumerate(MONTHS, 1)
             for day in range(1, size + 1))
    for i, expected in zip(range(days + 1), dates):
        row = records[i]
        if None in row or not all(row.values()) or row["day"] != expected:
            raise ValueError(f"Missing, duplicated or invalid sample at {expected}")
        t, c = float(row["s"]), float(row["cpu"])
        if not (math.isfinite(t) and math.isfinite(c) and t >= 0 and c >= 0):
            raise ValueError(f"Invalid counters at {expected}")
        if i and (t <= times[-1] or c < cpu[-1]):
            raise ValueError(f"Non-monotonic counters at {expected}")
        times.append(t)
        cpu.append(c)
        private.append(int(row["private"]) / 2**20)
        ws.append(int(row["ws"]) / 2**20)
        if min(private[-1], ws[-1]) <= 0:
            raise ValueError(f"Invalid memory reading at {expected}")

    gaps = [b - a for a, b in zip(times, times[1:])]
    threshold = 3 * median(gaps)

    def window(start, end):
        dt = times[end] - times[start]
        intervals = gaps[start:end]
        memory = private[start:end + 1]
        return dict(days=end - start, begin=records[start]["day"], last=records[end]["day"],
                    secs=round(dt, 3), dps=round((end - start) / dt, 3),
                    maxGap=round(max(intervals), 3), minGap=round(min(intervals), 3),
                    medianGap=round(median(intervals), 3),
                    cpu=round((cpu[end] - cpu[start]) / dt / processors * 100, 2),
                    private=round(mean(memory), 2), maxPrivate=round(max(memory), 2),
                    ws=round(mean(ws[start:end + 1]), 2))

    return dict(samples=len(records), sha256=sha256(data).hexdigest(), processors=processors,
                portions=[window(i, i + 30) for i in range(0, days, 30)],
                full=[window(0, i) for i in range(180, days + 1, 180)],
                # Flag possible pauses for review. Never trim them out of the measurement.
                gaps_over_3x_median={records[i + 1]["day"]: round(v, 3)
                                     for i, v in enumerate(gaps) if v > threshold})


def compare_runs(runs):
    """Compare complete 360-day captures in acquisition order, retaining outliers.

    Windows in one game share the same campaign. Use complete runs for the
    primary comparison and keep the two adjacent pairs visible separately.
    """
    runs = tuple(runs)
    sequence = ("retail", "stats", "stats", "retail")
    if tuple(kind for kind, _ in runs) != sequence:
        raise ValueError("Expected retail, stats, stats, retail")
    data = [result for _, result in runs]
    if len({r["processors"] for r in data}) != 1 or len({r["sha256"] for r in data}) != 4:
        raise ValueError("Different machines or a repeated capture")
    for r in data:
        if (r["samples"] != 361 or [w["days"] for w in r["full"]] != [180, 360]
                or r["full"][1]["begin"] != "1936.01.01.24"
                or r["full"][1]["last"] != "1936.12.27.24"):
            raise ValueError("Need 361 consecutive measurements per run")

    def comparison(n):
        a, b, c, d = (r["full"][n] for r in data)
        def delta(ref, stats):
            return round(100 * (stats / ref - 1), 3)
        values = {}
        for metric in ("secs", "cpu", "private", "ws"):
            original, modded = (a[metric] + d[metric]) / 2, (b[metric] + c[metric]) / 2
            values[metric] = {"retail": round(original, 4), "stats": round(modded, 4),
                              "difference": round(modded - original, 4)}
        values["elapsed_change_pct"] = delta(a["secs"] + d["secs"], b["secs"] + c["secs"])
        values["paired_elapsed_change_pct"] = [delta(a["secs"], b["secs"]), delta(d["secs"], c["secs"])]
        return values

    return {"first_180": comparison(0), "all_360": comparison(1),
            "review": [i for i, r in enumerate(data, 1)
                       if r["gaps_over_3x_median"] or r.get("coalesced", 0)]}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv", type=Path)
    parser.add_argument("--processors", type=int, required=True)
    parser.add_argument("--days", type=int, choices=(180, 360), default=360)
    args = parser.parse_args()
    print(json.dumps(summarize(args.csv.read_bytes(), args.processors, args.days)))
