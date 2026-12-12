"""Generate isolated real-definition lifecycle probes from the final manifest."""
import re


def lifecycle_script(rows, metrics, dataset, assertions):
    if dataset not in {"kx", "kx_kxx"}:
        return [], []
    active = {"kx_shared", dataset}
    eligible = [r for r in rows if r["profile"] in active]
    lines, probes = [], []

    def choose(ids, source_type, key=None, profile=None):
        candidates = [r for r in eligible if r["source_type"] == source_type
                      and (key is None or r["key"] == key) and (profile is None or r["profile"] == profile)]
        for ident in ids:
            found = [r for r in candidates if r["source_id"] == ident]
            if len(found) == 1:
                return found[0]
        return None

    idea = choose(["CHI_army_discipline_idea"], "idea", "army_org_factor")
    if idea is None:
        candidates = [r for r in eligible if r["source_type"] == "idea" and r["key"] == "army_org_factor"
                      and r["value_kind"] == "literal" and float(r["value_literal"]) != 0
                      and re.fullmatch(r"has_idea\s*=\s*\w+", r["activation_script"])]
        if not candidates:
            raise ValueError("No eligible KX static idea lifecycle probe")
        idea = sorted(candidates, key=lambda r: r["index"])[0]
    static_probes = [("base_idea", idea)]
    if dataset == "kx_kxx":
        extension = choose(["BEL_expand_ISJW"], "idea", "army_org_factor", "kx_kxx")
        if extension is None:
            candidates = [r for r in eligible if r["profile"] == "kx_kxx" and r["source_type"] == "idea"
                          and r["key"] == "army_org_factor" and r["value_kind"] == "literal"
                          and float(r["value_literal"]) != 0 and re.fullmatch(r"has_idea\s*=\s*\w+", r["activation_script"])]
            if not candidates:
                raise ValueError("No eligible KXX extension idea lifecycle probe")
            extension = sorted(candidates, key=lambda r: r["index"])[0]
        static_probes.append(("extension_idea", extension))
    # Prefer an actual same-ID value override represented on both family sides.
    opposite = "kx_kxx" if dataset == "kx" else "kx"
    opposite_rows = {(r["source_id"], r["key"]): r for r in rows if r["profile"] == opposite and r["source_type"] == "idea"}
    override = [r for r in eligible if r["profile"] == dataset and r["source_type"] == "idea"
                and r["value_kind"] == "literal" and float(r["value_literal"]) != 0
                and (r["source_id"], r["key"]) in opposite_rows
                and float(r["value_literal"]) != float(opposite_rows[(r["source_id"], r["key"])]["value_literal"])
                and re.fullmatch(r"has_idea\s*=\s*\w+", r["activation_script"])]
    overridden = next((r for r in override if r["source_id"] == "BUL_german_military_mission_idea" and r["key"] == "army_org_factor"), None)
    if not overridden:
        raise ValueError("Same-ID BUL_german_military_mission_idea override required")
    static_probes.append(("overridden_idea", overridden))
    legacy = [r for r in eligible if r["source_type"] == "legacy_advisor_idea" and r["value_kind"] == "literal"
              and r["source_id"].startswith("GER_") and float(r["value_literal"]) != 0]
    if not legacy:
        raise ValueError("KX legacy advisor source build is required for acceptance")
    # A stable GER candidate avoids transplanting foreign country-only gates.
    rank = {"political_power_factor": 0, "stability_factor": 1, "army_org_factor": 2}
    minister = choose(["GER_Carl_Schmitt_hog_ade"], "legacy_advisor_idea", "political_power_factor")
    if not minister:
        raise ValueError("Audited GER_Carl_Schmitt_hog_ade legacy advisor required")
    static_probes.append(("legacy_advisor", minister))
    merged_minister = choose(["AUS_kurt_schuschnigg_sec_pau"], "legacy_advisor_idea", "political_power_gain")
    if not merged_minister or abs(float(merged_minister["value_literal"]) - .06) > 1e-8:
        raise ValueError("Audited -0.04 + 0.10 = 0.06 merged legacy advisor required")
    static_probes.append(("legacy_merged", merged_minister))
    dynamic = choose(["GER_electoral_reform_modifier", "GER_mitteleuropa_strength_modifier", "GER_cartel_court_modifier"],
                     "dynamic_modifier_variable", "political_power_factor")
    if not dynamic:
        raise ValueError("No audited GER KX dynamic modifier variable probe")
    expression = dynamic.get("value_expression") or {}
    variable = expression.get("variable", "")
    if not re.fullmatch(r"(?:(?:GER|ROOT)\.)?GER_\w+", variable) or float(expression.get("coefficient", 1)) != 1 or float(expression.get("offset", 0)) != 0:
        raise ValueError(f"Unexpected GER dynamic expression: {expression}")
    variable = variable.removeprefix("GER.").removeprefix("ROOT.")

    def assertion(name, condition):
        assertions.append(name)
        lines.extend([f' if = {{ limit = {{ {condition} }} log = "NBV_GENERIC_ASSERT {name} PASS" }}',
                      f' else = {{ log = "NBV_GENERIC_ASSERT {name} FAIL" }}'])

    def phase(case, row, name, expected, native=False, frozen=False):
        slot = row["snapshot_variable"]
        ident = row["metric_id"]
        assertion(f"{case}_{name}_source", f"check_variable = {{ {slot} = {expected} }}")
        if native:
            assertion(f"{case}_{name}_total", f"check_variable = {{ nbv_snapshot_total_{ident} = ROOT.modifier@{row['key']} }}")
        if frozen:
            assertion(f"{case}_{name}_frozen_total", f"check_variable = {{ nbv_snapshot_total_{ident} = nbv_kx_saved_total }}")
        lines.extend([f' log = "NBV_KX_SOURCE case={case} phase={name} value=[?{slot}|5] text=[{row["snapshot_function"]}] END_NBV_KX_SOURCE"',
                      f" set_temp_variable = {{ nbv_entry_id = {ident} }}",
                      f' log = "NBV_KX_TOOLTIP case={case} phase={name} text=[NBVRowTooltip] END_NBV_KX_TOOLTIP"'])

    def save(row):
        lines.extend([f' set_variable = {{ nbv_kx_saved_total = nbv_snapshot_total_{row["metric_id"]} }}',
                      " set_variable = { nbv_kx_saved_revision = nbv_view_revision }"])

    def navigation():
        for page in range(1, 7):
            lines.extend([f" nbv_select_page_{page} = yes", " nbv_toggle_zero_filter = yes", " nbv_toggle_zero_filter = yes"])

    for case, row in static_probes:
        ident, value = row["source_id"], row["value_literal"]
        other = opposite_rows.get((ident, row["key"])) if case == "overridden_idea" else None
        metadata = dict(case=case, type=row["source_type"], row=row,
                           expectations={"clean": 0, "added_before_refresh": 0, "added": float(value), "removed_stale": float(value),
                                         "navigation_stale": float(value), "removed": 0, "reopened": float(value)})
        if other:
            metadata["opposite_row"] = other
        if case.startswith("legacy_"):
            same_slot = sorted({r["source_id"] for r in eligible if r["source_type"] == "legacy_advisor_idea" and r["source_category"] == row["source_category"]})
            metadata["cleared_advisor_slot"] = row["source_category"]
            metadata["cleared_advisor_ids"] = same_slot
            lines.extend(f" remove_ideas = {other_id}" for other_id in same_slot)
            if case == "legacy_merged":
                metadata["independently_audited_components"] = [-.04, .10]
                metadata["fixture_scope"] = "GER: real constant legacy traits transplanted only in this disposable test"
        probes.append(metadata)
        lines.extend([f" remove_ideas = {ident}", " force_update_dynamic_modifier = yes", " nbv_refresh = yes"])
        phase(case, row, "clean", "0", native=True)
        lines.append(f" set_variable = {{ nbv_kx_native_base = ROOT.modifier@{row['key']} }}")
        save(row)
        lines.extend([f" add_ideas = {ident}", " force_update_dynamic_modifier = yes"])
        lines.extend([f" set_variable = {{ nbv_kx_native_delta = ROOT.modifier@{row['key']} }}",
                      " subtract_from_variable = { nbv_kx_native_delta = nbv_kx_native_base }"])
        assertion(f"{case}_native_delta", f"check_variable = {{ nbv_kx_native_delta = {value} }}")
        lines.append(f' log = "NBV_KX_DELTA case={case} value=[?nbv_kx_native_delta|5] expected={value}"')
        phase(case, row, "added_before_refresh", "0", frozen=True)
        assertion(f"{case}_addition_does_not_dirty", "check_variable = { nbv_view_revision = nbv_kx_saved_revision }")
        lines.append(" nbv_refresh = yes")
        phase(case, row, "added", value, native=True)
        if other:
            assertion("overridden_idea_opposite_snapshot_empty", f'check_variable = {{ {other["snapshot_variable"]} = 0 }}')
            lines.append(f' log = "NBV_KX_OVERRIDE_FOREIGN kind=live text=[NBVSource{other["index"]}] END_NBV_KX_OVERRIDE_FOREIGN"')
            lines.append(f' log = "NBV_KX_OVERRIDE_FOREIGN kind=snapshot text=[{other["snapshot_function"]}] END_NBV_KX_OVERRIDE_FOREIGN"')
        save(row)
        lines.extend([f" remove_ideas = {ident}", " force_update_dynamic_modifier = yes"])
        phase(case, row, "removed_stale", value, frozen=True)
        assertion(f"{case}_removal_does_not_dirty", "check_variable = { nbv_view_revision = nbv_kx_saved_revision }")
        navigation()
        phase(case, row, "navigation_stale", value, frozen=True)
        lines.append(" nbv_refresh = yes")
        phase(case, row, "removed", "0", native=True)
        lines.extend([" nbv_close = yes", f" add_ideas = {ident}", " force_update_dynamic_modifier = yes", " nbv_open = yes"])
        phase(case, row, "reopened", value, native=True)
        lines.extend([f" remove_ideas = {ident}", " force_update_dynamic_modifier = yes", " nbv_refresh = yes"])
    row, case, ident = dynamic, "dynamic", dynamic["source_id"]
    probes.append(dict(case=case, type=row["source_type"], row=row, input_variable=variable,
                       expectations={"added": .07, "changed_stale": .07, "navigation_stale": .07, "changed": .19,
                                     "zero_stale": .19, "zero": 0, "removed": 0, "reopened": .07}))
    lines.extend([f" if = {{ limit = {{ has_dynamic_modifier = {ident} }} remove_dynamic_modifier = {{ modifier = {ident} }} }}",
                  f" set_variable = {{ {variable} = 0.07 }}", f" add_dynamic_modifier = {{ modifier = {ident} }}",
                  " force_update_dynamic_modifier = yes", " nbv_open = yes"])
    phase(case, row, "added", ".07", native=True)
    save(row)
    lines.extend([f" set_variable = {{ {variable} = 0.19 }}", " force_update_dynamic_modifier = yes"])
    assertion("dynamic_live_changed", f"NOT = {{ check_variable = {{ ROOT.modifier@{row['key']} = nbv_kx_saved_total }} }}")
    phase(case, row, "changed_stale", ".07", frozen=True)
    assertion("dynamic_change_does_not_dirty", "check_variable = { nbv_view_revision = nbv_kx_saved_revision }")
    navigation()
    phase(case, row, "navigation_stale", ".07", frozen=True)
    lines.append(" nbv_refresh = yes")
    phase(case, row, "changed", ".19", native=True)
    save(row)
    lines.extend([f" set_variable = {{ {variable} = 0 }}", " force_update_dynamic_modifier = yes"])
    phase(case, row, "zero_stale", ".19", frozen=True)
    lines.append(" nbv_refresh = yes")
    phase(case, row, "zero", "0", native=True)
    lines.extend([f" remove_dynamic_modifier = {{ modifier = {ident} }}", " force_update_dynamic_modifier = yes", " nbv_refresh = yes"])
    phase(case, row, "removed", "0", native=True)
    lines.extend([" nbv_close = yes", f" set_variable = {{ {variable} = 0.07 }}", f" add_dynamic_modifier = {{ modifier = {ident} }}",
                  " force_update_dynamic_modifier = yes", " nbv_open = yes"])
    phase(case, row, "reopened", ".07", native=True)
    lines.extend([f" remove_dynamic_modifier = {{ modifier = {ident} }}", " force_update_dynamic_modifier = yes", " nbv_refresh = yes"])
    return lines, probes
