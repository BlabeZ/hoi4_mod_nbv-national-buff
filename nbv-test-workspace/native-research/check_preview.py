"""Bind the final technology preview trial to the exact tested ZIP and screenshots."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re

from check_routes import BASE, PREFIX, read, require, check
from probe_discovery import sample


def verify(lines, marker, name):
    """The cached list may change only at refresh. No unrelated selections."""
    tech = sample("research", name)
    headers = [
        "NBP_BEFORE 55 0.15000",
        "NBP_CACHED 55 0.15000 0.03000",
        "NBP_REFRESH 57 0.03000 0.03000",
    ]
    done = "NBP_RETURN 2 57 0.03000 0.03000"
    pending = "NBP_PENDING " + tech
    require(re.fullmatch("NBR_DONE_[a-f0-9]{32}", marker) and lines == headers + [
        marker, pending, pending, done, "NBP_PENDING basic_machine_tools", done
    ], "cache, preview selection or return mismatch")


def replay(data, marker, name):
    log = PREFIX.sub("", data.decode("utf-8-sig").replace("\r\n", "\n"))
    lines = [s for s in log.splitlines() if s.startswith(("NBP_", "NBR_DONE_"))]
    rows = lines[3:60]
    verify(lines[:3] + lines[60:], marker, name)
    parsed = [re.fullmatch(r"NBP_ROW (\d+) (\S+) (.*)", s) for s in rows]
    require(len(parsed) == 57 and all(r and int(r[1]) == i for i, r in enumerate(parsed)),
            "gap or unexpected technology count")
    by_key = {r[2]: (int(r[1]), r[3]) for r in parsed}
    key = sample("research", name)
    require(len(by_key) == 57 and sample("not_researched", name) not in by_key,
            "duplicate or unresearched technology")
    require(by_key.get(key) == (2, "物流调度试验") and by_key.get("basic_machine_tools") == (0, "基础机床"),
            "unexpected control position or localization")
    return dict(name=name, game_log_sha256=sha256(data).hexdigest(), marker=marker,
                lines=lines[:3]+lines[60:], selected=[rows[0], rows[2]], distinct_rows=len(by_key),
                negative_control=sample("not_researched", name), negative_control_seen=False,
                conflict_risk_messages=log.count("Something went wrong with the Conflict Risk stuff"))


def run(name, archive):
    require(re.fullmatch("probe-[a-zA-Z0-9_-]+", name), "invalid trial")
    root = BASE / "runs" / name
    meta = json.loads(read(root/"prepared.json"))
    require(meta["tech"] == sample("research", name) and meta["absent"] == sample("not_researched", name),
            "fixture key mismatch")
    for key in (meta["tech"], meta["absent"], "basic_machine_tools"):
        require(not any(key.encode() in (Path(meta["folder"])/k).read_bytes()
                        for k in meta["files"] if not k.endswith(".dds")), "test name in mod")
    report = check(name, archive, expected_files=357,
                   replay_log=lambda data, marker: replay(data, marker, name))
    report["zip_bytes"] = archive.stat().st_size
    report["screenshots"] = {stem: sha256((root/(stem+".jpg")).read_bytes()).hexdigest()
                             for stem in ("list","custom","basic","crosscheck")}
    report["visual_check"] = "Screenshot hashes only. Values in tooltips were checked by visual inspection."
    return report


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("name")
    p.add_argument("archive", type=Path)
    p.add_argument("--out", type=Path)
    args = p.parse_args()
    body = json.dumps(run(args.name,args.archive), ensure_ascii=False, indent=2) + "\n"
    if args.out:
        args.out.write_text(body, encoding="utf-8", newline="\n")
    else:
        print(body, end="")
