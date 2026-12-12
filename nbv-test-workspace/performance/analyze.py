"""Read timing markers without modifying run evidence; print a JSON summary."""
import argparse
from datetime import datetime, timedelta
import json
from pathlib import Path
import re

BASE = Path(__file__).resolve().parent


def analyze(prepared_path):
    prepared = json.loads(prepared_path.read_text(encoding="utf-8-sig"))
    path = Path(prepared["profile"]) / "logs/game.log"
    run_id = prepared["run_id"]
    markers = []
    failed_players = []
    player_passes = 0
    prior_time = None
    day_offset = 0
    for line in path.read_text(encoding="utf-8-sig", errors="replace").splitlines():
        # A script log can carry nested engine prefixes. The initial prefix may
        # belong to the enclosing event and precede this log by many seconds.
        prefix = line.split("NBV_PERF_", 1)[0]
        stamps = re.findall(r"\[(\d{2}:\d{2}:\d{2})\]", prefix)
        if not stamps:
            continue
        parsed = datetime.strptime(stamps[-1], "%H:%M:%S")
        second = parsed.hour * 3600 + parsed.minute * 60 + parsed.second
        if prior_time is not None and second < prior_time - 12 * 3600:
            day_offset += 86400
        prior_time = second
        if "NBV_PERF_PLAYER FAIL" in line:
            failed_players.append(line)
        if "NBV_PERF_PLAYER PASS" in line:
            player_passes += 1
        if "run=" + run_id not in line:
            continue
        match = re.search(r"NBV_PERF_(BOUNDARY|STAGE_READY|END)\b", line)
        if not match:
            continue
        stage = re.search(r"\bstage=(\S+)", line)
        game_stamps = re.findall(r"\[(\d{4})\.(\d{2})\.(\d{2})\.(\d{2})\]", prefix)
        game_hour = None
        if game_stamps:
            year, month, day, hour = map(int, game_stamps[-1])
            game_time = datetime(year, month, day) + timedelta(hours=hour)
            game_hour = game_time.toordinal() * 24 + game_time.hour
        markers.append({"kind": match.group(1), "stage": stage.group(1) if stage else None,
                        "wall_second": day_offset + second, "game_hour": game_hour, "line": line})
    stages = []
    for name in prepared["stages"]:
        boundary = next((m for m in markers if m["kind"] == "BOUNDARY" and m["stage"] == name), None)
        ready = next((m for m in markers if m["kind"] == "STAGE_READY" and m["stage"] == name), None)
        end = None
        if ready:
            end = next((m for m in markers[markers.index(ready) + 1:] if m["kind"] in ("BOUNDARY", "END")), None)
        seconds = end["wall_second"] - ready["wall_second"] if ready and end else None
        game_hours = end["game_hour"] - ready["game_hour"] if ready and end and ready["game_hour"] is not None and end["game_hour"] is not None else None
        stages.append({"stage": name, "scheduled_game_hours": prepared["phase_hours"], "game_hours": game_hours,
                       "stable_wall_seconds": seconds,
                       "switch_wall_seconds": ready["wall_second"] - boundary["wall_second"] if boundary and ready else None,
                       "game_hours_per_wall_second": game_hours / seconds if seconds and game_hours is not None else None,
                       "complete": seconds is not None})
    complete = all(s["complete"] for s in stages) and player_passes == 4 and not failed_players
    return {"run_id": run_id, "log": str(path), "complete": complete, "player_passes": player_passes,
            "player_failures": failed_players, "stages": stages, "markers": markers,
            "limits": "Wall-clock resolution is one second. Pauses, popups, loss of foreground and world events can confound timings. Confirm panel visibility separately."}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prepared", type=Path, default=BASE / "prepared.json")
    args = parser.parse_args()
    print(json.dumps(analyze(args.prepared), ensure_ascii=False, indent=2))
