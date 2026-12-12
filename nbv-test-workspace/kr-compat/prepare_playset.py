"""Prepare an isolated copy of the user's enabled playset, replacing only NBV."""
import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import re

BASE = Path(__file__).resolve().parent
WORKSPACE = BASE.parents[1]
OUTPUT = BASE / "full-playset"
NBV_WORKSHOP_ID = "3826858105"


def field(text, name):
    match = re.search(r'^\s*' + re.escape(name) + r'\s*=\s*"([^"\r\n]*)"', text, re.M)
    return match.group(1) if match else None


def is_nbv(reference, text, source_name):
    path = field(text, "path") or ""
    path_leaf = path.replace("\\", "/").rstrip("/").rsplit("/", 1)[-1].casefold()
    return (
        field(text, "remote_file_id") == NBV_WORKSHOP_ID
        or Path(reference).name.casefold() == "ugc_" + NBV_WORKSHOP_ID + ".mod"
        or path_leaf in {NBV_WORKSHOP_ID, "nbv-national-buff", "hoi4-national-buff"}
        or field(text, "name") in {source_name, "国家BUFF统计 UI", "国家BUFF统计界面", "国家修正统计"}
    )


def resolve_descriptor(text, user_profile):
    """Make relative payload paths work in the isolated profile; retain all metadata."""
    found = False
    for name in ("path", "archive"):
        value = field(text, name)
        if value is None:
            continue
        found = True
        payload = Path(value)
        if not payload.is_absolute():
            payload = user_profile / payload
        payload = payload.resolve(strict=True)
        pattern = r'(^\s*' + name + r'\s*=\s*)"[^"\r\n]*"'
        text = re.sub(pattern, lambda m: m.group(1) + '"' + payload.as_posix() + '"', text, flags=re.M)
    if not found:
        raise ValueError("Enabled descriptor has neither path nor archive")
    return text


def clean_generated_descriptors(profile, enabled):
    """Remove only our own unused .mod files; engines may scan disabled duplicates."""
    profile = profile.resolve(strict=True)
    profile.relative_to(BASE)
    mod_dir = (profile / "mod").resolve(strict=True)
    mod_dir.relative_to(profile)
    active_paths = {(profile / reference).resolve(strict=True) for reference in enabled}
    removed = []
    for path in mod_dir.glob("*.mod"):
        resolved = path.resolve(strict=True)
        resolved.relative_to(mod_dir)
        if resolved in active_paths:
            continue
        generated = path.name in {"kr.mod", "nbv.mod", "kr_nbv_test.mod"} or re.fullmatch(r"playset_\d+_[^/\\]+\.mod", path.name)
        if not generated:
            raise ValueError("Unexpected inactive descriptor in isolated profile; left untouched: " + str(path))
        # All final targets are verified inside this isolated profile/mod. No recursion.
        path.unlink()
        removed.append(path.name)
    names = []
    for reference in enabled:
        name = field((profile / reference).read_text(encoding="utf-8-sig"), "name")
        if not name:
            raise ValueError("Enabled descriptor has no name: " + reference)
        names.append(name)
    duplicates = sorted({name for name in names if names.count(name) > 1})
    if duplicates:
        raise ValueError("Duplicate enabled descriptor names: " + repr(duplicates))
    if len(list(mod_dir.glob("*.mod"))) != len(enabled):
        raise ValueError("Isolated descriptor count differs from enabled count")
    return removed, names


def prepare(mod_root, kr_root, mode, user_profile, output_root=OUTPUT):
    mod_root = mod_root.resolve(strict=True)
    user_profile = user_profile.resolve(strict=True)
    output_root = output_root.resolve()
    # The helper must never write into a user's real profile or subscriptions.
    output_root.relative_to(BASE)
    if output_root == BASE:
        raise ValueError("Full-playset output must use its own subdirectory")
    source_playset_path = user_profile / "dlc_load.json"
    original_playset = source_playset_path.read_bytes()
    source_playset = json.loads(original_playset.decode("utf-8-sig"))
    original_enabled = source_playset["enabled_mods"]
    source_name = field((mod_root / "descriptor.mod").read_text(encoding="utf-8-sig"), "name")
    resolved_entries = []
    for reference in original_enabled:
        descriptor_path = (user_profile / reference).resolve(strict=True)
        descriptor_path.relative_to(user_profile / "mod")
        text = descriptor_path.read_text(encoding="utf-8-sig")
        replacement = is_nbv(reference, text, source_name)
        resolved_entries.append({
            "source_reference": reference,
            "source_descriptor": str(descriptor_path),
            "source_sha256": hashlib.sha256(descriptor_path.read_bytes()).hexdigest(),
            "name": field(text, "name"),
            "workshop_id": field(text, "remote_file_id"),
            "replaced_nbv": replacement,
            "text": None if replacement else resolve_descriptor(text, user_profile),
        })
    # Import under a unique name so the generated thin prepare.py shim cannot shadow it.
    spec = importlib.util.spec_from_file_location("nbv_kr_prepare_core", BASE / "prepare.py")
    core = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(core)
    core.BASE = output_root
    manifest = core.prepare(mod_root, kr_root, mode)
    profile = output_root / "profile"
    enabled = []
    mapping = []
    nbv_inserted = False
    for index, entry in enumerate(resolved_entries, 1):
        text = entry.pop("text")
        if entry["replaced_nbv"]:
            target = "mod/nbv.mod" if not nbv_inserted else None
            if not nbv_inserted:
                enabled.append(target)
                nbv_inserted = True
        else:
            # Unique ordinal prefix preserves duplicates and avoids filename collisions.
            target = "mod/playset_{:02d}_{}".format(index, Path(entry["source_reference"]).name)
            core.write(profile / target, text)
            enabled.append(target)
        entry["isolated_reference"] = target
        mapping.append(entry)
    if not nbv_inserted:
        enabled.append("mod/nbv.mod")
    enabled.append("mod/kr_nbv_test.mod")
    isolated_playset = dict(source_playset)
    isolated_playset["enabled_mods"] = enabled
    core.write(profile / "dlc_load.json", json.dumps(isolated_playset, ensure_ascii=False, indent=2) + "\n")
    removed_descriptors, enabled_names = clean_generated_descriptors(profile, enabled)
    manifest.update({
        "playset_kind": "user-current-replacing-nbv",
        "source_playset": str(source_playset_path),
        "source_playset_sha256": hashlib.sha256(original_playset).hexdigest(),
        "original_enabled_count": len(original_enabled),
        "isolated_enabled_count": len(enabled),
        "original_enabled_mods": original_enabled,
        "isolated_enabled_mods": enabled,
        "replaced_nbv_count": sum(entry["replaced_nbv"] for entry in mapping),
        "descriptor_mapping": mapping,
        "removed_inactive_generated_descriptors": removed_descriptors,
        "expected_active_mod_names": enabled_names,
        "descriptor_names_unique": True,
    })
    if source_playset_path.read_bytes() != original_playset:
        raise RuntimeError("User playset changed during preparation; run preparation again")
    core.write(output_root / "prepared.json", json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mod-root", type=Path, default=WORKSPACE / "nbv-national-buff")
    parser.add_argument("--kr-root", type=Path, default=Path("E:/Steam/steamapps/workshop/content/394360/1521695605"))
    parser.add_argument("--mode", choices=("open", "rows", "tooltips"), default="tooltips")
    parser.add_argument("--user-profile", type=Path, default=Path.home() / "Documents/Paradox Interactive/Hearts of Iron IV")
    parser.add_argument("--output-root", type=Path, default=OUTPUT)
    args = parser.parse_args()
    manifest = prepare(args.mod_root, args.kr_root, args.mode, args.user_profile, args.output_root)
    print(json.dumps({key: manifest[key] for key in ("run_id", "mode", "profile", "mod_root", "original_enabled_count", "isolated_enabled_count", "replaced_nbv_count", "source_playset_sha256")}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
