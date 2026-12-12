"""Prepare an immutable, isolated KR + LKMT panel performance run; never launch."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
from datetime import datetime
import uuid

BASE = Path(__file__).resolve().parent
WORKSPACE = BASE.parents[1]
WORKSHOP = Path("E:/Steam/steamapps/workshop/content/394360")


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))


def descriptor(root):
    raw = (root / "descriptor.mod").read_text(encoding="utf-8-sig")
    raw = re.sub(r'(?m)^\s*(?:path|archive|remote_file_id)\s*=.*\n?', "", raw)
    return raw.rstrip() + '\npath="' + root.as_posix() + '"\n'


def patch_tooltips(raw):
    count = 0
    for band, slots in (("High", 3), ("Low", 4)):
        for slot in range(1, slots + 1):
            name = f"NBV{band}Tooltip{slot}"
            pattern = rf'(name\s*=\s*{name}\s*\n)'
            branch = (
                "    text = {\n"
                "        trigger = {\n"
                "            has_country_flag = nbv_perf_no_source\n"
                f"            nbv_resolve_{band.lower()}_{slot} = yes\n"
                "        }\n"
                '        localization_key = "nbv_perf_tooltip_[?nbv_entry_id]"\n'
                "    }\n"
            )
            raw, changed = re.subn(pattern, lambda m: m.group(1) + branch, raw)
            if changed != 1:
                raise ValueError(f"Expected exactly one {name}; found {changed}")
            count += changed
    return raw, count


def prepare(args):
    roots = {"kr": args.kr_root, "kr_cn": args.kr_cn_root,
             "lkmt": args.lkmt_root, "nbv": args.mod_root}
    roots = {key: value.resolve(strict=True) for key, value in roots.items()}
    for root in roots.values():
        if not (root / "descriptor.mod").is_file():
            raise ValueError(f"Missing descriptor.mod: {root}")
    run_id = uuid.uuid4().hex
    run = BASE / "runs" / (datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + run_id[:8])
    run.mkdir(parents=True, exist_ok=False)
    profile, addon, nbv = run / "profile", run / "addon", run / "nbv"
    nbv.mkdir()
    # Freeze only game-consumed content. Never modify/copy a user profile or saves.
    for child in roots["nbv"].iterdir():
        if child.is_file() and child.name == "descriptor.mod":
            shutil.copy2(child, nbv / child.name)
        elif child.is_dir() and child.name in {"common", "events", "history", "gfx", "interface", "localisation", "map", "sound", "music"}:
            shutil.copytree(child, nbv / child.name)
    frozen_hashes = {p.relative_to(nbv).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                     for p in sorted(nbv.rglob("*")) if p.is_file()}
    scripted_path = "common/scripted_localisation/nbv_scripted_localisation.txt"
    patched_count = 0
    if not getattr(args, "skip_tooltip_override", False):
        patched, patched_count = patch_tooltips((nbv / scripted_path).read_text(encoding="utf-8-sig"))
        write(addon / scripted_path, patched)
    key_counts = {}
    for locale in (() if getattr(args, "skip_tooltip_override", False) else ("english", "simp_chinese")):
        original = nbv / "localisation" / locale / f"nbv_l_{locale}.yml"
        keys = []
        for ident, content in re.findall(r'^\s*nbv_row_tooltip_(\d+):\d*\s+"(.*)"\s*$', original.read_text(encoding="utf-8-sig"), re.M):
            short = re.split(r'\$nbv_sources_\d+\$', content, maxsplit=1)[0]
            if short == content:
                raise ValueError(f"Source reference absent in tooltip {ident} ({locale})")
            keys.append(f' nbv_perf_tooltip_{ident}:0 "{short}"')
        if not keys:
            raise ValueError(f"No tooltip keys found: {original}")
        key_counts[locale] = len(keys)
        write(addon / "localisation" / locale / f"nbv_perf_l_{locale}.yml", "\ufeffl_" + locale + ":\n" + "\n".join(keys) + "\n")
    hours = args.phase_hours
    stages = ["closed_before", "open_no_source", "open_full_source", "closed_after"]
    event_lines = ["add_namespace = nbv_perf", ""]
    for index, stage in enumerate(stages):
        action = "nbv_close = yes" if index in (0, 3) else "nbv_open = yes"
        flag = "set_country_flag = nbv_perf_no_source" if index == 1 else "clr_country_flag = nbv_perf_no_source"
        event_lines += [
            "country_event = {", f" id = nbv_perf.{index + 1}", " hidden = yes", " is_triggered_only = yes", " immediate = {",
            f'  log = "NBV_PERF_BOUNDARY run={run_id} stage={stage} game=[?global.date.GetDateString] country=[ROOT.GetTag]"',
            '  if = { limit = { is_ai = no } log = "NBV_PERF_PLAYER PASS" }',
            '  else = { log = "NBV_PERF_PLAYER FAIL" }',
            "  set_variable = { nbv_page = 1 }", "  set_country_flag = nbv_show_zero", f"  {flag}", f"  {action}",
            f'  log = "NBV_PERF_STAGE_READY run={run_id} stage={stage} game=[?global.date.GetDateString]"',
            f"  country_event = {{ id = nbv_perf.{index + 2} hours = {hours} }}", " }", "}", "",
        ]
    event_lines += [
        "country_event = {", " id = nbv_perf.5", " hidden = yes", " is_triggered_only = yes", " immediate = {", "  nbv_close = yes",
        f'  log = "NBV_PERF_END run={run_id} game=[?global.date.GetDateString]"', " }", "}", "",
    ]
    write(addon / "events/nbv_perf_events.txt", "\n".join(event_lines))
    write(addon / "common/on_actions/zzz_nbv_perf_on_actions.txt", '\n'.join([
        "on_actions = { on_startup = { effect = { GER = {",
        " nbv_close = yes", " clr_country_flag = nbv_perf_no_source",
        f' log = "NBV_PERF_PREPARED run={run_id} warmup_hours=1 phase_hours={hours}"',
        " country_event = { id = nbv_perf.1 hours = 1 }", "} } } }", "",
    ]))
    addon_desc = 'name="NBV isolated performance probe"\nsupported_version="1.19.*"\n'
    write(addon / "descriptor.mod", addon_desc)
    roots["nbv"] = nbv
    enabled = []
    for key, root in roots.items():
        registration = f"mod/{key}.mod"
        write(profile / registration, descriptor(root))
        enabled.append(registration)
    write(profile / "mod/nbv_perf.mod", addon_desc + 'path="' + addon.as_posix() + '"\n')
    enabled.append("mod/nbv_perf.mod")
    write(profile / "dlc_load.json", json.dumps({"disabled_dlcs": [], "enabled_mods": enabled}) + "\n")
    write(profile / "settings.txt", '''language="l_simp_chinese"
graphics={
 size={ x=1366 y=768 }
 min_gui={ x=1280 y=720 }
 gui_scale=1.000000
 refreshRate=60
 fullScreen=no
 borderless=no
 shadows=no
 multi_sampling=0
 maxanisotropy=4
 gamma=50.000000
 vsync=yes
}
master_volume=0.000000
autosave="NEVER"
autosave_tocloud=no
save_career_to_cloud=no
save_as_binary=no
lastplayer="NBV isolated performance probe"
hints=no
''')
    manifest = {
        "run_id": run_id, "run": str(run), "profile": str(profile), "addon": str(addon),
        "source_mod_root": str(args.mod_root.resolve()), "mod_root": str(nbv),
        "roots": {key: str(root) for key, root in roots.items()}, "enabled_mods": enabled,
        "country": "GER", "warmup_hours": 1, "phase_hours": hours, "stages": stages,
        "total_game_hours": 1 + 4 * hours, "tooltip_dispatch_patched": patched_count,
        "no_source_tooltip_key_counts": key_counts, "frozen_runtime_sha256": frozen_hashes,
        "launch_arguments": ["-quickstart", "-nolauncher", "-debug", "-start_tag=GER"],
        "launch_notice": "Preparation only. Use an isolated runner to point gameDataPath at profile and restore it afterwards. No launcher/user files touched.",
    }
    write(run / "prepared.json", json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")
    write(BASE / "prepared.json", json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")
    return {key: value for key, value in manifest.items() if key != "frozen_runtime_sha256"}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mod-root", type=Path, default=WORKSPACE / "nbv-national-buff")
    parser.add_argument("--kr-root", type=Path, default=WORKSHOP / "1521695605")
    parser.add_argument("--kr-cn-root", type=Path, default=WORKSHOP / "2946487287")
    parser.add_argument("--lkmt-root", type=Path, default=WORKSHOP / "3131170989")
    parser.add_argument("--phase-hours", type=int, choices=(6, 12, 24, 48), default=24)
    print(json.dumps(prepare(parser.parse_args()), ensure_ascii=False, indent=2))
