"""Prepare (never launch) vanilla/KR snapshot-vs-live full-tooltip regression."""
import argparse
import importlib.util
import json
from pathlib import Path
import re
import sys

BASE = Path(__file__).resolve().parent
WORKSPACE = BASE.parents[1]
WORKSHOP = Path("E:/Steam/steamapps/workshop/content/394360")


def prepare(args):
    mod = args.mod_root.resolve(strict=True)
    metrics = json.loads((mod / "tools/data/metric-index.json").read_text(encoding="utf-8-sig"))["records"]
    layout = json.loads((mod / "tools/data/display-layout.json").read_text(encoding="utf-8-sig"))["records"]
    source_manifest = json.loads((mod / "tools/data/source-display-manifest.json").read_text(encoding="utf-8-sig"))
    if source_manifest.get("version") != "0.1.14" or not all(r.get("snapshot_function") for r in source_manifest["records"]):
        raise ValueError("Completed 0.1.14 snapshot source build required")
    source_count = len(source_manifest["records"])
    del source_manifest
    metric_by_id = {r["id"]: r for r in metrics}
    spec = importlib.util.spec_from_file_location("generic_perf_prepare", BASE / "prepare.py")
    perf = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = perf
    spec.loader.exec_module(perf)
    # Separate pointer and unique snapshot directory for each dataset.
    perf.BASE = BASE / "generic-snapshot" / args.dataset
    args.skip_tooltip_override = True
    args.phase_hours = 24
    perf.prepare(args)
    pointer = perf.BASE / "prepared.json"
    prepared = json.loads(pointer.read_text(encoding="utf-8"))
    addon, profile, run = Path(prepared["addon"]), Path(prepared["profile"]), Path(prepared["run"])
    runtime = Path(prepared["mod_root"])
    enabled = (["mod/kr.mod", "mod/kr_cn.mod"] if args.dataset == "kr" else []) + ["mod/nbv.mod", "mod/nbv_perf.mod"]
    perf.write(profile / "dlc_load.json", json.dumps({"disabled_dlcs": [], "enabled_mods": enabled}) + "\n")
    localisation_counts = {}
    for locale in ("english", "simp_chinese"):
        original = (runtime / "localisation" / locale / f"nbv_l_{locale}.yml").read_text(encoding="utf-8-sig")
        keys = []
        seen = set()
        for ident_text, content in re.findall(r'^\s*nbv_row_tooltip_(\d+):\d*\s+"(.*)"\s*$', original, re.M):
            ident = int(ident_text)
            if ident not in metric_by_id:
                raise ValueError(f"Unexpected metric in localisation: {ident}")
            if content.count(f"nbv_snapshot_total_{ident}|") != 1 or content.count(f"$nbv_snapshot_sources_{ident}$") != 1:
                raise ValueError(f"Unexpected snapshot tooltip form: {locale}/{ident}")
            # Retain the exact title, icon, colour and numeric format. Only the
            # two data paths change to the existing live implementation.
            live = content.replace(f"nbv_snapshot_total_{ident}|", "ROOT.modifier@" + metric_by_id[ident]["key"] + "|")
            live = live.replace(f"$nbv_snapshot_sources_{ident}$", f"$nbv_sources_{ident}$")
            keys.append(f' nbv_generic_live_tooltip_{ident}:0 "{live}"')
            seen.add(ident)
        if seen != set(metric_by_id):
            raise ValueError(f"Missing tooltip IDs ({locale}): {sorted(set(metric_by_id) - seen)}")
        localisation_counts[locale] = len(keys)
        perf.write(addon / "localisation" / locale / f"nbv_generic_l_{locale}.yml", "\ufeffl_" + locale + ":\n" + "\n".join(keys) + "\n")
    perf.write(addon / "common/scripted_localisation/nbv_generic_localisation.txt", '''defined_text = {
 name = NBVGenericLiveTooltip
 text = {
  trigger = { meta_trigger = { text = { set_temp_variable = { nbv_loc_id = nbv_entry_id } } } }
  localization_key = "nbv_generic_live_tooltip_[?nbv_loc_id]"
 }
 text = { localization_key = nbv_empty_text }
}
''')
    assertions = []
    lines = ["nbv_generic_run = {", f' log = "NBV_GENERIC_BEGIN run={prepared["run_id"]} dataset={args.dataset} country=[ROOT.GetTag]"',
             " nbv_open = yes", " set_variable = { nbv_generic_metric_mismatches = 0 }"]
    def assertion(name, trigger):
        assertions.append(name)
        lines.extend([f' if = {{ limit = {{ {trigger} }} log = "NBV_GENERIC_ASSERT {name} PASS" }}',
                      f' else = {{ log = "NBV_GENERIC_ASSERT {name} FAIL" }}'])
    assertion("source_array_size", f"check_variable = {{ nbv_snapshot_source_values^num = {source_count + 1} }}")
    for row in metrics:
        ident, key = row["id"], row["key"]
        lines.extend([f" if = {{ limit = {{ NOT = {{ check_variable = {{ nbv_snapshot_total_{ident} = ROOT.modifier@{key} }} }} }}",
                      "  add_to_variable = { nbv_generic_metric_mismatches = 1 }",
                      f'  log = "NBV_GENERIC_METRIC_FAIL id={ident} snapshot=[?nbv_snapshot_total_{ident}|5] native=[?ROOT.modifier@{key}|5]"', " }",
                      f" set_temp_variable = {{ nbv_entry_id = {ident} }}",
                      f' log = "NBV_GENERIC_PAIR metric={ident} kind=live text=[NBVGenericLiveTooltip] END_NBV_GENERIC_PAIR"',
                      f" set_temp_variable = {{ nbv_entry_id = {ident} }}",
                      f' log = "NBV_GENERIC_PAIR metric={ident} kind=snapshot text=[NBVRowTooltip] END_NBV_GENERIC_PAIR"'])
    assertion(f"all_{len(metrics)}_native_totals", "check_variable = { nbv_generic_metric_mismatches = 0 }")
    lines.extend([" set_variable = { nbv_generic_cells_passed = 0 }", " set_country_flag = nbv_show_zero"])
    pages = []
    for page, category in enumerate(("政治", "工业", "陆军", "海军", "空军", "情报"), 1):
        lines.extend([f" nbv_select_page_{page} = yes", " if = { limit = { nbv_prepare_view = yes }"])
        counts = {}
        for band, columns in (("high", 3), ("low", 4)):
            items = [r for r in layout if r["category"] == category and r["display_priority_band"] == band]
            counts[band] = len(items)
            for index, row in enumerate(items):
                slot = index % columns + 1
                list_row = (index // columns * columns + 1) * (1 if band == "high" else -1)
                ident = row["id"]
                lines.extend([f"  set_temp_variable = {{ nbv_row_id = {list_row} }}", f"  if = {{ limit = {{ nbv_resolve_{band}_{slot} = yes }}",
                              f"   if = {{ limit = {{ check_variable = {{ nbv_entry_id = {ident} }} }} add_to_variable = {{ nbv_generic_cells_passed = 1 }} }}",
                              f'   else = {{ log = "NBV_GENERIC_CELL_FAIL page={page} expected={ident} resolved=[?nbv_entry_id|0]" }}',
                              f'   log = "NBV_GENERIC_CELL page={page} expected={ident} resolved=[?nbv_entry_id|0] name=[NBVRowName] value=[NBVRowValue] END_NBV_GENERIC_CELL"',
                              f'   log = "NBV_GENERIC_CELL_TOOLTIP page={page} metric={ident} text=[NBVRowTooltip] END_NBV_GENERIC_CELL_TOOLTIP"',
                              "  }", f'  else = {{ log = "NBV_GENERIC_CELL_FAIL page={page} expected={ident} resolver=false" }}'])
        lines.extend([" }", f' else = {{ log = "NBV_GENERIC_PAGE_FAIL page={page}" }}'])
        pages.append(dict(page=page, category=category, **counts))
    assertion(f"all_{len(layout)}_cells", f"check_variable = {{ nbv_generic_cells_passed = {len(layout)} }}")
    lines.extend([" nbv_select_page_1 = yes", f' log = "NBV_GENERIC_END run={prepared["run_id"]} dataset={args.dataset}"', "}", ""])
    perf.write(addon / "common/scripted_effects/nbv_generic_effects.txt", "\n".join(lines))
    perf.write(addon / "common/on_actions/zzz_nbv_perf_on_actions.txt", "on_actions = { on_startup = { effect = { GER = { country_event = { id = nbv_perf.20 } } } } }\n")
    perf.write(addon / "events/nbv_perf_events.txt", "add_namespace = nbv_perf\ncountry_event = { id = nbv_perf.20 hidden = yes is_triggered_only = yes immediate = { nbv_generic_run = yes } }\n")
    prepared.update(probe_kind="generic_snapshot", dataset=args.dataset, mod_version="0.1.14", enabled_mods=enabled,
                    metric_count=len(metrics), expected_metric_ids=[r["id"] for r in metrics], expected_cells=len(layout),
                    expected_cell_ids=[r["id"] for r in layout], source_array_size=source_count + 1,
                    expected_assertions=assertions, pages=pages, live_tooltip_key_counts=localisation_counts,
                    stages=[], warmup_hours=0, total_game_hours=0, end_marker="NBV_GENERIC_END",
                    comparison="Compare the complete live and snapshot tooltip strings byte-for-byte per metric after the single initial capture.")
    for target in (pointer, run / "prepared.json"):
        perf.write(target, json.dumps(prepared, ensure_ascii=False, indent=2) + "\n")
    return {key: prepared[key] for key in ("run_id", "run", "profile", "addon", "dataset", "metric_count", "expected_cells", "source_array_size", "end_marker")}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", choices=("vanilla", "kr"), required=True)
    parser.add_argument("--mod-root", type=Path, default=WORKSPACE / "nbv-national-buff")
    parser.add_argument("--kr-root", type=Path, default=WORKSHOP / "1521695605")
    parser.add_argument("--kr-cn-root", type=Path, default=WORKSHOP / "2946487287")
    parser.add_argument("--lkmt-root", type=Path, default=WORKSHOP / "3131170989")
    print(json.dumps(prepare(parser.parse_args()), ensure_ascii=False, indent=2))
