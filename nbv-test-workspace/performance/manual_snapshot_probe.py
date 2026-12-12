"""Prepare a separate KR/LKMT snapshot acceptance profile, never launch a game."""
import argparse
import importlib.util
import json
from pathlib import Path
import sys

BASE = Path(__file__).resolve().parent
WORKSPACE = BASE.parents[1]
WORKSHOP = Path("E:/Steam/steamapps/workshop/content/394360")


def prepare(args):
    mod = args.mod_root.resolve(strict=True)
    metrics = json.loads((mod / "tools/data/metric-index.json").read_text(encoding="utf-8-sig"))["records"]
    layout = json.loads((mod / "tools/data/display-layout.json").read_text(encoding="utf-8-sig"))["records"]
    sources = json.loads((mod / "tools/data/source-display-manifest.json").read_text(encoding="utf-8-sig"))["records"]
    def source(ident):
        found = [s for s in sources if s["source_id"] == ident and s["key"] == "army_org_factor" and s["profile"] in {"kr_shared", "kr_lkmt"}]
        if len(found) != 1 or not found[0].get("snapshot_function"):
            raise ValueError(f"Completed snapshot build required for {ident}: {len(found)} matches")
        row = found[0]
        expected = f'nbv_snapshot_source_values^{row["index"]}'
        if row.get("snapshot_variable", expected) != expected:
            raise ValueError(f"Unexpected source snapshot variable: {row}")
        return row
    idea, dynamic = source("CHI_army_discipline_idea"), source("GER_The_Shogunate")
    if idea["metric_id"] != dynamic["metric_id"]:
        raise ValueError("Probe metrics differ")
    metric = idea["metric_id"]
    effects = (mod / "common/scripted_effects/nbv_effects.txt").read_text(encoding="utf-8-sig")
    if "nbv_capture_source_snapshot = yes" not in effects or "nbv_view_revision" not in effects:
        raise ValueError("Snapshot build is not ready")
    spec = importlib.util.spec_from_file_location("perf_prepare", BASE / "prepare.py")
    perf = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = perf
    spec.loader.exec_module(perf)
    # Separate pointer and unique run directories: never alter a running baseline.
    perf.BASE = BASE / "manual-snapshot"
    args.skip_tooltip_override = True
    args.phase_hours = 24
    perf.prepare(args)
    pointer = perf.BASE / "prepared.json"
    manifest = json.loads(pointer.read_text(encoding="utf-8"))
    addon, run = Path(manifest["addon"]), Path(manifest["run"])
    run_id = manifest["run_id"]
    lines = []
    assertions = []

    def assertion(name, trigger):
        assertions.append(name)
        lines.extend([f' if = {{ limit = {{ {trigger} }} log = "NBV_SNAPSHOT_ASSERT {name} PASS" }}',
                      f' else = {{ log = "NBV_SNAPSHOT_ASSERT {name} FAIL" }}'])

    def metric_check(phase, compare_native=False):
        lines.append(" set_variable = { nbv_probe_metric_mismatches = 0 }")
        for row in metrics:
            ident = row["id"]
            expected = "ROOT.modifier@" + row["key"] if compare_native else f"nbv_probe_saved_total_{ident}"
            lines.extend([f" if = {{ limit = {{ NOT = {{ check_variable = {{ nbv_snapshot_total_{ident} = {expected} }} }} }}",
                          "  add_to_variable = { nbv_probe_metric_mismatches = 1 }",
                          f'  log = "NBV_SNAPSHOT_METRIC_FAIL phase={phase} id={ident} actual=[?nbv_snapshot_total_{ident}|5] expected=[?{expected}|5]"', " }"])
        assertion(f"all_{len(metrics)}_{phase}", "check_variable = { nbv_probe_metric_mismatches = 0 }")

    def save_metrics():
        lines.extend(f' set_variable = {{ nbv_probe_saved_total_{r["id"]} = nbv_snapshot_total_{r["id"]} }}' for r in metrics)

    def source_check(phase, idea_value, dynamic_value):
        for case, row, value in (("idea", idea, idea_value), ("dynamic", dynamic, dynamic_value)):
            variable = f'nbv_snapshot_source_values^{row["index"]}'
            assertion(f"{phase}_{case}", f"check_variable = {{ {variable} = {value} }}")
            lines.append(f' log = "NBV_SNAPSHOT_SOURCE phase={phase} case={case} value=[?{variable}|5] text=[{row["snapshot_function"]}] END_NBV_SNAPSHOT_SOURCE"')
        lines.extend([f" set_temp_variable = {{ nbv_entry_id = {metric} }}",
                      f' log = "NBV_SNAPSHOT_TOOLTIP phase={phase} text=[NBVRowTooltip] END_NBV_SNAPSHOT_TOOLTIP"'])

    def scan_pages():
        lines.extend([" set_variable = { nbv_probe_cells_passed = 0 }", " set_country_flag = nbv_show_zero"])
        for page, category in enumerate(("政治", "工业", "陆军", "海军", "空军", "情报"), 1):
            lines.extend([f" nbv_select_page_{page} = yes", " if = { limit = { nbv_prepare_view = yes }"])
            for band, columns in (("high", 3), ("low", 4)):
                items = [r for r in layout if r["category"] == category and r["display_priority_band"] == band]
                for index, row in enumerate(items):
                    slot = index % columns + 1
                    list_row = (index // columns * columns + 1) * (1 if band == "high" else -1)
                    ident = row["id"]
                    lines.extend([f"  set_temp_variable = {{ nbv_row_id = {list_row} }}",
                                  f"  if = {{ limit = {{ nbv_resolve_{band}_{slot} = yes }}",
                                  f"   if = {{ limit = {{ check_variable = {{ nbv_entry_id = {ident} }} }} add_to_variable = {{ nbv_probe_cells_passed = 1 }} }}",
                                  f'   else = {{ log = "NBV_SNAPSHOT_CELL_FAIL page={page} expected={ident} resolved=[?nbv_entry_id|0]" }}',
                                  f'   log = "NBV_SNAPSHOT_CELL page={page} expected={ident} resolved=[?nbv_entry_id|0] name=[NBVRowName] value=[NBVRowValue] END_NBV_SNAPSHOT_CELL"',
                                  f'   log = "NBV_SNAPSHOT_CELL_TOOLTIP page={page} metric={ident} text=[NBVRowTooltip] END_NBV_SNAPSHOT_CELL_TOOLTIP"',
                                  "  }", f'  else = {{ log = "NBV_SNAPSHOT_CELL_FAIL page={page} expected={ident} resolver=false" }}'])
            lines.extend([" }", f' else = {{ log = "NBV_SNAPSHOT_PAGE_FAIL page={page}" }}'])
        assertion(f"all_{len(layout)}_cells", f"check_variable = {{ nbv_probe_cells_passed = {len(layout)} }}")
        lines.append(" nbv_select_page_3 = yes")

    lines.extend(["nbv_snapshot_probe_run = {", f' log = "NBV_SNAPSHOT_BEGIN run={run_id}"',
                  " nbv_close = yes", " remove_ideas = CHI_army_discipline_idea",
                  " if = { limit = { has_dynamic_modifier = GER_The_Shogunate } remove_dynamic_modifier = { modifier = GER_The_Shogunate } }",
                  " force_update_dynamic_modifier = yes", " set_variable = { nbv_probe_native_base = modifier@army_org_factor }",
                  " add_ideas = CHI_army_discipline_idea", " set_variable = { GER_shogunate_army_org_factor = 0.07 }",
                  " add_dynamic_modifier = { modifier = GER_The_Shogunate }", " force_update_dynamic_modifier = yes",
                  " nbv_open = yes"])
    assertion("source_array_size", f"check_variable = {{ nbv_snapshot_source_values^num = {len(sources) + 1} }}")
    scan_pages()
    metric_check("initial", True)
    source_check("initial", "0.15", "0.07")
    save_metrics()
    lines.extend([" set_variable = { nbv_probe_saved_revision = nbv_view_revision }",
                  " remove_ideas = CHI_army_discipline_idea", " set_variable = { GER_shogunate_army_org_factor = 0.19 }",
                  " force_update_dynamic_modifier = yes"])
    assertion("native_changed", f"NOT = {{ check_variable = {{ ROOT.modifier@army_org_factor = nbv_snapshot_total_{metric} }} }}")
    metric_check("stale")
    source_check("stale", "0.15", "0.07")
    assertion("revision_stale", "check_variable = { nbv_view_revision = nbv_probe_saved_revision }")
    # Visit every page and toggle the zero filter in both directions; no capture.
    for page in range(1, 7):
        lines.extend([f" nbv_select_page_{page} = yes", " nbv_toggle_zero_filter = yes", " nbv_toggle_zero_filter = yes"])
    lines.append(" nbv_select_page_3 = yes")
    metric_check("after_navigation")
    source_check("after_navigation", "0.15", "0.07")
    assertion("navigation_redrew", "NOT = { check_variable = { nbv_view_revision = nbv_probe_saved_revision } }")
    lines.append(" nbv_refresh = yes")
    metric_check("refreshed", True)
    source_check("refreshed", "0", "0.19")
    lines.extend([" set_variable = { GER_shogunate_army_org_factor = 0 }", " force_update_dynamic_modifier = yes"])
    source_check("zero_before_refresh", "0", "0.19")
    lines.append(" nbv_refresh = yes")
    metric_check("zero_refreshed", True)
    source_check("zero_refreshed", "0", "0")
    lines.extend([" remove_dynamic_modifier = { modifier = GER_The_Shogunate }", " force_update_dynamic_modifier = yes", " nbv_refresh = yes"])
    metric_check("removed_refreshed", True)
    source_check("removed_refreshed", "0", "0")
    lines.extend([" nbv_close = yes", " add_ideas = CHI_army_discipline_idea", " set_variable = { GER_shogunate_army_org_factor = 0.07 }",
                  " add_dynamic_modifier = { modifier = GER_The_Shogunate }", " force_update_dynamic_modifier = yes", " nbv_open = yes"])
    metric_check("reopened", True)
    source_check("reopened", "0.15", "0.07")
    lines.append(" nbv_select_page_3 = yes")
    save_metrics()
    lines.extend([" set_variable = { nbv_probe_saved_revision = nbv_view_revision }",
                  " remove_ideas = CHI_army_discipline_idea", " set_variable = { GER_shogunate_army_org_factor = 0.19 }",
                  " force_update_dynamic_modifier = yes",
                  " country_event = { id = nbv_perf.11 hours = 1 }",
                  f' log = "NBV_SNAPSHOT_SYNC_END run={run_id} revision=[?nbv_view_revision|0] game=[?global.date.GetDateString]"', "}", ""])
    for phase in ("unpaused_1h", "unpaused_25h", "unpaused_49h"):
        lines.extend([f"nbv_snapshot_probe_{phase} = {{",
                      f' log = "NBV_SNAPSHOT_WATCH phase={phase} game=[?global.date.GetDateString] revision=[?nbv_view_revision|0]"'])
        assertion(f"{phase}_GER_player", "is_ai = no")
        assertion(f"{phase}_open", "has_country_flag = nbv_window_open")
        assertion(f"{phase}_revision_unchanged", "check_variable = { nbv_view_revision = nbv_probe_saved_revision }")
        metric_check(phase)
        source_check(phase, "0.15", "0.07")
        if phase == "unpaused_49h":
            lines.append(f' log = "NBV_SNAPSHOT_END run={run_id} game=[?global.date.GetDateString]"')
        lines.extend(["}", ""])
    perf.write(addon / "common/scripted_effects/nbv_snapshot_probe_effects.txt", "\n".join(lines))
    perf.write(addon / "common/on_actions/zzz_nbv_perf_on_actions.txt",
               "on_actions = { on_startup = { effect = { GER = { country_event = { id = nbv_perf.10 } } } } }\n")
    perf.write(addon / "events/nbv_perf_events.txt", "\n".join([
        "add_namespace = nbv_perf",
        "country_event = { id = nbv_perf.10 hidden = yes is_triggered_only = yes immediate = { nbv_snapshot_probe_run = yes } }",
        "country_event = { id = nbv_perf.11 hidden = yes is_triggered_only = yes immediate = { nbv_snapshot_probe_unpaused_1h = yes country_event = { id = nbv_perf.12 hours = 24 } } }",
        "country_event = { id = nbv_perf.12 hidden = yes is_triggered_only = yes immediate = { nbv_snapshot_probe_unpaused_25h = yes country_event = { id = nbv_perf.13 hours = 24 } } }",
        "country_event = { id = nbv_perf.13 hidden = yes is_triggered_only = yes immediate = { nbv_snapshot_probe_unpaused_49h = yes } }", "",
    ]))
    manifest.update(probe_kind="manual_snapshot", expected_assertions=assertions, metric_count=len(metrics),
                    expected_cells=len(layout), expected_cell_ids=[r["id"] for r in layout], source_array_size=len(sources) + 1,
                    probes={"idea": idea, "dynamic": dynamic}, stages=["unpaused_1h", "unpaused_25h", "unpaused_49h"],
                    total_game_hours=49, tooltip_dispatch_patched=0,
                    no_source_tooltip_key_counts={}, baseline_pointer_untouched=str(BASE / "prepared.json"))
    for destination in (pointer, run / "prepared.json"):
        perf.write(destination, json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")
    return {k: manifest[k] for k in ("run_id", "run", "profile", "addon", "probe_kind", "metric_count", "total_game_hours", "tooltip_dispatch_patched")}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mod-root", type=Path, default=WORKSPACE / "nbv-national-buff")
    parser.add_argument("--kr-root", type=Path, default=WORKSHOP / "1521695605")
    parser.add_argument("--kr-cn-root", type=Path, default=WORKSHOP / "2946487287")
    parser.add_argument("--lkmt-root", type=Path, default=WORKSHOP / "3131170989")
    print(json.dumps(prepare(parser.parse_args()), ensure_ascii=False, indent=2))
