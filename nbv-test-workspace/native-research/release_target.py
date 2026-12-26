"""Inventory checks for the current Windows release. Steam may record a launch time."""
from __future__ import annotations

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from zipfile import is_zipfile

from live_image import require

VERSION = "1.20.2.1"
REVISION = "0f3f565d9b77fba95875fef3912123864121fd50"
BUILD = 27391996
# Both inputs were matched with depot 394362 manifest 3370316893858469249
# and verified with Windows Authenticode before pinning.
RETAIL = "d4584fdaf6593ca08696715c8fb773a87bde28727c92b6b7f796c9b01aab16fe"
STEAM_API = "f1eb582e607a1e43cdb1654bfb7cb29ad46f6728b3fb89a14f7727e0e8daab69"
DAILY_PATH = "%USER_DOCUMENTS%/Paradox Interactive/Hearts of Iron IV"
INTEGRATED = ("dlc018_together_for_victory", "dlc020_death_or_dishonor",
              "dlc022_waking_the_tiger", "dlc023_man_the_guns")
# Depot 394361, manifest 1793113866903817206 contains the current versions
# of all 76 Famous Battleships files. A separate dlc004 descriptor can survive
# in an existing installation, but is not the source of the base game assets.
BATTLESHIPS = "Famous Battleships Unit Pack"
BATTLESHIPS_DIGEST = "cfd0082b7de8298bf5ac21af427c66d58d946112c18035707b7da026b96ac25a"
# Fixed independent inventory. A missing directory must not lower the bar.
APPIDS = {f"dlc{num:03}": app for num, app in enumerate((
    None, 460610, 460600, 460559, None, 460553, 460554, 460550, 460551, 460556,
    460555, 460557, 460558, 461800, None, None, None, None, None, 584141,
    None, 642010, None, None, None, 1086480, 1086481, 1206030, 1158100, 1317230,
    1317250, 1348660, 1579991, 1579992, 1348661, 1785140, 1880650, 1880660,
    2183930, 2280250, 2695150, 2786480, 2981720, 3152780, 3152840, 3152820,
    3152790, 3152800, 3796250, 3796260, 3796270, 3757310, 3796290, 4758590, 4758610,
)) if app is not None}


def digest(file: Path) -> str:
    with file.open("rb") as stream:
        h = sha256()
        for chunk in iter(lambda: stream.read(1 << 20), b""):
            h.update(chunk)
        return h.hexdigest()


def battleship_files():
    """The 76 base-depot assets corresponding to the former dlc004 payload."""
    yield "gfx/entities/_battleships_DLC.gfx"
    yield "gfx/entities/_units_battleships_DLC.asset"
    yield "interface/famous_battleships_2d.gfx"
    for tag in ("ENG", "FRA", "GER", "ITA", "USA"):
        for level in ("advanced", "improved"):
            yield f"gfx/interface/technologies/{tag}_{level}_battleship.dds"
    for tag in ("ENG", "FRA"):
        yield f"gfx/interface/technologies/{tag}_basic_battleship.dds"
    for tag in ("JAP", "SOV"):
        for suffix in ("", "2"):
            yield f"gfx/interface/technologies/{tag}_heavy_battleship{suffix}.dds"
    root = "gfx/models/units/ships/"
    yield root + "_battleships_DLC_animations.asset"
    for model, texture in (("bismarck", "Bismarck"), ("king_george_v", "king_george_battleship"),
                           ("littorio", "LITTORIO"), ("missouri", "Missouri_battleship"),
                           ("richelieu", "richelieu_battlehip"), ("soyuz", "sovsoyuz_battleship"),
                           ("yamato", "Yamato")):
        yield root + model + "_battleship.mesh"
        for action in ("attack", "death", "defend", "idle"):
            yield root + f"{model}_battleship_{action}.anim"
        for kind in ("diffuse", "normal", "specular"):
            yield root + f"{texture}_{kind}.dds"


def battleship_digest(game: Path):
    h = sha256()
    for name in sorted(battleship_files()):
        file = game / name
        require(file.is_file(), f"Missing base game content: {name}")
        h.update(name.encode() + b"\0" + bytes.fromhex(digest(file)))
    return h.hexdigest()


def inventory(game: Path) -> dict[str, str]:
    names = {}
    require(battleship_digest(game) == BATTLESHIPS_DIGEST, "Mismatch in base game battleship assets")
    for name in INTEGRATED:
        root = game / "integrated_dlc" / name
        require(root.is_dir() and any(p.is_file() and p.suffix != ".dlc" and p.stat().st_size
                                      for p in root.rglob("*")), f"Missing {name}")
    for path in sorted((game / "dlc").rglob("*.dlc")):
        key = path.stem
        require((key in APPIDS or key == "dlc004") and key not in names,
                f"Review unexpected or duplicate DLC {path}")
        data = path.read_text("utf-8-sig")
        values = dict(re.findall(r'(?m)^\s*(\w+)\s*=\s*"?([^"\r\n#]+?)"?\s*(?:#.*)?$', data))
        name = values.get("name")
        require(bool(name) and name not in names.values(), f"Missing or duplicate DLC name in {path}")
        if key == "dlc004":
            require(values.get("pdx_id") == "hoi4_0001" and name == BATTLESHIPS and "steam_id" not in values,
                    "Review unexpected dlc004 descriptor")
        else:
            require(int(values.get("steam_id", "0")) == APPIDS[key] and name != BATTLESHIPS,
                    f"Wrong app ID or name for {key}")
        field, = (x for x in ("archive", "path") if x in values)
        root = (game / values[field]).resolve()
        require(root.is_relative_to((game / "dlc").resolve()), f"External DLC path in {path}")
        if field == "archive":
            require(root.is_file() and is_zipfile(root), f"Missing or unreadable {root.name}")
        else:
            require(root.is_dir() and any(p.is_file() and p.suffix != ".dlc" and p.stat().st_size
                                          for p in root.rglob("*")), f"Empty payload for {key}")
        names[key] = name
    require(APPIDS.keys() <= names.keys(), f"Missing DLC {sorted(APPIDS.keys()-names.keys())}")
    return names


def check_files(game: Path, *, program=RETAIL):
    settings = json.loads((game / "launcher-settings.json").read_bytes())
    require(settings["rawVersion"] == VERSION and
            (game / "hoi4_rev.txt").read_text().strip() == REVISION, "Game release mismatch")
    require(settings["gameDataPath"] == DAILY_PATH, "Unexpected initial gameDataPath")
    require(digest(game / "hoi4.exe") == program, "Unrecognized game executable")
    require(digest(game / "steam_api64.dll") == STEAM_API, "Steam API mismatch")
    return inventory(game)


def check_base(game: Path, playset: Path, *, program=RETAIL):
    require(json.loads(playset.read_bytes()).get("disabled_dlcs") == [], "Check disabled DLC")
    return check_files(game, program=program)


def _steam_child():
    # Only run in the disposable directory containing the pinned Valve library.
    from ctypes import CDLL, c_bool, c_char_p, c_int, c_uint32, c_void_p
    api = Path.cwd() / "steam_api64.dll"
    require(digest(api) == STEAM_API and Path("steam_appid.txt").read_bytes() == b"394360", "Bad input")
    lib = CDLL(str(api))

    def method(name, result, *params):
        fn = getattr(lib, name)
        fn.argtypes, fn.restype = params, result
        return fn

    require(method("SteamAPI_Init", c_bool)(), "Steam client unavailable")
    try:
        user = method("SteamAPI_GetHSteamUser", c_int)()
        interface = method("SteamInternal_FindOrCreateUserInterface", c_void_p, c_int, c_char_p)
        utils = interface(user, b"SteamUtils009")
        require(utils and method("SteamAPI_ISteamUtils_GetAppID", c_uint32, c_void_p)(utils) == 394360,
                "Steam context is not HOI4")
        apps = interface(user, b"STEAMAPPS_INTERFACE_VERSION008")
        require(apps, "SteamApps unavailable")
        build = method("SteamAPI_ISteamApps_GetAppBuildId", c_int, c_void_p)(apps)
        installed = method("SteamAPI_ISteamApps_BIsDlcInstalled", c_bool, c_void_p, c_uint32)
        status = {k: installed(apps, v) for k, v in APPIDS.items()}
        print("NBV_RESULT=" + json.dumps(dict(build=build, installed=status)))
    finally:
        method("SteamAPI_Shutdown", None)()


def steam_inventory(library: Path):
    """Read installation flags. SteamAPI_Init can itself update Steam's LastPlayed."""
    data = library.read_bytes()
    require(sha256(data).hexdigest() == STEAM_API, "Steam API mismatch")
    with tempfile.TemporaryDirectory(prefix="nbv-steam-") as tmp:
        (Path(tmp) / "steam_api64.dll").write_bytes(data)
        (Path(tmp) / "steam_appid.txt").write_bytes(b"394360")
        # Never forward Steam's own diagnostic output, which may contain personal IDs.
        result = subprocess.run([sys.executable, "-B", "-E", "-s", str(Path(__file__).resolve()), "--steam-child"],
                                cwd=tmp, capture_output=True, timeout=30)
        require(result.returncode == 0, "Steam installation query failed")
        records = [json.loads(x.removeprefix(b"NBV_RESULT=")) for x in result.stdout.splitlines()
                   if x.startswith(b"NBV_RESULT=")]
        require(len(records) == 1, "Steam check did not return one result")
        return records[0]


def check_installed(state):
    require(state["build"] == BUILD, "Steam build mismatch")
    actual = state["installed"]
    required = APPIDS.keys()
    require(set(actual) == required, "Incomplete Steam DLC query")
    missing = sorted(k for k in required if actual[k] is not True)
    require(not missing, f"Steam did not confirm {len(missing)} DLC: {', '.join(missing)}")


def check_activation(names: dict[str, str], system_log: str, errors: str):
    """After inventory(), require every independent DLC exactly once in the new run."""
    require(names.keys() - {"dlc004"} == APPIDS.keys() and
            names.get("dlc004", BATTLESHIPS) == BATTLESHIPS and
            len(set(names.values())) == len(names), "Invalid expected DLC set")
    versions = re.findall(r"Version: Operation Postern v(\S+)", system_log)
    require(versions == [f"{VERSION}.{REVISION[:4]}"], "Missing, wrong or repeated game version")
    reported = re.findall(r"Active DLC Count:\s*(\d+)", system_log)
    active = Counter(active_names(system_log))
    expected = Counter(names[k] for k in APPIDS)
    # Count distinct independent packages, even if the log also lists the former dlc004.
    matched = len(expected.keys() & active.keys())
    coverage = f"{matched}/{len(APPIDS)} independent DLC"
    if "dlc004" in names and BATTLESHIPS in active:
        expected[BATTLESHIPS] = 1
    rows = sum(active.values())
    require(reported == [str(rows)] and active == expected,
            f"DLC activation differs, matched {coverage}, reported {reported}, rows {rows}, "
            f"missing {sorted(expected - active)}, extra or duplicate {sorted(active - expected)}")
    require(not re.search(r"(?im)^(?=.*\bdlc\b)(?=.*(?:checksum|invalid|ownership|unauthorized|failed)).*$",
                          errors), f"DLC verification warning, loaded {coverage}")
    return rows


def active_names(system_log):
    return re.findall(r"(?m)Active DLC:[ \t]*([^\r\n]+?)[ \t]*\r?$", system_log)


if __name__ == "__main__":
    if sys.argv[1:] == ["--steam-child"]:
        _steam_child()
    else:
        parser = argparse.ArgumentParser(description=__doc__)
        parser.add_argument("game", type=Path)
        parser.add_argument("playset", type=Path)
        parser.add_argument("--steam", action="store_true", help="Query Steam too. This can update LastPlayed.")
        args = parser.parse_args()
        try:
            names = check_base(args.game, args.playset)
            if args.steam:
                check_installed(steam_inventory(args.game / "steam_api64.dll"))
                print(f"Steam check OK. Check {len(APPIDS)} independent DLC in the isolated game log.")
            else:
                print(f"Local files only: {len(names)} descriptors, {len(APPIDS)} independent DLC. "
                      "Steam and in-game activation are unverified.")
        except (ValueError, OSError, KeyError, subprocess.TimeoutExpired) as exc:
            parser.error(str(exc))
