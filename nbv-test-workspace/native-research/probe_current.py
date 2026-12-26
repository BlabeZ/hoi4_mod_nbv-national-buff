"""Generate or verify an isolated release probe. Never starts or installs a game."""
import argparse
import json
from pathlib import Path
import re

import build_current
import catalog_labels
import check_live
from check_live import plain
from live_image import require
from probe import put
import probe_live
import release_target as target

COUNT = 13
# The full 1.20.2.1 inventory fills 14 intelligence pages with this fixture.
# Cover all of them and verify wraparound against the first two pages.
PAGES = 16
# 597 stock rows, 13 intelligence samples and two precision samples. Read
# every slot, including the final gaps, and wrap twice in the unfiltered view.
BASE_ROWS = 597
LIST_PAGES = (BASE_ROWS + COUNT + 2 + 9) // 10 + 2


def catalogue(fix, stem, lang):
    keys = [f"{stem}_x{i:02}" for i in range(COUNT)]
    put(fix / "common/modifier_definitions/nbx.txt", "".join(
        f"{key} = {{ color_type = good value_type = percentage category = intelligence_agency }}\n"
        for key in keys))
    put(fix / "common/synchronized_dynamic_tokens/nbx.txt", "\n".join(keys) + "\n")
    labels = f'l_{lang}:\n {stem}_pos:0 "NBXPlus"\n {stem}_neg:0 "NBXMinus"\n'
    put(fix / f"localisation/{lang}/nbx_l_{lang}.yml", labels + "".join(
        f' {key}:0 "NBX-{i:02}"\n' for i, key in enumerate(keys)), True)
    effects = ""
    for affix, sign in (("pos", ""), ("neg", "-")):
        amounts = "".join(f"   {k} = {sign}0.{i+1:02}\n" for i, k in enumerate(keys))
        effects += (f" {stem}_{affix} = {{ allowed = {{ always = yes }} modifier = {{\n"
                    + amounts + " } }\n")
    put(fix / "common/ideas/nbx.txt", "ideas = { hidden_ideas = {\n" + effects + "} }\n")
    steps = [f"add_ideas = {stem}_pos", f"add_ideas = {stem}_neg", "nbx_open = yes",
             "set_variable = { nbx_kind = 6 }"]
    for page in range(PAGES):
        steps += [f"set_variable = {{ nbx_page = {page} }}",
                  f'log = "NBX BOOK {page} [?ROOT.NBVXBookX] ENDBOOK"']
        for i in range(10):
            steps += [f"set_variable = {{ nbx_slot = {i} }}", "nbx_choose = yes",
                      f'log = "NBX ROW {page} {i} <[?ROOT.NBVXCode{i}]> <[?ROOT.NBVXName{i}]> '
                      '<[?ROOT.NBVXCodeX]> <[?ROOT.NBVXCalcX]> <[?ROOT.NBVXStatX]> '
                      '<[?ROOT.NBVXPageX]> ENDNBX"', "nbx_list = yes"]
    steps += ["nbx_leave = yes", f"remove_ideas = {stem}_pos", f"remove_ideas = {stem}_neg"]
    steps += ["nbx_open = yes", "set_variable = { nbx_kind = 0 }"]
    for page in range(LIST_PAGES):
        steps += [f"set_variable = {{ nbx_page = {page} }}",
                  f'log = "NBX LIST {page} [?ROOT.NBVXBookX] ENDLIST"']
        for slot in range(10):
            steps.append(f'log = "NBX ITEM {page} {slot} <[?ROOT.NBVXCode{slot}]> '
                         f'<[?ROOT.NBVXName{slot}]> ENDITEM"')
    steps.append("nbx_leave = yes")
    return "\n".join(steps) + "\n"


def check_inventory(text, stem):
    books = re.findall(r"NBX LIST (\d+) (\d+) / (\d+) ENDLIST", text)
    total = LIST_PAGES - 2
    require(books == [(str(i), str(i % total + 1), str(total)) for i in range(LIST_PAGES)],
            "Unexpected unfiltered catalogue page count or order")
    slots = re.findall(r"NBX ITEM (\d+) (\d+) <([^<>\n]*)> <([^<>\n]*)> ENDITEM", text)
    require(len(slots) == LIST_PAGES * 10, "Missing or duplicate unfiltered slots")
    fixtures = {f"{stem}_x{i:02}" for i in range(COUNT)} | {stem + "_rate", stem + "_flat"}
    seen = {}
    for i, (page, slot, key, name) in enumerate(slots):
        require((int(page), int(slot)) == divmod(i, 10), "Wrong unfiltered slot order")
        if i >= total * 10:
            require((key, name) == slots[i % (total * 10)][2:], "Unstable wraparound label")
        elif i >= BASE_ROWS + len(fixtures):
            require(not key and not name, "Uncleared final slot")
        else:
            require(key and key not in seen, "Empty or duplicate modifier")
            seen[key] = name
    require(fixtures <= seen.keys(), "Missing unfiltered samples")
    stock = {k: v for k, v in seen.items() if k not in fixtures}
    invalid = [k for k, v in stock.items() if not v.strip() or v == k or v.startswith(("nbw_", "nbf_"))
               or re.search(r"\$[^$]+\$|\[\?[^]]+\]", v) or k.startswith(stem + "_")
               or catalog_labels.unsafe_title(v)]
    require(not invalid, f"Missing, unresolved or unsafe modifier labels: {invalid[:8]}")
    return dict(rows=len(stock), samples=len(fixtures), pages=total, wrap=2, untranslated=0)


def check_catalogue(text, stem):
    books = re.findall(r"NBX BOOK (\d+) (\d+) / (\d+) ENDBOOK", text)
    require(len(books) == PAGES, "Missing catalogue size")
    total = int(books[0][2])
    require(2 <= total <= PAGES - 2, "Incomplete catalogue test, review page count")
    require(books == [(str(i), str(i % total + 1), str(total)) for i in range(PAGES)],
            "Wrong catalogue page order")
    records = re.findall(r"NBX ROW (\d+) (\d+) <([^<>]*)> <([^<>]*)> <([^<>]*)> <([^<>]*)> "
                         r"<([^<>]*)> <(.*?)> ENDNBX", text, re.S)
    require([(int(x[0]), int(x[1])) for x in records] ==
            [(page, slot) for page in range(PAGES) for slot in range(10)], "Missing or duplicate slots")
    observed, mapping = set(), {}
    expected = {f"{stem}_x{i:02}": i for i in range(COUNT)}
    for p, s, key, name, picked, calc, count, lines in records:
        require(key == picked, "Click does not match visible slot")
        ident = (int(p) % total, s)
        fields = (key, name, picked, calc, count, lines)
        require(mapping.setdefault(ident, fields) == fields, "Wrong values on wraparound")
        if not key:
            require(not any(fields), "Stale data in an empty slot")
            continue
        if key not in expected or int(p) >= total:
            continue
        i = expected[key]
        require(key not in observed and name == f"NBX-{i:02}", "Wrong label or repeated modifier")
        require(plain(calc) == "0%" and count == "1 / 1", "Wrong total or detail count")
        require(sorted(plain(lines).splitlines()) == [f"NBXMinus: -{i+1}%", f"NBXPlus: +{i+1}%"],
                "Wrong zero-sum sources")
        observed.add(key)
    displayed = [fields[0] for fields in mapping.values()]
    visible = [key for key in displayed if key]
    require(len(set(visible)) == len(visible) and (len(visible)+9)//10 == total and
            displayed[:len(visible)] == visible, "Duplicate, missing or out-of-order rows")
    require(observed == expected.keys(), "Missing registered keys")
    return dict(registered=len(observed), pages=total, paired=len(observed))


def generate(root, player, lang, tag):
    return probe_live.prepare(root, player, lang, tag, version=build_current.RELEASE, catalogue=catalogue)


def require_preflight(root, names, lang):
    data = json.loads((root / "preflight.json").read_bytes())
    target.check_installed(data["steam"])
    require(data["game_program"] == build_current.PROGRAM and data["names"] == names and
            data["language"] == lang and data["marker"] == (root / "marker.txt").read_text("utf8").strip(),
            "Run does not match its preflight")
    return data["tag"]


def review(root, player, lang, names):
    requested = require_preflight(root, names, lang)
    profile = root / "profile"
    require(json.loads((profile / "dlc_load.json").read_bytes()).get("disabled_dlcs") == [],
            "A DLC was disabled")
    logs = profile / "logs"
    count = target.check_activation(names, (logs / "system.log").read_text("utf-8-sig"),
                                    (logs / "error.log").read_text("utf-8-sig"))
    report = check_live.check_run(root, player, lang, payload_builder=build_current.make_payload)
    require(report["country"] == requested, "Wrong country for this preflight")
    seed = (root / "fixture/common/modifier_definitions/nbx.txt").read_text("utf-8").split("_x00")[0]
    require(re.fullmatch(r"nbtest_[a-f0-9]{8}", seed), "Wrong isolated sample")
    text = (logs / "game.log").read_text("utf-8-sig")
    report["catalogue"] = check_catalogue(text, seed)
    report["inventory"] = check_inventory(text, seed)
    report["active_dlc"] = count
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("prepare", "review"))
    parser.add_argument("game", type=Path, help="Isolated copy with current NBV EXE, default profile path")
    parser.add_argument("run", type=Path)
    parser.add_argument("player", type=Path)
    parser.add_argument("--language", choices=("simp_chinese", "english"), default="simp_chinese")
    parser.add_argument("--tag", default="GER")
    args = parser.parse_args()
    args.game, args.run, args.player = (p.resolve() for p in (args.game, args.run, args.player))
    require(not args.run.is_relative_to(args.game), "Keep the run separate")
    require(not args.run.is_relative_to(args.player.parent.parent), "Keep probes outside the build")
    build_current.verify(args.player.parent.parent)
    require(args.player.name == build_current.MOD and args.player.parent.name == "mod", "Wrong player folder")
    if args.action == "prepare":
        require(not args.run.exists(), "Run folder already exists")
        names = target.check_files(args.game, program=build_current.PROGRAM)
        steam = target.steam_inventory(args.game / "steam_api64.dll")
        target.check_installed(steam)
        marker = generate(args.run, args.player, args.language, args.tag)
        target.check_base(args.game, args.run / "profile/dlc_load.json", program=build_current.PROGRAM)
        preflight = dict(steam=steam, game_program=build_current.PROGRAM, names=names, language=args.language,
                         marker=marker, tag=args.tag)
        with (args.run / "preflight.json").open("x", encoding="utf8") as out:
            json.dump(preflight, out, indent=2)
        print(marker)
    else:
        names = target.check_base(args.game, args.run / "profile/dlc_load.json", program=build_current.PROGRAM)
        print(json.dumps(review(args.run, args.player, args.language, names), ensure_ascii=False, indent=2))
