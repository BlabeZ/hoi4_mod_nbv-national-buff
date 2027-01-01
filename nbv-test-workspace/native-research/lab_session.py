"""Developer-only launcher test session. Does not start a game or talk to Steam.

Only runs in the pinned local lab. The operator opens Steam and Paradox. A new
private profile and an independent copy of the three launcher trees exist for
the lifetime of this process. Restoration precedes validation and disposal.
The test policy about DLC warnings lives in the report, not in check_activation.
"""
import argparse
from collections import Counter
from contextlib import closing
import ctypes
from ctypes import wintypes
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
from uuid import uuid4

import build_achievement as ae
import build_current as base
import build_integrated as integrated
import build_topbar as topbar
import check_launcher_run as launch
import probe_current
import probe_live
import probe_overhaul
import release_target as target
from live_image import require

PROGRAM = {"ae": integrated.PROGRAM, "retail": target.RETAIL}
CASES = {
    "english": ("ae", "english", []),
    "chinese": ("ae", "simp_chinese", []),
    "vanilla": ("ae", "simp_chinese", []),
    "single": ("ae", "simp_chinese", []),
    "stock-ui": ("ae", "simp_chinese", []),
    "extra-ui": ("ae", "simp_chinese", []),
    "gate-tech": ("ae", "simp_chinese", []),
    "gate-custom": ("ae", "simp_chinese", []),
    "kr": ("ae", "english", [1521695605]),
    "eaw": ("ae", "english", [1826643372]),
    "tno": ("ae", "simp_chinese", [2438003901, 2243912940]),
    "cw": ("ae", "english", [3297046215]),
    "cw-control": ("retail", "english", [3297046215]),
    "eaw-control": ("retail", "english", [1826643372]),
    "tno-control": ("retail", "simp_chinese", [2438003901, 2243912940]),
    "single-tno-en": ("ae", "english", [2438003901]),
    "retail": ("retail", "simp_chinese", []),
    "timing": ("ae", "simp_chinese", []),
    "fallback": ("retail", "simp_chinese", []),
    "managed-off": ("retail", "simp_chinese", []),
    "disabled": ("ae", "simp_chinese", []),
}
for _kind in ("kr", "eaw", "cw", "tno"):
    CASES["single-" + _kind] = CASES[_kind]
# Keep the local registrations in the test playset so "off" cannot pass by
# removing the mod. Neither case installs the optional timing script.
OFF_CASES = dict.fromkeys(("fallback", "disabled"), (base.MOD,))
GAME_PROGRAM = "5245fe84a08de146b5dfce40814d2b71d0a2d4ed15e30168730e22fb9645a751"
GAME_SETTINGS = "bfc6dc4c3ffa10cef4db1ab36be866c8190918e44b7b2003e8b55f14b8361678"
GAME = Path("E:/Steam/steamapps/common/Hearts of Iron IV")
APPS = GAME.parents[1]
ACF = APPS / "appmanifest_394360.acf"
WORKSHOP = APPS / "workshop/content/394360"
PROCESSES = {"hoi4.exe", "paradox launcher.exe", "dowser.exe", "bootstrapper-v2.exe", "cpatch.exe"}
digest = target.digest


def emit(**fields):
    print(json.dumps(fields, ensure_ascii=False), flush=True)


def plain(path):
    require(path.is_absolute() and path.resolve(strict=True) == path and not path.is_symlink()
            and not path.is_junction(), "Redirected path: " + str(path))
    return path


def entries(root):
    plain(root)
    for item in root.rglob("*"):
        require(not item.is_symlink() and not item.is_junction()
                and not item.lstat().st_file_attributes & 0x400, "Unexpected link: " + str(item))
        if item.is_file():
            yield item


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf8", newline="\n") as stream:
        stream.write(text)


def save(path, obj):
    write(path, json.dumps(obj, ensure_ascii=False, indent=1))


def read(path):
    return json.loads(plain(path).read_bytes())


def filemap(root):
    return {p.relative_to(root).as_posix(): digest(p) for p in entries(root)}


def active():
    """Names and IDs only. Never access an application's memory or input."""
    class Entry(ctypes.Structure):
        _fields_ = [("size", wintypes.DWORD), ("usage", wintypes.DWORD),
                    ("pid", wintypes.DWORD), ("heap", ctypes.c_size_t),
                    ("module", wintypes.DWORD), ("threads", wintypes.DWORD),
                    ("parent", wintypes.DWORD), ("priority", wintypes.LONG),
                    ("flags", wintypes.DWORD), ("name", wintypes.WCHAR * 260)]
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    k.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
    k.CloseHandle.argtypes = [wintypes.HANDLE]
    for f in (k.Process32FirstW, k.Process32NextW):
        f.argtypes = [wintypes.HANDLE, ctypes.POINTER(Entry)]
        f.restype = wintypes.BOOL
    found = {}
    h = k.CreateToolhelp32Snapshot(2, 0)
    require(h not in (None, ctypes.c_void_p(-1).value), "Cannot check active games")
    try:
        item = Entry()
        item.size = ctypes.sizeof(item)
        require(k.Process32FirstW(h, ctypes.byref(item)), "Cannot list processes")
        while True:
            name = item.name.lower()
            if name in PROCESSES:
                found[item.pid] = name
            if not k.Process32NextW(h, ctypes.byref(item)):
                require(ctypes.get_last_error() == 18, "Incomplete process list")
                break
    finally:
        k.CloseHandle(h)
    return found


def launcher_roots():
    local, roam = (Path(os.environ[k]) / "Paradox Interactive" for k in ("LOCALAPPDATA", "APPDATA"))
    owned = Path(os.environ["LOCALAPPDATA"]) / "Programs/Paradox Interactive/launcher"
    require(Path((local / "launcherpath").read_text("utf-8-sig").strip()) == owned,
            "Review launcher installation")
    return [plain(p) for p in (local / "launcher-v2", roam / "launcher-v2", owned)]


def daily_files(daily):
    require(daily == Path.home() / "Documents/Paradox Interactive/Hearts of Iron IV", "Review daily root")
    plain(daily)
    items = {p for p in daily.iterdir() if p.is_file()}
    # Keep pre-existing user junctions out of the file walk, including harmony15.
    mods = plain(daily / "mod")
    items.update(mods.glob("*.mod"))
    for child in mods.iterdir():
        if child.is_dir() and not child.is_junction() and not child.is_symlink():
            items.update(entries(child))
    for folder in ("save games", "playsets_backup", "playlists"):
        items.update(entries(daily / folder))
    items.update(daily / "logs" / name for name in ("system.log", "error.log"))
    items.update(GAME / name for name in ("hoi4.exe", "launcher-settings.json", "hoi4_rev.txt"))
    items.update(GAME.glob("steam_api64*.dll"))
    items.update([ACF, Path(os.environ["LOCALAPPDATA"]) / "Paradox Interactive/launcherpath"])
    return {str(p): digest(plain(p)) for p in sorted(items)}


def registrations(daily):
    all_mods = sorted((daily / "mod").glob("*.mod"))
    wg = [m for m in all_mods if re.fullmatch("ugc_[0-9]+", m.stem)]
    links = []
    for item in all_mods:
        match = re.search(r'(?m)^\s*path\s*=\s*"[^"]*?394360[\\/](\d+)[\\/]?"',
                          item.read_text("utf-8-sig", errors="replace"))
        if match:
            links.append(match[1])
    require(len(wg) == len(links) == len(set(links)), "Review Workshop registrations")
    return {"total": len(all_mods), "workshop": len(links), "duplicates": 0}


def preflight(daily):
    require(os.name == "nt" and not active(), "Close the existing game and launcher before testing")
    require(digest(plain(GAME / "hoi4.exe")) == GAME_PROGRAM
            and digest(plain(GAME / "launcher-settings.json")) == GAME_SETTINGS, "Review daily files")
    conf = read(GAME / "launcher-settings.json")
    require(conf["gameDataPath"] == target.DAILY_PATH and conf["rawVersion"] == target.VERSION
            and (GAME / "hoi4_rev.txt").read_text().strip() == target.REVISION, "Wrong path/version")
    require(re.findall(r'"buildid"\s+"(\d+)"', ACF.read_text("utf-8-sig")) == [str(target.BUILD)],
            "Non-target build")
    require(read(daily / "dlc_load.json")["disabled_dlcs"] == [], "DLC disabled")
    require(not any(daily.glob("launcher-v2.sqlite-*")), "Open launcher database")
    require(digest(GAME / ae.RULE_PATH) == ae.ORIGINAL_RULES, "Review vanilla achievement rules")
    names = target.inventory(GAME)
    require(len(names.keys() - {"dlc004"}) == len(target.APPIDS) == 44, "Inventory changed")
    return conf, names, registrations(daily)


def workshop_index(con):
    """Require a unique canonical registration, item and folder per installed row."""
    rows = con.execute("""select steamId,gameRegistryId,dirPath from mods
                          where source='steam' and status='ready_to_play'""").fetchall()
    result = {}
    for item, reg, path in rows:
        item = str(item)
        require(re.fullmatch(r"[1-9][0-9]*", item) and reg == f"mod/ugc_{item}.mod"
                and reg not in result and Path(path) == WORKSHOP / item,
                "Invalid or duplicate Workshop registration")
        result[reg] = item
    return result


def seed_workshop(profile, daily, con):
    # Missing .mod files make the launcher rediscover existing installed rows.
    # Copy registrations only. Do not add Workshop items to the test playset.
    index = workshop_index(con)
    paths = {f"mod/{p.name}" for p in plain(daily / "mod").glob("ugc_*.mod")}
    require(paths == set(index), "Unmatched Workshop registration")
    for reg, item in index.items():
        source, dest = plain(daily / reg), profile / reg
        body = source.read_bytes()
        text = body.decode("utf-8-sig")
        folders = re.findall(r'(?m)^\s*path\s*=\s*"([^"]+)"', text)
        remote = re.findall(r'(?m)^\s*remote_file_id\s*=\s*"?(\d+)', text)
        require(len(folders) == 1 and Path(folders[0]) == WORKSHOP / item
                and (remote == [item] or (not remote and item == topbar.layout.EAW)),
                "Mismatched Workshop descriptor: " + reg)
        with dest.open("xb") as stream:
            stream.write(body)
        shutil.copystat(source, dest)
        require(digest(plain(dest)) == digest(source), "Workshop registration changed: " + reg)
    require(registrations(profile)["workshop"] == len(index), "Incomplete Workshop registrations")
    # One daily entry can still be marked new. Suppress the import prompt in
    # the private database without changing the player's subscriptions.
    con.execute("update mods set isNew=0 where source='steam'")


def seed_database(profile, daily, selected, kind):
    off = kind in OFF_CASES
    if off:
        require(tuple(selected) == OFF_CASES[kind], "Wrong disabled registrations")
    db = profile / "launcher-v2.sqlite"
    shutil.copy2(plain(daily / db.name), db)
    now = int(time.time() * 1000)
    with closing(sqlite3.connect(db)) as con, con:
        con.execute("PRAGMA foreign_keys=ON")
        for table in ("playsets_mods", "playsets_dlcs", "playsets", "mods_dependencies"):
            con.execute(f"delete from {table}")
        con.execute("delete from mods where source<>'steam' or status<>'ready_to_play'")
        require(con.execute("select count(*) from mods").fetchone()[0] == registrations(daily)["workshop"],
                "Unexpected workshop profile")
        # Keep all existing rows and registrations paired even for a single-mod
        # playset. Otherwise Steam metadata refresh races launcher rediscovery.
        seed_workshop(profile, daily, con)
        playset = str(uuid4())
        con.execute("""insert into playsets (id,name,isActive,loadOrder,createdOn,updatedOn,
                     syncState,lastUsedAt,description) values (?,?,1,'custom',?,?,'NOT_ELIGIBLE',?,'')""",
                    (playset, "NBV " + kind, now, now, now))
        names, ids = [], []
        for pos, item in enumerate(selected):
            reg = f"mod/{item}.mod"
            if item.startswith("ugc_"):
                rows = con.execute("select id,displayName,dirPath from mods where gameRegistryId=?",
                                   (reg,)).fetchall()
                require(len(rows) == 1 and Path(rows[0][2]) == WORKSHOP / item[4:], "Wrong Workshop path")
                mid, name, _ = rows[0]
                require(digest(profile / reg) == digest(plain(daily / reg)), "Changed Workshop registration")
            else:
                folder = profile / ("NBV/active" if kind == "managed-off" else "mod") / item
                desc = (folder / "descriptor.mod").read_text("utf-8-sig")
                name = re.findall(r'(?m)^name\s*=\s*"([^"]+)"', desc)[0]
                ver = re.findall(r'(?m)^version\s*=\s*"([^"]+)"', desc)
                supported = re.findall(r'(?m)^supported_version\s*=\s*"([^"]+)"', desc)[0]
                mid = str(uuid4())
                if kind == "managed-off":
                    # Match the stable installer registrations, including after a failed update.
                    initial = name.removesuffix("（本地测试）")
                    write(profile / reg, f'name="{initial}"\r\npath="{folder.as_posix()}"\r\n')
                else:
                    write(profile / reg, desc.rstrip() + f'\npath="{folder.as_posix()}"\n')
                con.execute("""insert into mods (id,gameRegistryId,displayName,version,requiredVersion,
                            dirPath,status,source,cause,createdDate,size) values
                            (?,?,?,?,?,?,'ready_to_play','local','',?,?)""",
                            (mid, reg, name, ver[0] if ver else None, supported, str(folder),
                             now // 1000, sum(p.stat().st_size for p in entries(folder))))
            con.execute("insert into playsets_mods (playsetId,modId,enabled,position) values (?,?,?,?)",
                        (playset, mid, int(not off), pos))
            if not off:
                names.append(name)
                ids.append(reg)
        require(not con.execute("pragma foreign_key_check").fetchall(), "Database integrity")
    save(profile / "dlc_load.json", dict(enabled_mods=ids, disabled_dlcs=[]))
    return names, ids


def retail_input():
    # Local fixture only. The current delivery pair replaces the retired 0.8.0
    # controls. Validate the whole result in memory before writing a test copy.
    from preflight.lab import original_for_replay
    current = ae.checked_file(GAME / "hoi4.exe", GAME_PROGRAM)
    builds = [plain(base.OUTPUT / k / integrated.EXE)
              for k in (integrated.FOLDER, integrated.LEGACY_AE)]
    original = original_for_replay(current, *(p.read_bytes() for p in builds))
    require(hashlib.sha256(original).hexdigest() == target.RETAIL, "Missing original program")
    return original


def layout_for(kind):
    if CASES[kind][0] == "retail" or kind in OFF_CASES:
        return None
    return "shared"


def stage_ui(mods, kind, package):
    """Use exactly the same verified content for every playset."""
    require(layout_for(kind) == "shared", "Expected an enabled test package")
    prefix = f"mod/{base.MOD}/"
    expected = {k.removeprefix(prefix): v for k, v in read(package / "manifest.json")["sha256"].items()
                if k.startswith(prefix)}
    shutil.copytree(package / "mod" / base.MOD, mods / base.MOD)
    require(expected and filemap(mods / base.MOD) == expected
            and set((integrated.gate.RULE_PATH, integrated.gate.TRIGGER_PATH)) <= expected.keys(),
            "Wrong integrated payload")


def workshop_name(reg, directory, descriptor):
    """The launcher's localized label may differ from the name logged by HOI4."""
    item = Path(reg).stem.removeprefix("ugc_")
    require(item.isdecimal() and directory == WORKSHOP / item, "Workshop registration mismatch")
    wanted = {**base.OVERHAULS, 2243912940: "The New Order: Last Days of Europe(CN.Ver)"}[int(item)]
    for path in (descriptor, directory / "descriptor.mod"):
        data = plain(path).read_text("utf-8-sig")
        require(re.findall(r'(?m)^\s*name\s*=\s*"([^"]+)"', data) == [wanted],
                "Unexpected Workshop descriptor")
        remote = re.findall(r'(?m)^\s*remote_file_id\s*=\s*"?(\d+)', data)
        require(remote == [item] or (not remote and item == topbar.layout.EAW),
                "Wrong Workshop ID")
        if path == descriptor:
            paths = re.findall(r'(?m)^\s*path\s*=\s*"([^"]+)"', data)
            require(len(paths) == 1 and Path(paths[0]) == directory, "Wrong Workshop location")
    return wanted


# Chinese labels observed in the Paradox launcher's displayName column after
# a Workshop refresh. They are not the names in the game's system.log.
WORKSHOP_LABELS = {
    "mod/ugc_2438003901.mod": "新秩序：欧洲末日",
    "mod/ugc_2243912940.mod": "新秩序：欧洲末日（中文版）",
}


def display_name(reg, display, original, directory, descriptor):
    """Steam can refresh a localized title to the name in descriptor.mod."""
    if reg.startswith("mod/ugc_"):
        canonical = workshop_name(reg, directory, descriptor)
        require(display in (original, canonical, WORKSHOP_LABELS.get(reg, canonical)),
                "Unexpected Workshop title")
        return canonical
    require(display == original, "Unexpected local title")
    return original


def prepare(box, daily, kind, conf):
    exe, lang, extra = CASES[kind]
    game = box / "game"
    p = box / "profile"
    mods = p / "mod"
    game.mkdir()
    mods.mkdir(parents=True)
    save(game / "launcher-settings.json", {**conf, "gameDataPath": p.as_posix()})
    settings = f'''language="l_{lang}"
graphics={{ size={{ x=1600 y=900 }} fullScreen=no borderless=no vsync=yes gui_scale=1.0 }}
autosave="NEVER"
autosave_tocloud=no
save_career_to_cloud=no
master_volume=0.0
music_volume=0.0
pause_on_popups=no
hints=no
'''
    write(p / "settings.txt", settings)
    display = (daily / "pdx_settings.txt").read_text("utf-8-sig")
    display, r1 = re.subn(r'("windowed_resolution"\s*=\s*\{\s*value=")[^"]+"',
                           r'\g<1>1600x900"', display)
    display, r2 = re.subn(r'("language"\s*=\s*\{\s*value=")[^"]+"',
                           r'\g<1>l_' + lang + '"', display)
    require(r1 == r2 == 1 and 'value="windowed"' in display and 'value="dx11"' in display,
            "Review test display")
    write(p / "pdx_settings.txt", display)
    documents = read(daily / "game_data.json")
    require(set(documents) == {"documents"}, "Review game data")
    save(p / "game_data.json", documents)
    selected = [f"ugc_{i}" for i in extra]
    marker = None
    if exe == "retail":
        retail = retail_input()
        with (game / "hoi4.exe").open("xb") as out:
            out.write(retail)
    if kind == "managed-off":
        integrated.build(GAME, verify_only=True)
        src = plain(base.OUTPUT / integrated.AE_FOLDER)
        mods = p / "NBV/active"
        for item in (base.MOD,):
            (mods / item).mkdir(parents=True)
            shutil.copy2(plain(src / "mod" / item / "descriptor.mod"), mods / item)
            selected.append(item)
    if exe != "retail" or kind == "fallback":
        # In the no-patch case use the package solely for its external files.
        delivery = "ae" if kind == "fallback" else exe
        src = plain(base.OUTPUT / integrated.FOLDERS[delivery])
        integrated.build(GAME, delivery, verify_only=True)
        manifest = read(src / "manifest.json")
        require(manifest["release"] == integrated.RELEASE and manifest["runtime"] == integrated.RELEASE
                and manifest["game_version"] == target.VERSION and manifest["source_sha256"] == PROGRAM[delivery],
                "Wrong release")
        if exe != "retail":
            shutil.copy2(plain(src / "game/hoi4.exe"), game / "hoi4.exe")
        stage_ui(mods, "vanilla" if kind in OFF_CASES else kind, src)
        if extra and not kind.startswith("single-"):
            # Keep TNO and its translation adjacent. The game otherwise moves
            # this isolated test script in front of both at dependency sort.
            first = kind == "tno"
            marker = probe_overhaul.prepare(mods / "nbv-scan", extra[0], standalone=first)
            selected.insert(0 if first else len(selected), "nbv-scan")
        selected.append(base.MOD)
    require(digest(game / "hoi4.exe") == PROGRAM[exe], "Wrong program")
    if kind in ("english", "chinese"):
        marker = probe_live.prepare(box / "probe", mods / base.MOD, lang, "GER",
                                    version=integrated.RELEASE, catalogue=probe_current.catalogue)
        shutil.copytree(box / "probe/fixture", mods / "nbv-audit")
        selected.append("nbv-audit")
    if kind in ("stock-ui", "extra-ui"):
        import extra_fixture
        sample = extra_fixture.payload() if kind == "extra-ui" else extra_fixture.baseline()
        for rel, content in sample.items():
            write(mods / extra_fixture.FOLDER / rel, content)
        selected.insert(0, extra_fixture.FOLDER)
    if kind in ("gate-tech", "gate-custom"):
        # Same isolated extension for both runs. The only difference is an
        # unattainable custom achievement. Neither touches the stock file.
        fixture = mods / "nbv-check"
        write(fixture / "descriptor.mod",
              f'name="NBV Technology Check"\nversion="1.0"\nsupported_version="{target.VERSION}"\n')
        write(fixture / "common/technologies/nbv_check.txt",
              'technologies = { nbv_lab_tech = { research_cost = 1 start_year = 1940 '
              'allow = { always = no } categories = { electronics } } }\n')
        write(fixture / "common/on_actions/nbv_check.txt",
              'on_actions = { on_startup = { effect = { '
              'log = "NBV_CHECK technologies=[?global.technology^num|0]" } } }\n')
        if kind == "gate-custom":
            write(fixture / "common/achievements/nbv_check.txt",
                  'unique_id = nbv_check\nnbv_never = { possible = { always = no } '
                  'happened = { always = no } }\n')
        selected.append("nbv-check")
    if kind in ("timing", "retail"):
        fixture = mods / "nbv-time"
        write(fixture / "descriptor.mod",
              'name="NBV timing only"\nversion="1.0"\nsupported_version="1.20.2.*"\n')
        write(fixture / "common/on_actions/nbv_clock.txt",
              'on_actions = { on_daily_GER = { effect = { log = "NBV_CLOCK_DAY" } } }\n')
        selected.append("nbv-time")
    names, ids = seed_database(p, daily, selected, kind)
    plan = dict(kind=kind, language=lang, program=PROGRAM[exe], release=integrated.RELEASE,
                ui=topbar.RELEASE if layout_for(kind) else None, layout=layout_for(kind),
                names=names, enabled=ids, marker=marker, files={item: filemap(mods / item)
                for item in selected if not item.startswith("ugc_")})
    if kind in OFF_CASES:
        plan["workshop_count"] = registrations(p)["workshop"]
    save(box / "expected.json", plan)
    return plan


def validate_playset(box, plan):
    p = plain(box / "profile")
    selection = read(p / "dlc_load.json")
    enabled = selection["enabled_mods"]
    require(selection.get("disabled_dlcs") == [], "Unexpected DLC exclusions")
    names = plan["names"]
    if plan["kind"] in ("english", "chinese", "timing") and enabled == plan["enabled"][::-1]:
        names = names[::-1]
    else:
        require(enabled == plan["enabled"], "Different playset or load order")
    off = OFF_CASES.get(plan["kind"])
    conn = sqlite3.connect(plain(p / "launcher-v2.sqlite").as_uri() + "?mode=ro", uri=True)
    try:
        query = """select m.gameRegistryId,m.displayName,m.status,m.dirPath,m.version
                 from mods m join playsets_mods pm on m.id=pm.modId
                 join playsets ps on ps.id=pm.playsetId where ps.isActive=1"""
        rows = conn.execute(query + " and pm.enabled=1 order by pm.position").fetchall()
        require([r[0] for r in rows] == enabled and len(rows) == len(names), "Playset mismatch")
        if off:
            require(enabled == names == [] and set(plan["files"]) == set(off),
                    "Expected an empty active playset")
            if "workshop_count" in plan:
                index = workshop_index(conn)
                require({f"mod/{f.name}" for f in (p / "mod").glob("ugc_*.mod")} == set(index)
                        and registrations(p)["workshop"] == len(index) == plan["workshop_count"],
                        "Unexpected Workshop registrations")
            rows = conn.execute(query + " and pm.enabled=0 and m.source='local'").fetchall()
            require(sorted(r[0] for r in rows) == sorted(f"mod/{item}.mod" for item in off),
                    "Missing disabled registrations")
            names = [re.findall(r'(?m)^name\s*=\s*"([^"]+)"',
                                plain(p / "mod" / Path(row[0]).stem / "descriptor.mod")
                                .read_text("utf-8-sig"))[0] for row in rows]
    finally:
        conn.close()
    game_names = []
    for (reg, name, status, root, version), original in zip(rows, names, strict=True):
        folder = Path(reg).stem
        expected = WORKSHOP / folder[4:] if folder.startswith("ugc_") else p / "mod" / folder
        if plan["kind"] == "managed-off":
            require(enabled == [f"mod/{x}.mod" for x in (base.MOD,)]
                    and set(plan["files"][folder]) == {"descriptor.mod"}, "Unsafe managed fallback")
            expected = p / "NBV/active" / folder
        require(Path(root) == expected and status == "ready_to_play", "Mod not ready: " + reg)
        game_names.append(display_name(reg, name, original, expected, p / reg))
        if folder == base.MOD:
            require(version == integrated.RELEASE,
                    "Wrong local release")
        if folder in plan["files"]:
            require(filemap(expected) == plan["files"][folder], "Changed local payload: " + folder)
            desc = plain(p / reg).read_text("utf-8-sig")
            require(re.findall(r'(?m)^\s*path\s*=\s*"([^"]+)"', desc) == [expected.as_posix()]
                    and not re.search(r"(?m)^\s*(?:remote_file_id|archive|replace_path)\s*=", desc),
                    "Wrong local registration")
    return [] if off else game_names


def verify_box(box, live=False, logs=None, since=0):
    plain(box)
    plan = read(box / "expected.json")
    game = GAME if live else box / "game"
    require(plan["release"] == integrated.RELEASE and plan["program"] == PROGRAM[CASES[plan["kind"]][0]],
            "Stale case")
    require(plan["layout"] == layout_for(plan["kind"])
            and plan["ui"] == (topbar.RELEASE if plan["layout"] else None), "Stale UI")
    conf = read(game / "launcher-settings.json")
    require(Path(conf["gameDataPath"]) == box / "profile" and conf["rawVersion"] == target.VERSION
            and (GAME / "hoi4_rev.txt").read_text().strip() == target.REVISION
            and digest(game / "hoi4.exe") == plan["program"], "Program or profile changed")
    names = validate_playset(box, plan)
    inventory = target.inventory(GAME)
    if logs is None:
        return dict(version=target.VERSION, kind=plan["kind"], ui=plan["ui"], layout=plan["layout"],
                    mods=names, expected=len(target.APPIDS))
    system = plain(logs / "system.log").read_text("utf-8-sig")
    errors = plain(logs / "error.log").read_text("utf-8-sig", errors="replace")
    game_log = plain(logs / "game.log").read_text("utf-8-sig", errors="replace")
    for filename in ("system.log", "game.log", "error.log"):
        require((logs / filename).stat().st_mtime_ns >= since > 0, "Old logs")
    actual = re.findall(r"(?m)Active Mod:[ \t]*([^\n]+?)[ \t]*$", system)
    require("Active Mod Count:" in system, "Unexpected active mods: loading inventory not written")
    # The game may place a test-only script before the statistics package.
    # Do not permit reordering in shipped playsets or with an overhaul.
    if plan["kind"] in ("english", "chinese", "timing", "gate-tech", "gate-custom") and actual == names[::-1]:
        ordinary, helper = plan["files"].values()
        require(set(ordinary) & set(helper) == {"descriptor.mod"}, "Test script conflict")
        names = actual
    require(re.findall(r"Active Mod Count:[ \t]*(\d+)", system) == [str(len(names))]
            and actual == names,
            "Unexpected active mods")
    warning = None
    try:
        n = target.check_activation(inventory, system, errors)
    except ValueError as e:
        if str(e) != "DLC verification warning, loaded 44/44 independent DLC":
            raise
        warning = str(e)
        n = len(target.active_names(system))
    # Some builds also log the integrated battleship pack. check_activation
    # already verified the exact multiset, including that one optional row.
    integrated_row = target.BATTLESHIPS in target.active_names(system)
    n -= int(integrated_row)
    require(n == len(target.APPIDS) == 44, "DLC not complete")
    error_lines = errors.splitlines()
    return dict(kind=plan["kind"], exe=plan["program"], mods=names, dlc=n,
                ui=plan["ui"], layout=plan["layout"], listed_dlc004=integrated_row,
                warning=warning, errors=len(error_lines), system_hash=digest(logs / "system.log"),
                cw_station_errors=[s.split("]: ", 1)[-1] for s in error_lines
                                   if "cw_superevents_stations_entry" in s],
                eaw_warnings=dict(Counter(s.split("]: ", 1)[-1].strip() for s in error_lines
                                          if plan["kind"] in ("eaw", "eaw-control", "single-eaw") and
                                          any(x in s for x in ("secret_songs.txt", ": _stations_entry",
                                                               "No font with name")))),
                game_hash=digest(logs / "game.log"),
                project_errors=sum(bool(re.search(r"(?i)\b(?:nb[vlcxwfrt]|nbtest)[_.\d-]", line))
                                   for line in error_lines),
                colour=sum("unknown color" in l.lower() or "unknown colour" in l.lower()
                           or "invalid color" in l.lower() or "invalid colour" in l.lower() for l in error_lines),
                icon=sum("texticon" in l.lower() or "text icon" in l.lower() for l in error_lines),
                version=re.findall(r"Version: (Operation Postern v\S+ \([^)]+\))", system)[0],
                session="singleplayer" in game_log.lower() or "single player" in game_log.lower(),
                achievement_mode=re.findall(r"NBV_ACHIEVEMENTS ([^\n]+)", game_log),
                technology_check=re.findall(r"NBV_CHECK technologies=(\d+)", game_log),
                clock=game_log.count("NBV_CLOCK_DAY"))


def verify_switch(kind, markers):
    """Check the in-game decision, never determine it from a playset."""
    if kind in ("single", "gate-tech", "stock-ui", "extra-ui"):
        require(markers == ["vanilla"],
                "Expected one reviewed vanilla achievement marker")
    elif kind.startswith("single-") or kind == "gate-custom":
        require(markers == ["off"],
            "Expected one disabled overhaul achievement marker")
    elif kind in OFF_CASES or kind == "managed-off" or kind.endswith("-control"):
        require(not markers, "Unexpected active achievement script")


def campaign_evidence(box, plan, report):
    """Bind a one-shot campaign scan to the verified launch before cleanup."""
    kind = plan["kind"]
    if report["session"]:
        verify_switch(kind, report.get("achievement_mode", []))
        if kind == "extra-ui":
            import extra_fixture
            raw = plain(box / "profile/logs/game.log").read_bytes()
            require(hashlib.sha256(raw).hexdigest() == report["game_hash"], "Campaign log changed")
            return {"extensions": extra_fixture.check_log(raw.decode("utf-8-sig"))}
        if kind in ("gate-tech", "gate-custom"):
            require(report.get("technology_check") == ["555"], "Test technology was not loaded")
    if not report["session"] or kind not in ("english", "chinese", "kr", "eaw", "tno", "cw"):
        return {}
    require(report["kind"] == kind and report["ui"] == topbar.RELEASE, "Wrong campaign")
    profile = box / "profile"
    if kind in ("english", "chinese"):
        import audit_campaign
        result = audit_campaign.inspect(profile, CASES[kind][1], topbar_source=GAME)
        require(result["hash"] == report["game_hash"] and result["release"] == report["ui"],
                "Campaign changed during audit")
        return {"verified": {k: v for k, v in result.items()
                             if k not in ("marker", "hash", "release", "sample")}}
    raw = plain(profile / "logs/game.log").read_bytes()
    require(hashlib.sha256(raw).hexdigest() == report["game_hash"], "Campaign log changed")
    rows, _ = base.make_payload()
    scan, _ = probe_overhaul.inspect(raw.decode("utf-8-sig"), plan["marker"],
                                     [row["key"] for row in rows])
    return {"catalogue": scan}


def manifest_restore(previous, current):
    """Allow only same-build Steam download counters to drift. Keep their exact bytes."""
    counters = (b"UpdateResult", b"BytesToDownload", b"BytesDownloaded",
                b"BytesToStage", b"BytesStaged", b"ScheduledAutoUpdate")
    pattern = re.compile(rb'(?m)^([ \t]*"(' + b"|".join((*counters, b"LastPlayed"))
                         + rb')"[ \t]+")(\d+)("[ \t]*\r?)$')
    def fields(data):
        rows = list(pattern.finditer(data))
        by_name = {row[2]: row for row in rows}
        require(len(rows) == len(by_name) and b"LastPlayed" in by_name, "Invalid Steam counters")
        return by_name

    before, after = fields(previous), fields(current)
    require(pattern.sub(rb"\1\4", previous) == pattern.sub(rb"\1\4", current)
            and before.keys() == after.keys(), "Concurrent manifest change, preserving it")
    changed = [name.decode() for name in counters if name in after and before[name][3] != after[name][3]]
    start, end = after[b"LastPlayed"].span(3)
    goal = current[:start] + before[b"LastPlayed"][3] + current[end:]
    return goal, changed, start, end


def game_created(pid):
    """Only claim a fresh process from the exact installation under test."""
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    k.OpenProcess.restype = wintypes.HANDLE
    k.CloseHandle.argtypes = [wintypes.HANDLE]
    k.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD,
                                            wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
    k.GetProcessTimes.argtypes = [wintypes.HANDLE] + [ctypes.POINTER(ctypes.c_uint64)] * 4
    handle = k.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        return None
    try:
        name = ctypes.create_unicode_buffer(32768)
        length = wintypes.DWORD(len(name))
        times = [ctypes.c_uint64() for _ in range(4)]
        if (k.QueryFullProcessImageNameW(handle, 0, name, ctypes.byref(length))
                and Path(name.value) == GAME / "hoi4.exe"
                and k.GetProcessTimes(handle, *map(ctypes.byref, times))):
            return times[0].value / 10_000_000 - 11644473600
    finally:
        k.CloseHandle(handle)
    return None


class KeepSteamTime(ValueError):
    """No write was attempted. Preserve Steam's record and report why."""


def manifest_writer():
    """Open an existing file, denying other writers and renames until close."""
    import msvcrt
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
                              wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    k.CreateFileW.restype = wintypes.HANDLE
    k.CloseHandle.argtypes = [wintypes.HANDLE]
    # READ | WRITE, FILE_SHARE_READ, OPEN_EXISTING, OPEN_REPARSE_POINT.
    handle = k.CreateFileW(str(plain(ACF)), 0xC0000000, 1, None, 3, 0x00200000, None)
    if handle == ctypes.c_void_p(-1).value:
        raise KeepSteamTime(f"Cannot reserve Steam manifest for writing ({ctypes.get_last_error()})")
    try:
        fd = msvcrt.open_osfhandle(handle, os.O_RDWR | os.O_BINARY)
    except BaseException:
        k.CloseHandle(handle)
        raise
    return os.fdopen(fd, "r+b", buffering=0)


def restore_time(previous, pids, *, started=None, ended=None):
    """Undo only a LastPlayed update attributable to the observed game process."""
    current = plain(ACF).read_bytes()
    if current == previous:
        return previous, []
    goal, changes, start, end = manifest_restore(previous, current)
    if current == goal:
        return current, changes
    if (not pids or started is None or ended is None or len(current) != len(goal)
            or not int(started) <= int(current[start:end]) <= int(ended)):
        raise KeepSteamTime("Unconfirmed playtime window")
    stamp = datetime.fromtimestamp(int(current[start:end])).strftime("[%Y-%m-%d %H:%M:%S]")
    try:
        source = (APPS.parent / "logs/gameprocess_log.txt").read_text("utf-8-sig", errors="replace")
    except OSError as exc:
        raise KeepSteamTime("Steam playtime log unavailable") from exc
    marker = f"{stamp} AppID 394360 no longer tracking PID {pids[-1]}, exit code "
    if not any(line.startswith(marker) for line in source.splitlines()[-450:]):
        raise KeepSteamTime("Unconfirmed playtime record")
    require(not active(), "Game or launcher restarted")
    with manifest_writer() as stream:
        info = os.fstat(stream.fileno())
        if (not os.path.samestat(info, plain(ACF).stat()) or info.st_nlink != 1
                or info.st_file_attributes & 0x400 or stream.read() != current):
            raise KeepSteamTime("Manifest linked or changed during restore")
        require(not active(), "Game or launcher restarted")
        stream.seek(start)
        require(stream.write(goal[start:end]) == end - start, "Incomplete LastPlayed restore")
        os.fsync(stream.fileno())
        stream.seek(0)
        require(stream.read() == goal, "Manifest changed during restore")
    return goal, changes


def guarded_home(root, parent, prefix):
    plain(root)
    require(root.parent == plain(parent) and re.fullmatch(re.escape(prefix) + r"[a-z0-9_]{8}", root.name),
            "Wrong private test home")


def lane_parent(kind):
    # A real managed profile must be outside steamapps, workshop and mod.
    # Stay on the same volume so the guard can exchange its two test files
    # without copying over the originals.
    return APPS.parent if kind == "managed-off" else GAME.parent


class Session:
    def __init__(self, daily, kind, key):
        require(re.fullmatch(r"[0-9a-f]{32}", key) and kind in CASES, "Invalid session")
        self.daily = daily
        self.conf, self.inventory, self.reg = preflight(daily)
        self.kind = kind
        self.key = key
        self.roots = launcher_roots()
        self.locations = [*self.roots, GAME / "hoi4.exe", GAME / "launcher-settings.json"]
        self.baseline = daily_files(daily)
        self.launcher = [filemap(p) for p in self.roots]
        self.acf = ACF.read_bytes()
        self.steam_changes = []
        self.steam_note = None
        self.started = self.ended = None
        self.expected_acf = self.acf
        self.pids = []
        self.launcher_pids = []
        self.lane = tempfile.TemporaryDirectory(prefix=f"NBV-test-{key}-", dir=plain(lane_parent(kind)),
                                                delete=False)
        self.lane_root = Path(self.lane.name)
        self.box = self.lane_root / ("NBV-check-" + key)
        self.bag = tempfile.TemporaryDirectory(prefix=f"nbv-launch-{key}-",
                                               dir=plain(Path(tempfile.gettempdir())), delete=False)
        self.keep = Path(self.bag.name)
        self.box.mkdir()
        self.states = []
        self.images = [self.keep / str(i) for i in range(3)] + [
            self.box / "game/hoi4.exe", self.box / "game/launcher-settings.json"]
        self.held = [self.keep / ("daily-" + str(i)) for i in range(3)] + [
            self.lane_root / "daily-hoi4.exe", self.lane_root / "daily-launcher-settings.json"]
        emit(box=str(self.box), guard=str(self.keep), count=len(self.baseline),
             launcher=sum(map(len, self.launcher)), registration=self.reg,
             original_dlc=self.baseline[str(daily / "dlc_load.json")])

    def homes(self):
        guarded_home(self.lane_root, lane_parent(self.kind), "NBV-test-" + self.key + "-")
        guarded_home(self.keep, Path(tempfile.gettempdir()), "nbv-launch-" + self.key + "-")
        require(plain(self.box) == self.lane_root / ("NBV-check-" + self.key), "Wrong test home")

    def stage(self):
        self.homes()
        save(self.keep / "daily.json", self.baseline)
        save(self.keep / "launcher.json", self.launcher)
        for path in (ACF, self.locations[-1], self.daily / "dlc_load.json", self.daily / "launcher-v2.sqlite",
                     self.roots[1] / "userSettings.json", self.roots[0].parent / "launcherpath"):
            shutil.copy2(plain(path), self.keep / path.name)
            require(digest(self.keep / path.name) == digest(path), "Backup mismatch")
        self.plan = prepare(self.box, self.daily, self.kind, self.conf)
        self.test_config = digest(self.images[-1])
        verify_box(self.box)
        if self.kind == "single":
            self.check_command = [sys.executable, "-B", "-X", "utf8", launch.__file__,
                                  str(self.box), "ae", "--game-source", str(GAME)]
            before = subprocess.check_output(self.check_command, text=True, encoding="utf8")
            self.prelaunch_ns, = re.findall(r"--since-ns (\d+)", before)
            emit(prelaunch=before.strip())
        for i, source in enumerate(self.roots):
            shutil.copytree(plain(source), self.images[i])
            require(filemap(self.images[i]) == self.launcher[i], "Changed launcher source")
        require(not active() and self.baseline == daily_files(self.daily)
                and self.acf == plain(ACF).read_bytes()
                and [filemap(p) for p in self.roots] == self.launcher, "Concurrent startup")
        save(self.keep / "swap.json", [[str(p) for p in triple]
             for triple in zip(self.locations, self.images, self.held)])
        self.homes()
        for i, (target_path, temp_path, held) in enumerate(zip(self.locations, self.images, self.held)):
            require(not active() and not held.exists() and not held.is_symlink()
                    and not held.is_junction() and held.parent in (self.keep, self.lane_root)
                    and plain(target_path) == self.locations[i] and plain(temp_path) == self.images[i]
                    and target_path.drive == held.drive == temp_path.drive, "Unsafe exchange")
            identity = temp_path.stat().st_ino
            original = target_path.stat().st_ino
            target_path.rename(held)
            self.states.append((i, identity, original))
            temp_path.rename(target_path)
            write(self.keep / f"used-{i}", str(original))
        require(verify_box(self.box, True)["expected"] == 44, "Lost inventory")
        write(self.keep / "ready", self.key)
        emit(ready=True, names=self.plan["names"])

    def watch(self):
        times = []
        start = time.monotonic()
        launched_after = time.time()
        gone = None
        count = 2 if self.kind == "vanilla" else 1
        while True:
            process = active()
            for pid, name in process.items():
                if name == "paradox launcher.exe" and pid not in self.launcher_pids:
                    self.launcher_pids.append(pid)
                    if self.started is None:
                        self.started = launched_after
                if name == "hoi4.exe" and pid not in self.pids:
                    created = game_created(pid)
                    if (created is None or created < launched_after or len(self.pids) >= count
                            or (self.pids and not (self.box / "again").is_file())):
                        self.steam_note = "Unrecognized game process"
                        continue
                    self.started = created
                    self.pids.append(pid)
                    times.append({"pid": pid, "start": datetime.now().astimezone().isoformat()})
                    save(self.box / f"run{len(self.pids)}.json", times[-1])
            if process:
                gone = None
            else:
                gone = gone or time.monotonic()
                if time.monotonic() - gone > 7:
                    if self.steam_note or len(self.pids) == count or (self.box / "finish").exists():
                        break
                    if self.pids and not (self.box / "again").exists():
                        break
                    if time.monotonic() - gone > 1000 or time.monotonic() - start > 7200:
                        break
            time.sleep(0.45)
        self.ended = time.time()

    def restore(self):
        self.homes()
        if self.states:
            require(not active(), "Launcher or game active. Hold backups for recovery")
        for i, identity, original in reversed(self.states):
            actual, spare, held = self.locations[i], self.images[i], self.held[i]
            require(plain(held).stat().st_ino == original and not active(), "Backup or process changed")
            if actual.exists():
                require(plain(actual).stat().st_ino == identity and not spare.exists()
                        and not spare.is_junction() and not spare.is_symlink(), "Concurrent modification")
                if i >= 3:
                    expected = self.test_config if i == 4 else self.plan["program"]
                    require(digest(actual) == expected, "Concurrent change to game file")
                actual.rename(spare)
            held.rename(actual)
            require(plain(actual).stat().st_ino == original, "Original not restored")
        self.states.clear()
        if not self.pids and self.launcher_pids and not self.steam_note:
            # A launcher-only exit can also update LastPlayed. Only use
            # the Steam-recorded exit of a process seen in this isolated run.
            self.steam_note = "Unconfirmed launcher exit"
            for pid in self.launcher_pids:
                try:
                    self.expected_acf, self.steam_changes = restore_time(
                        self.acf, [pid], started=self.started, ended=self.ended)
                    self.steam_note = None
                    break
                except KeepSteamTime:
                    continue
        if self.pids and not self.steam_note:
            # A launch stopped by the main-menu checks still belongs to this
            # run. Require a fresh private log, not a successful campaign.
            log = self.box / "profile/logs/system.log"
            try:
                if (self.started is None or self.ended is None or not log.is_file()
                        or not self.started - 1 <= plain(log).stat().st_mtime <= self.ended):
                    raise KeepSteamTime("No fresh isolated game log")
                self.expected_acf, self.steam_changes = restore_time(
                    self.acf, self.pids, started=self.started, ended=self.ended)
            except KeepSteamTime as exc:
                self.steam_note = str(exc)
        if self.steam_note:
            self.expected_acf = plain(ACF).read_bytes()
            emit(preserved_steam_time=self.steam_note)
        self.check()
        write(self.keep / "restored", self.key)

    def check(self):
        require(not active() and not any(p.exists() for p in self.held), "Unexpected active session")
        expected = dict(self.baseline)
        require(expected.pop(str(ACF)) == hashlib.sha256(self.acf).hexdigest(), "Manifest baseline differs")
        actual = daily_files(self.daily)
        # Steam can advance counters while other files are being hashed.
        # Validate the latest bytes separately from the rest of the snapshot.
        del actual[str(ACF)]
        current = plain(ACF).read_bytes()
        goal, self.steam_changes, _, _ = manifest_restore(self.acf, current)
        if goal != current:
            require(self.steam_note and manifest_restore(self.expected_acf, current)[0] == current,
                    "Concurrent playtime change, preserving it")
        self.manifest_changed = self.acf != current
        require(expected == actual, "Daily file difference, preserving changes")
        require(self.launcher == [filemap(p) for p in self.roots], "Launcher differences, keeping backups")
        require(preflight(self.daily)[2] == self.reg, "Registration difference")

    def evidence(self):
        reports = []
        for i, pid in enumerate(self.pids, 1):
            info = read(self.box / f"run{i}.json")
            require(pid == info["pid"], "Unexpected process")
            log = self.box / "profile/logs" if i == len(self.pids) else self.box / "first-logs"
            since = int((datetime.fromisoformat(info["start"]).timestamp() - 1) * 1e9)
            report = verify_box(self.box, False, log, since)
            if self.kind == "single":
                post = subprocess.run([*self.check_command, "--since-ns", self.prelaunch_ns],
                                      text=True, encoding="utf8", capture_output=True)
                emit(postlaunch=(post.stderr or post.stdout).strip())
                require(not post.returncode or (report["warning"] and
                        post.stderr.strip().endswith(report["warning"])), "Post-launch verification failed")
            reports.append({**report, **info, **campaign_evidence(self.box, self.plan, report)})
        emit(reports=reports)

    def dispose(self):
        self.homes()
        require(not self.states and not active() and (self.keep / "restored").read_text() == self.key
                and not any(p.exists() for p in self.held), "Restoration required")
        self.check()
        # Reject unknown saves, redirects, concurrent writes and changes to originals.
        saves = list(self.lane_root.rglob("*.hoi4"))
        if saves:
            require(self.kind == "vanilla" and saves == [self.box / "profile/save games/GER_1936_01_01_12.hoi4"]
                    and read(self.box / "again")["sha256"] == digest(plain(saves[0])), "Unrecognized save")
        count = size = 0
        for root in (self.lane_root, self.keep):
            for item in entries(root):
                require(item.is_relative_to(root) and item.stat().st_mtime_ns
                        <= (self.keep / "restored").stat().st_mtime_ns, "New or redirected file")
                count += 1
                size += item.stat().st_size
        self.homes()
        require(not active(), "Launcher or game restarted before cleanup")
        self.lane.cleanup()
        self.bag.cleanup()
        require(not self.lane_root.exists() and not self.keep.exists(), "Private temp data remains")
        self.check()
        emit(restored=True, cleaned_files=count, cleaned_bytes=size, daily=len(self.baseline),
             launcher=sum(map(len, self.launcher)), changed=int(self.manifest_changed),
             preserved_steam_time=self.steam_note,
             preserved_steam_counters=self.steam_changes, remaining=0, registration=self.reg)

    def run(self, test_only=False):
        try:
            if test_only:
                self.plan = prepare(self.box, self.daily, self.kind, self.conf)
                emit(dry=verify_box(self.box))
            else:
                self.stage()
                self.watch()
        finally:
            self.restore()
            try:
                self.evidence()
            finally:
                self.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case", choices=CASES)
    parser.add_argument("daily", type=Path)
    parser.add_argument("key")
    parser.add_argument("--dry", action="store_true")
    args = parser.parse_args()
    Session(args.daily, args.case, args.key).run(test_only=args.dry)
