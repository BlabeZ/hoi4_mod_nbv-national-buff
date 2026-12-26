"""Read-only checks for a fresh, isolated Paradox Launcher run. Never starts a process."""
import argparse
import json
from pathlib import Path
import re
import time

import build_achievement as ae
import build_current as base
import build_integrated as integrated
import build_topbar
from live_image import require
import release_target as target


def check_playset(profile, order):
    data = json.loads((profile / "dlc_load.json").read_bytes())
    require(data.get("disabled_dlcs") == [], "Missing or nonempty DLC exclusions")
    require(data.get("enabled_mods") == [f"mod/{m}.mod" for m in order], "Unexpected playset or order")
    names = []
    for item in order:
        folder = profile / "mod" / item
        entry = folder.with_suffix(".mod")
        require(folder.resolve() == folder and entry.resolve() == entry, "Redirected mod registration")
        registration = entry.read_text("utf-8-sig")
        descriptor = (folder / "descriptor.mod").read_text("utf-8-sig")
        # Launcher reformats registrations and expands their relative paths.
        for field in ("name", "version", "supported_version"):
            pattern = rf'(?m)^[ \t]*{field}[ \t]*=[ \t]*"([^"\n]+)"[ \t]*$'
            values = re.findall(pattern, registration)
            require(len(values) == 1 and values == re.findall(pattern, descriptor), f"Wrong {item} {field}")
            if field == "name":
                names.extend(values)
        paths = re.findall(r'(?m)^[ \t]*path[ \t]*=[ \t]*"([^"\n]+)"[ \t]*$', registration)
        require(paths in ([folder.as_posix()], [f"mod/{item}"]) and
                not re.search(r"(?m)^\s*(?:archive|remote_file_id|replace_path)\s*=", registration),
                f"Wrong source for {item}")
    return names


def content_root(game, game_source):
    """Use external data only for an explicit two-file stage, never a partial game copy."""
    if game_source is None:
        return game
    source = game_source.absolute()
    require(source.resolve(strict=True) == source and not source.is_relative_to(game.parent)
            and not game.parent.is_relative_to(source), "Invalid external game source")
    require({p.name for p in game.iterdir()} == {"hoi4.exe", "launcher-settings.json"},
            "--game-source requires only hoi4.exe and launcher-settings.json in game/")
    return source


def check_stage(root, edition, *, topbar=False, game_source=None):
    game, profile = root / "game", root / "profile"
    # --topbar is still accepted by earlier test commands. Both current packages
    # always use the topbar, including when the flag is omitted.
    if topbar or game_source is not None:
        require(edition in ("stats", "ae"), "--topbar or --game-source requires stats or ae")
    require(game.resolve() == game and profile.resolve() == profile, "Redirected isolation path")
    content = content_root(game, game_source)
    for path in (game / "launcher-settings.json", game / "hoi4.exe", profile / "dlc_load.json"):
        require(path.resolve(strict=True) == path, f"Redirected file: {path.name}")
    settings = json.loads((game / "launcher-settings.json").read_bytes())
    require(settings["rawVersion"] == target.VERSION and Path(settings["gameDataPath"]) == profile
            and (content / "hoi4_rev.txt").read_text().strip() == target.REVISION, "Wrong version or profile")
    if edition == "ae":
        program, order = ae.PROGRAM, [ae.RULE_MOD, base.MOD]
        require(target.digest(content / ae.RULE_PATH) == ae.ORIGINAL_RULES, "Changed base rules")
    elif edition == "stats":
        program, order = base.PROGRAM, [base.MOD]
    else:
        require(edition == "retail", "Unknown edition")
        program, order = target.RETAIL, []
    require(target.digest(game / "hoi4.exe") == program, "Wrong program")
    mods = check_playset(profile, order)
    for item in order:
        folder = profile / "mod" / item
        actual = {}
        for path in folder.rglob("*"):
            require(not path.is_symlink() and not path.is_junction(), "Redirected mod content")
            if path.is_file():
                actual[path.relative_to(profile).as_posix()] = path.read_bytes()
        prefix = f"mod/{item}/"
        if item == base.MOD:
            # Match the integrated builder's stock inputs. Regenerate the UI
            # independently of the distribution folder and its manifest.
            for path, expected in integrated.STOCK_GUI.items():
                ae.checked_file(content / path, expected)
            _, files = build_topbar.make_payload(content)
            payload = {prefix + k: v for k, v in files.items()}
        else:
            # Paradox may reformat .mod paths. check_playset has already
            # checked that registration against the in-folder descriptor.
            rules = ae.checked_file(profile / ae.RULE_FILE, ae.RULES)
            payload = {k: v for k, v in ae.plan(rules)[0].items() if k.startswith(prefix)}
        require(actual == payload, f"Changed files in {item}")
    return target.inventory(content), mods


def check_logs(logs, since_ns, names, mods):
    texts = []
    for name in ("system.log", "error.log"):
        path = logs / name
        require(path.resolve() == path and path.is_file() and path.stat().st_mtime_ns >= since_ns > 0,
                f"Missing or stale {name}")
        texts.append(path.read_text("utf-8-sig"))
    system, errors = texts
    require(re.findall(r"Active Mod Count:[ \t]*(\d+)", system) == [str(len(mods))]
            and re.findall(r"(?m)Active Mod:[ \t]*([^\n]+?)[ \t]*$", system) == mods, "Wrong active mods")
    return target.check_activation(names, system, errors)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path, help="Isolation directory containing game/ and profile/")
    parser.add_argument("edition", choices=("retail", "stats", "ae"),
                        help=f"Unmodified game, or {integrated.RELEASE} stats/ae with {base.RELEASE} program")
    parser.add_argument("--topbar", action="store_true",
                        help="Optional compatibility flag. stats and ae always verify the current topbar.")
    parser.add_argument("--game-source", type=Path,
                        help="Read-only game data root for stats or ae with a two-file game/ stage")
    parser.add_argument("--since-ns", type=int, help="Start value from the pre-launch check")
    args = parser.parse_args(argv)
    try:
        root = args.root.absolute()
        names, mods = check_stage(root, args.edition, topbar=args.topbar, game_source=args.game_source)
        logs = root / "profile/logs"
        if args.since_ns is None:
            require(not logs.exists(), "Use a new profile without prior game logs")
            print(f"Playset only. {len(names)} descriptors, {len(mods)} mods. Activation unknown.")
            print(f"--since-ns {time.time_ns()}")
        else:
            count = check_logs(logs, args.since_ns, names, mods)
            print(f"Game log only. {count} active DLC, {len(mods)} mods. No gameplay or timing verdict.")
    except (ValueError, OSError, KeyError, TypeError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
