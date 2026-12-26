"""Read current playset layers and exercise the native component with local test doubles.

Only parsed data (IDs and category flags) crosses the fixture's stdin. No Workshop
program, game process, account state or online service is used.
"""
from __future__ import annotations

import argparse
from collections import Counter
from contextlib import contextmanager
from dataclasses import dataclass
from fnmatch import fnmatchcase
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
import tempfile
from zipfile import ZipFile

import build_current as build
import catalog_labels
import check_layout
import check_metrics
from build_live import UI, GUI
from catalog_ui import HINT_WORDS, EXISTING, INDIRECT
from live_image import require
import release_target
from release_target import VERSION
from validate_mod import parse_script

HERE = Path(__file__).resolve().parent
DEFAULT_MODS = tuple(build.OVERHAULS)
TRANSLATIONS = {2438003901: 2243912940, 3297046215: 3484642791}
FLAGS = {
    "naval": 1, "air": 2, "unit_leader": 4, "country": 8, "state": 16, "army": 32,
    "peace": 64, "politics": 128, "ai": 256, "defensive": 512, "aggressive": 1024,
    "war_production": 2048, "military_advancements": 4096, "military_equipment": 8192,
    "autonomy": 16384, "government_in_exile": 32768, "intelligence_agency": 65536,
    "character": 131072, "scientist": 262144, "faction": 524288,
    "none": 0, "all": 0xffffff,
}
SCOPE_ONLY = {"state", "unit_leader", "character", "scientist", "faction"}
GROUPS = ((6, "intelligence_agency"), (4, "naval"), (5, "air"), (3, "army"), (2, "war_production"))
DEFINITIONS = "common/modifier_definitions"
RAID = "interface/military_raids/country_raids_view.gui"


@dataclass(frozen=True)
class Definition:
    key: str
    categories: frozenset[str]
    unit: str

    @property
    def group(self):
        if self.categories and self.categories <= SCOPE_ONLY:
            return 0
        if "all" not in self.categories:
            for group, category in GROUPS:
                if category in self.categories:
                    return group
            if self.categories & {"politics", "autonomy", "government_in_exile"}:
                return 1
        tokens = set(self.key.lower().split("_"))
        hits = {g for g, words in HINT_WORDS.items() if tokens.intersection(words.split())}
        return hits.pop() if len(hits) == 1 else 1

    @property
    def flags(self):
        mask = 0
        for name in self.categories or {"all"}:
            mask |= FLAGS[name]
        return mask


def definitions(doc, origin):
    for row in parse_script(doc, origin):
        require(re.fullmatch(r"[A-Za-z0-9_]{1,255}", row.key) and isinstance(row.value, list),
                f"Review modifier in {origin}, line {row.line}")
        categories = frozenset(t.value for t in row.value if t.key == "category")
        require(categories <= FLAGS.keys(), f"New modifier categories {categories - FLAGS.keys()}")
        unit = next((t.value for t in row.value if t.key == "value_type"), "number")
        require(unit in ("number", "percentage", "percentage_in_hundred", "yes_no"), f"Review unit {unit}")
        yield Definition(row.key, categories, unit)


def covered(name, folders):
    name = name.casefold()
    return any(name == prefix or name.startswith(prefix + "/") for prefix in folders)


def translations(path, lang, entries):
    """Count exact key declarations in this layer, not the engine's resolved strings."""
    wanted = {row.key.encode("ascii") for row in entries}
    hits = Counter()
    key = re.compile(rb'(?m)^[ \t]*([a-zA-Z0-9_]{1,255})[ \t]*:[0-9]*[ \t]*"')
    for file in (path / "localisation" / lang).rglob("*.yml"):
        hits.update(k for k in key.findall(file.read_bytes()) if k in wanted)
    absent = wanted.difference(hits)
    fallback = {name.encode("ascii") for name in catalog_labels.overhaul_names()}
    return dict(workshop=int(path.name), matches=len(hits), repeated=sum(v > 1 for v in hits.values()),
                fallback=len(absent & fallback), unresolved=sorted(k.decode("ascii") for k in absent - fallback))


def references(game, path, folders, files):
    """Check external font and sprite declarations after file-level overrides."""
    expression = re.compile(rb'(?i)\bname\s*=\s*"?([a-z0-9_]+)')
    interface = files[UI]
    wanted = set(re.findall(rb'GFX_\w+', interface))
    wanted.update(re.findall(rb'(?i)\b(?:buttonfont|font)\s*=\s*"?(\w+)', interface))
    for key, content in files.items():
        if key.endswith(".gfx"):
            wanted.difference_update(expression.findall(content))
    pending = wanted.copy()
    for root in (path, game):
        if not root:
            continue
        for file in (root / "interface").rglob("*.gfx"):
            name = file.relative_to(root).as_posix()
            if root == game and path and ((path / name).is_file() or covered(name, folders)):
                continue
            pending.difference_update(expression.findall(re.sub(rb'#.*', b'', file.read_bytes())))
            if not pending:
                return len(wanted)
    require(not pending, f"Unresolved external GUI references {sorted(pending)}")
    return len(wanted)


def profile(game: Path, path: Path | None):
    """Simulate mount order at file granularity. Do not silently guess duplicate priorities."""
    layers = [game] + ([path] if path else [])
    folders, meta = [], {}
    if path:
        for e in parse_script((path / "descriptor.mod").read_text("utf-8-sig"), "descriptor.mod"):
            if e.key == "replace_path":
                folders.append(e.value.strip("/").replace("\\", "/").casefold())
            elif e.key in {"name", "version", "supported_version"}:
                meta[e.key] = e.value
        require(fnmatchcase(VERSION, meta["supported_version"]), f"Mod not targeted at {VERSION}: {path.name}")
    files = {}
    for layer in layers:
        if layer == path:
            files = {k: v for k, v in files.items() if not covered(k, folders)}
        for file in sorted((layer / DEFINITIONS).glob("*.txt")):
            files[file.relative_to(layer).as_posix().casefold()] = file
        if (layer / RAID).exists():
            files[RAID] = layer / RAID
    entries = {}
    fingerprint = sha256()
    for key, file in sorted(files.items()):
        data = file.read_bytes()
        fingerprint.update(key.encode() + b"\0" + sha256(data).digest())
        if key == RAID:
            continue
        for row in definitions(data.decode("utf-8-sig"), key):
            require(row.key not in entries, f"Duplicate loaded modifier {row.key} in {key}")
            entries[row.key] = row
    anchor = None
    if RAID in files:
        code = re.sub(r"#.*", "", files[RAID].read_text("utf-8-sig"))
        hit = re.search(r'\bname\s*=\s*"?raid_filter"?\s+position\s*=\s*\{\s*x\s*=\s*(-?\d+)\s+y\s*=\s*(-?\d+)', code)
        if hit:
            orientation = re.search(r"\borientation\s*=\s*(\w+)", code[hit.end():hit.end()+450])
            if orientation:
                anchor = [orientation[1], int(hit[1]), int(hit[2])]
    return meta, folders, entries, anchor, fingerprint.hexdigest()


@contextmanager
def fixture():
    with tempfile.TemporaryDirectory(prefix="nbv-fixture-") as tmp:
        build.compile_c(tmp)
        root = Path(tmp)
        exe = root / "contract.exe"
        args = ["as.exe", "--64", "-I", str(HERE), "-o", "fixture.o", str(HERE / "catalog_fixture.s")]
        subprocess.run(args, cwd=root, check=True)
        subprocess.run(["gcc.exe", "-std=c11", "-O2", "-m64", "-Wall", "-Wextra", "-Werror",
                        "-finput-charset=UTF-8", "-fexec-charset=UTF-8", "-o", str(exe),
                        "fixture.o", str(HERE / "catalog_fixture.c")], cwd=root, check=True)
        yield exe


def exercise(exe, rows, entries, *, bench=False):
    base = "".join(f"-1 {r['id']} {r['key']}\n" for r in rows)
    items = "".join(f"{0 if d.key in EXISTING else d.group} {d.flags} {d.key}\n" for d in entries)
    run = subprocess.run([str(exe)] + (["--bench"] if bench else []),
                         input=(base + items).encode("ascii"), capture_output=True,
                         cwd=exe.parent, timeout=45)
    require(run.returncode == 0, f"Native fixture failed ({run.returncode}): {run.stderr[:300]!r}")
    result = dict((k, int(v)) for k, v in re.findall(r"(\w+)=(\d+)", run.stdout.decode()))
    require(result.get("base") == len(rows) == 528 and result["custom"] == len(entries)
            and result["queries"] >= len(rows) * 4, "Unexpected fixture count")
    return result


def analyze(game, workshop, ids=DEFAULT_MODS):
    rows, files = build.make_payload()
    require(not re.search(rb'\bparent_window_name\s*=\s*"?raid_filter\b', files[GUI]) and
            re.search(rb'name\s*=\s*"nbv_entry_window"\s+orientation\s*=\s*lower_right\b', files[UI]),
            "Entry is not independent of the map overlay")
    mount_names = [v.value for field in parse_script(files["descriptor.mod"].decode(), "descriptor.mod")
                   if field.key == "dependencies" for v in field.value]
    standard = {r["key"] for r in rows}
    docs = (game / "documentation/modifiers_documentation.md").read_text("utf-8-sig")
    metric_types = check_metrics.index(docs, rows)
    require({r["id"] for r in rows if metric_types[r["key"]][0] != "literal"} == INDIRECT,
            "The current documentation changed the indirect metric set")
    fixed = profile(game, None)[2]
    require(standard.intersection(fixed) == set(EXISTING), "Review overlapping definitions")
    report = []
    with fixture() as test:
        for id_ in (None, *ids):
            path = workshop / str(id_) if id_ else None
            meta, folders, entries, anchor, fingerprint = profile(game, path)
            common = [k for k in files if k.startswith(("common/", "events/", "interface/"))]
            risk = sorted(folder for folder in folders if any(covered(f, [folder]) for f in common))
            if id_ in build.OVERHAULS:
                require(meta["name"] == build.OVERHAULS[id_] and mount_names.count(meta["name"]) == 1,
                        f"Review load-order dependency for {id_}: {meta['name']}")
            collisions = sorted(k for k in files if path and (path / k).exists() and k != "descriptor.mod")
            require(not collisions, f"Conflicting file names: {collisions}")
            geometry = check_layout.inspect(rows, files, game, path, folders)
            data = check_metrics.inspect(game, path, folders, metric_types, entries)
            require(path or not data["review"], "Unresolved base game metric inputs")
            found = exercise(test, rows, list(entries.values()))
            extras = [r for r in entries.values() if r.key not in fixed and r.key not in standard]
            candidates = [r for r in extras if r.group]
            labels = {"english": translations(path, "english", candidates)} if path else {}
            if id_ in build.OVERHAULS:
                require(not labels["english"]["unresolved"],
                        f"Review untranslated definitions for {id_}: {labels['english']['unresolved']}")
            if id_ in TRANSLATIONS:
                cn = workshop / str(TRANSLATIONS[id_])
                if (cn / "descriptor.mod").is_file():
                    desc = parse_script((cn/"descriptor.mod").read_text("utf-8-sig"), "translation")
                    version, = [e.value for e in desc if e.key == "supported_version"]
                    dependencies = [m.value for e in desc if e.key == "dependencies" for m in e.value]
                    require(fnmatchcase(VERSION, version) and meta["name"] in dependencies,
                            f"Review translation compatibility: {cn.name}")
                    labels["simp_chinese"] = translations(cn, "simp_chinese", candidates)
            report.append(dict(workshop=id_, name=meta.get("name", "Base"), version=meta.get("version"),
                               supported=meta.get("supported_version", VERSION), inputs_sha256=fingerprint,
                               old_anchor=anchor, requires_last=risk, markers=geometry,
                               indirect=data["checked"], data_sha256=data["data_sha256"],
                               review={k:len(v) for k,v in data["review"].items()},
                               definitions=len(entries), additional=len(extras), labels=labels,
                               gui_references=references(game, path, folders, files),
                               country_candidates=len(candidates),
                               groups=dict(sorted(Counter(str(d.group) for d in candidates).items())),
                               formats=dict(sorted(Counter(d.unit for d in candidates).items())),
                               offline_queries=found["queries"], game_tested=False))
    return report


def release_audit(game, workshop, original, ids=DEFAULT_MODS):
    """Require all local payloads. No claims about Steam or in-game activation."""
    version = json.loads((game / "launcher-settings.json").read_bytes())["rawVersion"]
    require(version == VERSION and (game / "hoi4_rev.txt").read_text().strip() == release_target.REVISION,
            "Current release required for data inspection")
    names = release_target.inventory(game)
    # The maps below read common/ and interface/ from the base and each mod.
    # Refuse unexpected DLC overlays rather than ignoring new data silently.
    watched = {RAID, "interface/topbar.gui", "interface/countryarmyview.gui", "interface/countryofficercorpview.gui"}
    folders = ("modifier_definitions", "idea_tags", "unit_tags", "units", "resources", "ideologies",
               "buildings", "special_projects/specialization", "operations", "modifiers", "doctrines/folders")

    def overlay(raw):
        path = "/" + raw.casefold().replace("\\", "/")
        return any(path.endswith("/" + w) for w in watched) or (
            path.endswith(".txt") and any(path.rsplit("/",1)[0].endswith("/common/" + f) for f in folders))

    for folder in ("dlc", "integrated_dlc"):
        for file in (game / folder).rglob("*"):
            if file.suffix.lower() == ".zip":
                with ZipFile(file) as archive:
                    require(not any(map(overlay, archive.namelist())), f"Review DLC layers in {file.name}")
            else:
                require(not overlay(file.as_posix()), f"Review DLC layer {file.name}")
    rows, _ = build.make_payload()
    result = check_layout.verify_grid(game, original, rows)
    return dict(version=VERSION, dlc_files=len(names), integrated=len(release_target.INTEGRATED),
                base=result, profiles=analyze(game, workshop, ids))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("game", type=Path)
    p.add_argument("workshop", type=Path)
    p.add_argument("ids", nargs="*", type=int)
    p.add_argument("--image", type=Path, help="Verified current original EXE (never launched)")
    opts = p.parse_args()
    print(json.dumps(release_audit(opts.game, opts.workshop, opts.image or opts.game / "hoi4.exe",
                                  opts.ids or DEFAULT_MODS), ensure_ascii=False, indent=2))
