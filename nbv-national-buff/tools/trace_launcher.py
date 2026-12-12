"""Resolve the launcher's active, approved playset without writing launcher data."""
from __future__ import annotations

from contextlib import closing
import hashlib
from pathlib import Path
import re
import sqlite3
import stat


_REGISTRATION = re.compile(r'mod/[^/\\:*?"<>|\x00-\x1f]+\.mod', re.I)


def _require(condition):
    if not condition:
        raise ValueError("Unverified launcher state")


def _registration(value):
    _require(isinstance(value, str))
    path = value.replace("\\", "/")
    _require(_REGISTRATION.fullmatch(path) and path[4:-4].strip(" ."))
    return path


def _export(config):
    _require(isinstance(config, dict) and isinstance(config.get("enabled_mods"), list))
    names = [_registration(item).casefold() for item in config["enabled_mods"]]
    _require(len(set(names)) == len(names))
    disabled = config.get("disabled_dlcs", [])
    _require(isinstance(disabled, list) and all(isinstance(d, str) and d.strip() for d in disabled))
    _require(len(set(disabled)) == len(disabled))
    return names, set(disabled)


def _quiet_file(db):
    # Immutable SQLite connections ignore journals. Never trust their view
    # when the launcher might be committing, even for a zero-byte journal.
    for suffix in ("-wal", "-journal", "-shm"):
        try:
            db.with_name(db.name + suffix).lstat()
        except FileNotFoundError:
            continue
        raise ValueError("Launcher sidecar present")
    info = db.lstat()
    _require(stat.S_ISREG(info.st_mode) and db.resolve(strict=True) == db)
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def _fingerprint(db):
    before = _quiet_file(db)
    digest = hashlib.sha256()
    with db.open("rb") as handle:
        for block in iter(lambda: handle.read(256 * 1024), b""):
            digest.update(block)
    _require(_quiet_file(db) == before)
    return before, digest.digest()


def _read(conn, user, disabled):
    conn.execute("PRAGMA query_only=ON")
    conn.execute("PRAGMA trusted_schema=OFF")
    conn.execute("PRAGMA temp_store=MEMORY")
    # Only ordinary on-disk tables are acceptable. Never follow a view or
    # virtual table supplied in place of a launcher table. SQL is fixed and
    # the playset ID is always a bound parameter.
    tables = conn.execute("""
        SELECT name FROM sqlite_master WHERE type='table' AND rootpage>0
        AND name IN ('playsets','playsets_mods','mods','playsets_dlcs')
    """).fetchall()
    _require(len(tables) == 4)
    active = conn.execute("""
        SELECT id, isActive, isRemoved, hasNotApprovedChanges, offDisk, loadOrder
        FROM playsets WHERE isActive IS NOT 0 LIMIT 2
    """).fetchall()
    _require(len(active) == 1)
    playset, *state = active[0]
    _require(isinstance(playset, (int, str)) and str(playset).strip() and state == [1, 0, 0, 0, "custom"])
    dlcs = {}
    for key, enabled in conn.execute(
            "SELECT dlcId, enabled FROM playsets_dlcs WHERE playsetId COLLATE BINARY=?", (playset,)):
        _require(isinstance(key, str) and key.strip() and key not in dlcs and enabled in (0, 1))
        dlcs[key] = enabled
    _require({key for key, enabled in dlcs.items() if not enabled} == disabled)

    # A LEFT JOIN makes a missing mod fail validation instead of quietly
    # dropping it from the result. Disabled mods may be unsubscribed.
    by_position, ids, paths = {}, set(), set()
    for mod, enabled, pos, name, status in conn.execute("""
        SELECT p.modId, p.enabled, p.position, m.gameRegistryId, m.status
        FROM playsets_mods p LEFT JOIN mods m ON m.id COLLATE BINARY=p.modId
        WHERE p.playsetId COLLATE BINARY=?
    """, (playset,)):
        _require(isinstance(mod, (int, str)) and str(mod).strip() and mod not in ids and enabled in (0, 1))
        ids.add(mod)
        if not enabled:
            continue
        _require(status == "ready_to_play" and isinstance(pos, int) and pos >= 0 and pos not in by_position)
        name = _registration(name)
        path = user / name
        _require(name.casefold() not in paths and path.resolve(strict=True) == path and path.is_file())
        paths.add(name.casefold())
        by_position[pos] = name
    return [by_position[i] for i in sorted(by_position)]


def current_playset(user: Path, exported: dict) -> tuple[dict, str]:
    """Return an in-memory playset and its provenance.

    export means no launcher database. matched means a stable, approved
    database confirms the export. launcher means the active set or its order
    changed. fallback preserves the export whenever validation is inconclusive.
    """
    db = user / "launcher-v2.sqlite"
    try:
        db.lstat()
    except FileNotFoundError:
        return exported, "export"
    except OSError:
        return exported, "fallback"
    try:
        previous, disabled = _export(exported)
        user = user.resolve(strict=True)
        db = user / db.name
        before = _fingerprint(db)
        uri = db.as_uri() + "?mode=ro&immutable=1"
        with closing(sqlite3.connect(uri, uri=True, timeout=0)) as conn:
            names = _read(conn, user, disabled)
        _require(_fingerprint(db) == before)
        if [name.casefold() for name in names] == previous:
            return exported, "matched"
        return {**exported, "enabled_mods": names}, "launcher"
    except (OSError, ValueError, RuntimeError, sqlite3.Error):
        return exported, "fallback"
