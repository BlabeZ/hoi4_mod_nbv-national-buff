"""Recheck isolated profiles M1–M5. Source names in the screenshots are reviewed visually."""
from hashlib import sha256
import json
from pathlib import Path
import re

from build_bar import make_payload, navigation, ORDER
from check_routes import BASE, PREFIX, read, require, verify_inputs
from probe_mirror import CONTROLS, operation

EVIDENCE = BASE / "evidence"
DIST = BASE.parents[1] / "dist"
SHOTS = {
    1: ["reverse"],
    2: ["second"],
    3: ["empty", "outlook", "off", "bar"],
    4: ["mult"],
    5: ["index", "factor", "gain", "stability", "support", "command", "mult", "stale",
        "refreshed", "returned", "army", "politics", "plain"],
}
BAR = (3, 4, 5, 6, 229, 230)
BASELINE = "0.16200 0.00000 0.05000 0.05000 0.00000 -0.28500".split()
ACTIVE = "0.28800 0.20000 0.08000 0.11000 0.06000 -0.10100".split()


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def expected_pins():
    rows, _ = make_payload()
    old = navigation(rows)
    return [*BAR, *(i for group in ORDER for i, slot in old.items() if slot[0] == group)]


def validate(n, lines, errors, pins):
    expected = ["incorrect checksum for DLC"]
    if n <= 3:
        expected += [f"Operation: nbm_{key} has an outcome_chance of 0 but also has an outcome defined"
                     for key in ("read", "reverse")]
    require(errors == expected, f"M{n} unexpected diagnostics")
    if n <= 3:
        ordered = [
            "NBM_READ base 0.15000 0.15000 0.16200 0.16200",
            "NBM_READ nonzero 0.15000 0.15000 0.28200 0.28200",
            "NBM_READ zero 0.00000 0.00000 0.28200 0.28200",
            "READY",
        ]
        if n == 3:
            ordered.append("NBM_READ off 0.15000 0.15000 0.16200 0.16200")
    else:
        require(len(pins) == len(set(pins)) == 50, "bad reference index")
        def phase(name, cached, live):
            return [f"NBB_VALUE {name} {i} {a} {b}" for i, a, b in zip(BAR, cached, live, strict=True)]
        ordered = (phase("base", BASELINE, BASELINE) + phase("active", ACTIVE, ACTIVE)
                   + ["NBB_INDEX 50 22"] + [f"NBB_PIN {i}" for i in pins] + ["READY"]
                   + phase("stale", ACTIVE, BASELINE))
    require(lines == ordered, f"M{n} unexpected event order, value or click")


def check(n, pins):
    folder = f"probe-m{n}"
    root = BASE / "runs" / folder
    package = {4: BASE / "runs/bar/nbv-bar.zip",
               5: DIST / "NBV-Native-Bar-0.6.0.zip"}.get(n, DIST / "NBV-Native-Science-0.5.0.zip")
    meta, result, logs = verify_inputs(folder, package, 358)
    fix = root / "fixture"
    files = {p.relative_to(fix).as_posix(): digest(p) for p in sorted(fix.rglob("*")) if p.is_file()}
    require(files == meta["fixture"], f"M{n} fixture changed")
    require(("common/operations/nbm.txt" in files) == (n < 5), "unexpected operation definitions")
    if n < 5:
        expected = "".join(operation(k, *args, locked=k == "nbm_read", version=n)
                           for k, args in CONTROLS.items())
        require(read(fix / "common/operations/nbm.txt") == expected, f"M{n} operation fields changed")
    require(result["version"] == "1.20.2.0", "wrong build")
    require(json.loads(read(root / "profile/dlc_load.json")) ==
            {"enabled_mods": ["mod/light.mod", "mod/fixture.mod"], "disabled_dlcs": []}, "playset")
    for key, target in (("light", Path(meta["folder"])), ("fixture", fix)):
        descriptor = read(root / "profile/mod" / f"{key}.mod")
        require(re.findall(r'^path="([^"]+)"$', descriptor, re.M) == [target.as_posix()],
                f"M{n} wrong mod registration for {key}")
    mods = re.findall(r"Active Mod: (.*)", read(logs / "system.log"))
    require(sorted(mods) == ["NBV engine readout probe", "国家修正统计 · 原生读取（实验）"], "unexpected mods")
    data = PREFIX.sub("", read(logs / "game.log"))
    marker = meta["marker"]
    require(re.fullmatch("NBR_DONE_[a-f0-9]{32}", marker), "wrong marker")
    lines = [s if s != marker else "READY" for s in data.splitlines()
             if s.startswith(("NBR_DONE_", "NBM_", "NBB_"))]
    errors = [s for path in ("error.log", "text.log")
              for s in PREFIX.sub("", read(logs / path)).splitlines() if s.strip()]
    validate(n, lines, errors, pins)
    screenshots = {}
    for name in SHOTS[n]:
        src = root / f"{name}.jpg"
        dst = EVIDENCE / f"m{n}-{name}.jpg"
        require(digest(src) == digest(dst), f"wrong screenshot {dst.name}")
        screenshots[dst.name] = digest(dst)
    return dict(name=folder, pid=result["pid"], version=result["version"], files=len(meta["files"]),
                zip_sha256=digest(package), game_log_sha256=digest(logs / "game.log"),
                fixture_manifest_sha256=sha256(json.dumps(files, sort_keys=True).encode()).hexdigest(),
                marker=marker, log=lines, diagnostics=errors, screenshots=screenshots)


if __name__ == "__main__":
    ids = expected_pins()
    print(json.dumps([check(i, ids) for i in SHOTS], indent=2, ensure_ascii=False))
