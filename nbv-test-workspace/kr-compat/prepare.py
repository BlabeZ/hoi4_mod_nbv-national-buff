"""Prepare (never launch) a three-mod Kaiserreich/NBV isolated regression profile."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import uuid

BASE = Path(__file__).resolve().parent
WORKSPACE = BASE.parents[1]
CATEGORIES = ["政治", "工业", "陆军", "海军", "空军", "情报"]


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))


def descriptor(root):
    raw = (root / "descriptor.mod").read_text(encoding="utf-8-sig")
    # Preserve replace_path, dependencies, version, and tags for the actual mod.
    raw = re.sub(r'(?m)^\s*(?:path|archive|remote_file_id)\s*=.*\n?', "", raw)
    return raw.rstrip() + '\npath="' + root.as_posix() + '"\n'


def prepare(mod_root, kr_root, mode):
    mod_root = mod_root.resolve(strict=True)
    kr_root = kr_root.resolve(strict=True)
    profile = BASE / "profile"
    addon = BASE / "addon"
    run_id = uuid.uuid4().hex
    layout_path = mod_root / "tools/data/display-layout.json"
    if not layout_path.exists():
        layout_path = WORKSPACE / "nbv-national-buff/tools/data/display-layout.json"
    records = json.loads(layout_path.read_text(encoding="utf-8-sig"))["records"]
    pages = []
    lines = [
        "kr_nbv_run = {",
        f' log = "KR_NBV_BEGIN run={run_id} mode={mode} country=[ROOT.GetTag]"',
        " nbv_open = yes",
        ' log = "KR_NBV_OPENED page=[?nbv_page|0]"',
        ' if = { limit = { has_country_flag = nbv_window_open check_variable = { nbv_page = 1 } } log = "KR_NBV_ASSERT first_open PASS" }',
        ' else = { log = "KR_NBV_ASSERT first_open FAIL" }',
    ]
    if mode != "open":
        for page, category in enumerate(CATEGORIES, 1):
            items = [r for r in records if r["category"] == category]
            bands = {band: [r for r in items if r["display_priority_band"] == band] for band in ("high", "low")}
            pages.append({"page": page, "category": category, "high": len(bands["high"]), "low": len(bands["low"])})
            lines += [
                f" nbv_select_page_{page} = yes",
                f' log = "KR_NBV_PAGE page={page} phase=before_prepare"',
                " if = { limit = { nbv_prepare_view = yes }",
                f'  log = "KR_NBV_PAGE page={page} phase=prepared high=[?nbv_high_count|0] low=[?nbv_low_count|0]"',
                f'  if = {{ limit = {{ check_variable = {{ nbv_high_count = {len(bands["high"])} }} check_variable = {{ nbv_low_count = {len(bands["low"])} }} }} log = "KR_NBV_ASSERT counts_{page} PASS" }}',
                f'  else = {{ log = "KR_NBV_ASSERT counts_{page} FAIL" }}',
            ]
            for band, columns in (("high", 3), ("low", 4)):
                for index, record in enumerate(bands[band]):
                    slot = index % columns + 1
                    row = (index // columns * columns + 1) * (1 if band == "high" else -1)
                    ident = record["id"]
                    lines += [
                        f"  set_temp_variable = {{ nbv_row_id = {row} }}",
                        f'  log = "KR_NBV_BEFORE_CELL page={page} band={band} row={row} slot={slot} expected={ident}"',
                        f"  if = {{ limit = {{ nbv_resolve_{band}_{slot} = yes }}",
                        f'   if = {{ limit = {{ check_variable = {{ nbv_entry_id = {ident} }} }} log = "KR_NBV_ASSERT cell_{ident} PASS" }}',
                        f'   else = {{ log = "KR_NBV_ASSERT cell_{ident} FAIL" }}',
                        f'   log = "KR_NBV_CELL page={page} expected={ident} resolved=[?nbv_entry_id|0] name=[NBVRowName] value=[NBVRowValue] END_KR_NBV_CELL"',
                    ]
                    if mode == "tooltips":
                        lines += [
                            f'   log = "KR_NBV_BEFORE_TOOLTIP page={page} metric={ident}"',
                            f'   log = "KR_NBV_TOOLTIP page={page} metric={ident} text=[NBVRowTooltip] END_KR_NBV_TOOLTIP"',
                        ]
                    lines += ["  }", f'  else = {{ log = "KR_NBV_ASSERT resolver_{ident} FAIL" }}']
            lines += [" }", f' else = {{ log = "KR_NBV_ASSERT prepare_{page} FAIL" }}', f' log = "KR_NBV_PAGE page={page} phase=end"']
    # In open mode preserve the first-page test; the full modes check last-page memory.
    remembered = 1 if mode == "open" else 6
    lines += [
        " nbv_close = yes",
        ' if = { limit = { NOT = { has_country_flag = nbv_window_open } } log = "KR_NBV_ASSERT closed PASS" }',
        ' else = { log = "KR_NBV_ASSERT closed FAIL" }',
        " nbv_open = yes",
        f' if = {{ limit = {{ has_country_flag = nbv_window_open check_variable = {{ nbv_page = {remembered} }} }} log = "KR_NBV_ASSERT reopen_memory PASS" }}',
        ' else = { log = "KR_NBV_ASSERT reopen_memory FAIL" }',
        f' log = "KR_NBV_END run={run_id} mode={mode} page=[?nbv_page|0]"',
        "}",
    ]
    write(addon / "common/scripted_effects/kr_nbv_effects.txt", "\n".join(lines) + "\n")
    write(addon / "common/on_actions/zzz_kr_nbv_on_actions.txt", "on_actions = { on_startup = { effect = { GER = { country_event = { id = kr_nbv.1 } } } } }\n")
    write(addon / "events/kr_nbv_events.txt", "add_namespace = kr_nbv\ncountry_event = { id = kr_nbv.1 hidden = yes is_triggered_only = yes immediate = { kr_nbv_run = yes } }\n")
    addon_desc = 'name="KR NBV isolated regression"\nsupported_version="1.19.*"\n'
    write(addon / "descriptor.mod", addon_desc)
    write(profile / "mod/kr.mod", descriptor(kr_root))
    write(profile / "mod/nbv.mod", descriptor(mod_root))
    write(profile / "mod/kr_nbv_test.mod", addon_desc + 'path="' + addon.as_posix() + '"\n')
    write(profile / "dlc_load.json", json.dumps({"disabled_dlcs": [], "enabled_mods": ["mod/kr.mod", "mod/nbv.mod", "mod/kr_nbv_test.mod"]}) + "\n")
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
lastplayer="KR NBV isolated regression"
hints=no
''')
    manifest = {"run_id": run_id, "mode": mode, "mod_root": str(mod_root), "kr_root": str(kr_root), "profile": str(profile), "addon": str(addon), "layout": str(layout_path), "layout_sha256": hashlib.sha256(layout_path.read_bytes()).hexdigest(), "displayed_count": len(records), "pages": pages}
    write(BASE / "prepared.json", json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")
    return manifest


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mod-root", type=Path, default=WORKSPACE / "nbv-national-buff")
    parser.add_argument("--kr-root", type=Path, default=Path("E:/Steam/steamapps/workshop/content/394360/1521695605"))
    parser.add_argument("--mode", choices=("open", "rows", "tooltips"), default="tooltips")
    args = parser.parse_args()
    print(json.dumps(prepare(args.mod_root, args.kr_root, args.mode), ensure_ascii=False, indent=2))
