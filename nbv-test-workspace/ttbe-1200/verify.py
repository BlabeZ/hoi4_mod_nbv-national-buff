"""Check both Chinese ROM probe runs. Print a compact JSON receipt on success."""
import argparse
from collections import Counter
from decimal import Decimal
from pathlib import Path
import hashlib
import json
import re

from prepare import MOD


def verify_opening_sources(tooltips, enabled, leader):
    """A correct total alone cannot prove its sources reached the tooltip."""
    expected = {
        3: [f"{leader}：机会主义者：+15.0%"],
        5: [f"{leader}：机会主义者：-5.0%"],
        12: [f"{leader}：机会主义者：-25.0%"],
    }
    if enabled:
        expected[3].append("有缺陷的民主 -10.0%")
        expected[5].append("卡罗尔二世的为君之道 -10.0%")
        expected.update({
            4: ["卡罗尔二世的为君之道 -0.05"],
            95: ["卡罗尔二世的为君之道 +15.0%"],
            102: ["新兴军工业 -10.0%"],
            160: ["新兴军工业 +15.0%"],
        })
    cells = {int(ident): re.sub(r"\x11.", "", text).splitlines()[1:]
             for ident, text in tooltips}
    for ident, sources in expected.items():
        lines = Counter(cells[ident])
        for source in sources:
            assert lines[source] == 1, (ident, source, cells[ident])
    return expected


def verify(profile, mode, game_version="1.20.0"):
    logs = profile / "logs"
    game = (logs / "game.log").read_text(encoding="utf-8-sig")
    system = (logs / "system.log").read_text(encoding="utf-8-sig")
    errors = (logs / "error.log").read_text(encoding="utf-8-sig", errors="backslashreplace")
    assert "TTBE_END" in game and re.findall(r"TTBE_DLC (\w+)", game) == [mode]
    load = json.loads((profile / "dlc_load.json").read_bytes())
    assert ("dlc/dlc054_to_the_bitter_end/dlc054.dlc" in load["disabled_dlcs"]) == (mode == "off")
    version = re.search(r"Version: (.*?) build time:", system).group(1)
    assert f"v{game_version}.0" in version, version
    assert not re.search(r"\bnbv[._a-z]|ttbe_(?:probe|native_format)", errors, re.I)
    active_mods = re.findall(r"Active Mod: (.+)", system)
    if game_version == "1.20.2":
        for name in ("NBV", "TTBE probe"):
            assert active_mods.count(name) == 1, (name, active_mods)
        assert len(active_mods) == len(load["enabled_mods"]), (active_mods, load)
    layout = json.loads((MOD / "tools/data/display-layout.json").read_bytes())["records"]
    totals = re.findall(r"TTBE_TOTAL (\d+) snapshot=([-+.\d]+) native=([-+.\d]+)", game)
    assert len(totals) == 559 and {int(i) for i, _, _ in totals} == set(range(1, 560))
    assert all(Decimal(snap) == Decimal(native) for _, snap, native in totals)
    assert re.findall(r"TTBE_PAGE selected=(\d+)", game) == list("123456")
    tooltips = re.findall(r"TTBE_TOOLTIP (\d+) (.*?) END_TOOLTIP", game, re.S)
    assert len(tooltips) == len(layout) == 528
    for (ident, text), row in zip(tooltips, layout):
        assert int(ident) == row["id"] and row["name"] in text.splitlines()[0], ident
        assert re.search(r"\d", text.splitlines()[0].split(row["name"], 1)[1]), ident
        assert "NBVSnapshotSource" not in text and "[?" not in text, ident
    leader = "格奥尔基·塔塔内斯库"
    if game_version == "1.20.2":
        leader, = re.findall(r"TTBE_LEADER (.+?) END_LEADER", game)
    opening_sources = verify_opening_sources(tooltips, mode == "on", leader)

    expected = dict(opening="-0.10" if mode == "on" else "0",
                    mobilization="0.50", training="-0.10", sov_removed="0")
    if game_version == "1.20.2":
        expected.update(weather_initial="0", weather_active="-0.10", weather_removed="0")
    if mode == "on":
        expected.update(frozen="-0.10", refreshed="-0.05", removed="0", tier2="0.02", cleared="0")
        if game_version == "1.20.2":
            expected.update(gusti_initial="0", gusti_frozen="0", gusti_hired="0.02", gusti_dismissed="0")
    samples = {}
    for phase, source, total, tooltip in re.findall(
            r"TTBE_SAMPLE (\w+) source=([-+.\d]+) total=([-+.\d]+) tooltip=(.*?) END_TEXT", game, re.S):
        assert phase not in samples and Decimal(source) == Decimal(expected[phase]), phase
        label = re.sub(r"\x11.", "", tooltip).strip()
        assert bool(label) == bool(Decimal(source)), phase
        samples[phase] = dict(source=source, total=total, tooltip=label)
    assert samples.keys() == expected.keys()
    if mode == "on":
        assert Decimal(samples["frozen"]["total"]) - Decimal(samples["opening"]["total"]) == Decimal(".05")
        assert Decimal(samples["tier2"]["total"]) - Decimal(samples["cleared"]["total"]) == Decimal(".02")
        if game_version == "1.20.2":
            original = Decimal(samples["gusti_initial"]["total"])
            assert Decimal(samples["gusti_frozen"]["total"]) == Decimal(samples["gusti_hired"]["total"]) == original + Decimal(".02")
            assert Decimal(samples["gusti_dismissed"]["total"]) == original
            gusti_row, = re.findall(r"TTBE_GUSTI_ROW (.*?) END_GUSTI_ROW", game, re.S)
            assert re.search(r"\+0\.020*%", samples["gusti_hired"]["tooltip"]), samples["gusti_hired"]
            assert samples["gusti_hired"]["tooltip"] in re.sub(r"\x11.", "", gusti_row)
    assert Decimal(samples["mobilization"]["total"]) - Decimal(samples["sov_removed"]["total"]) == Decimal(".5")
    if game_version == "1.20.2":
        native, = re.findall(r"TTBE_NATIVE_COMPLIANCE (.*?) END_NATIVE_COMPLIANCE", game, re.S)
        native = re.sub(r"\x11.", "", native)
        assert re.search(r"每日顺从度增长\s*[:：]\s*\+0\.020*%", native), native
        initial = Decimal(samples["weather_initial"]["total"])
        assert Decimal(samples["weather_active"]["total"]) == initial - Decimal(".10")
        assert Decimal(samples["weather_removed"]["total"]) == initial
        old_values = re.findall(r"TTBE_OLD_WEATHER (\w+) native=([-+.\d]+)", game)
        assert [phase for phase, _ in old_values] == ["initial", "active", "removed"]
        assert len({Decimal(value) for _, value in old_values}) == 1, old_values
    return dict(dlc=mode, system_lists_ttbe="Active DLC: To The Bitter End" in system, engine=version, matching_totals=len(totals), rendered_tooltips=len(tooltips),
                pages=6, samples=samples, opening_sources=opening_sources, active_mods=active_mods, error_log=errors.splitlines(),
                game_log_sha256=hashlib.sha256((logs / "game.log").read_bytes()).hexdigest())


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("enabled_profile", type=Path)
    cli.add_argument("disabled_profile", type=Path)
    cli.add_argument("--game-version", choices=("1.20.0", "1.20.2"), default="1.20.0")
    args = cli.parse_args()
    runs = [verify(args.enabled_profile, "on", args.game_version), verify(args.disabled_profile, "off", args.game_version)]
    mod_version = "0.1.17" if args.game_version == "1.20.0" else "0.1.18"
    print(json.dumps(dict(mod_version=mod_version, game_version=args.game_version, runs=runs), indent=2, ensure_ascii=False))
