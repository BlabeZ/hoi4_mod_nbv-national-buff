"""Prepare the ROM startup probe in a dedicated, empty HOI4 user directory."""
import argparse
import json
from pathlib import Path
import sys

MOD = Path(__file__).resolve().parents[2] / "nbv-national-buff"
sys.path.insert(0, str(MOD / "tools"))
from display_layout import load_display_records

ARMS = ("ROM_underdeveloped_arms_industry", "production_speed_arms_factory_factor")
RELATIONS = ("ROM_international_relations", "stability_factor")
SOV_SPEED = ("SOV_desperate_measures_ns", "mobilization_speed")
SOV_TRAINING = ("SOV_desperate_measures_ns", "minimum_training_level")
GUSTI = ("ROM_dimitrie_gusti:political_advisor:ROM_dimitrie_gusti:ROM_cultural_sociologist", "compliance_gain")
WEATHER = ("idea_SIA_weather_broadcasts", "air_accidents_factor")


def source_indices(wanted):
    # The full manifest also contains the large third-party datasets.
    path = MOD / "tools/data/source-display-manifest.json"
    found = {}
    with path.open(encoding="utf-8") as stream:
        for line in stream:
            if line != "    {\n":
                continue
            record = [line]
            for field in stream:
                record.append(field)
                if field in ("    },\n", "    }\n"):
                    break
            row = json.loads("".join(record).rstrip(",\n"))
            pair = (row["source_id"], row["key"])
            if row["profile"] == "vanilla" and pair in wanted:
                found[pair] = row["index"]
                if found.keys() == wanted:
                    return found
    raise ValueError(f"Missing sources: {wanted - found.keys()}")


def write(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def native_compliance_fixture(addon):
    # Ask the engine to render its own modifier text for the exact advisor value.
    write(addon / "common/bop/ttbe_native_format.txt", """
ttbe_native_format = {
 initial_value = 0
 left_side = ttbe_left
 right_side = ttbe_right
 range = { id = ttbe_mid min = -0.1 max = 0.1 modifier = { compliance_gain = 0.02 } }
 side = { id = ttbe_left icon = GFX_idea_generic_agrarian_society range = { id = ttbe_low min = -1 max = -0.1 } }
 side = { id = ttbe_right icon = GFX_idea_generic_agrarian_society range = { id = ttbe_high min = 0.1 max = 1 } }
}
""")
    return ['set_power_balance = { id = ttbe_native_format set_value = 0 }',
            'log = "TTBE_NATIVE_COMPLIANCE [SIA.GetActiveRangeModDesc] END_NATIVE_COMPLIANCE"']


def prepare(profile, enabled, game_version="1.20.0"):
    profile.mkdir(parents=True, exist_ok=False)
    write(profile / "settings.txt", 'language="l_simp_chinese"\nautosave="NEVER"\nautosave_tocloud=no\n')
    addon = profile / "probe"
    for filename, title, target in (("nbv.mod", "NBV", MOD), ("probe.mod", "TTBE probe", addon)):
        descriptor = f'name="{title}"\nsupported_version="{game_version}.*"\n'
        write(profile / "mod" / filename, descriptor + f'path="{target.as_posix()}"\n')
        if target == addon:
            write(addon / "descriptor.mod", descriptor)
    write(profile / "dlc_load.json", json.dumps(dict(
        enabled_mods=["mod/nbv.mod", "mod/probe.mod"],
        disabled_dlcs=[] if enabled else ["dlc/dlc054_to_the_bitter_end/dlc054.dlc"])))
    write(addon / "common/on_actions/ttbe_probe.txt",
          "on_actions = { on_startup = { effect = { ROM = { country_event = { id = nbv_ttbe.1 } } } } }")
    include_gusti = enabled and game_version == "1.20.2"
    wanted = {ARMS, RELATIONS, SOV_SPEED, SOV_TRAINING}
    if include_gusti:
        wanted.add(GUSTI)
    if game_version == "1.20.2":
        wanted.add(WEATHER)
    indices = source_indices(wanted)

    def sample(label, pair):
        i = indices[pair]
        return (f'log = "TTBE_SAMPLE {label} source=[?nbv_snapshot_source_values^{i}|4] '
                f'total=[?ROOT.modifier@{pair[1]}|4] tooltip=[NBVSnapshotSource{i}] END_TEXT"')

    rom = ['if = { limit = { has_dlc = "To The Bitter End" } log = "TTBE_DLC on" } '
           'else = { log = "TTBE_DLC off" }', 'nbv_open = yes', sample("opening", ARMS)]
    if game_version == "1.20.2":
        rom.append('log = "TTBE_LEADER [ROOT.GetLeader] END_LEADER"')
    for row in json.loads((MOD / "tools/data/metric-index.json").read_bytes())["records"]:
        rom.append(f'log = "TTBE_TOTAL {row["id"]} snapshot=[?nbv_snapshot_total_{row["id"]}|4] '
                   f'native=[?ROOT.modifier@{row["key"]}|4]"')
    layout = load_display_records()
    for page, category in enumerate(("政治", "工业", "陆军", "海军", "空军", "情报"), 1):
        rom += [f'nbv_select_page_{page} = yes', 'log = "TTBE_PAGE selected=[?nbv_page|0]"']
        for row in layout:
            if row["category"] == category:
                rom += [f'set_temp_variable = {{ nbv_entry_id = {row["id"]} }}',
                        f'log = "TTBE_TOOLTIP {row["id"]} [NBVRowTooltip] END_TOOLTIP"']
    if enabled:
        rom += ['complete_national_focus = ROM_diversify_malaxa', 'force_update_dynamic_modifier = yes',
                sample("frozen", ARMS), 'nbv_refresh = yes', sample("refreshed", ARMS),
                'remove_dynamic_modifier = { modifier = ROM_underdeveloped_arms_industry }',
                'nbv_refresh = yes', sample("removed", ARMS),
                'if = { limit = { NOT = { has_dynamic_modifier = ROM_international_relations } } '
                'add_dynamic_modifier = { modifier = ROM_international_relations } }',
                'ROM_clear_diplo_variables = yes', 'ENG = { ROM_add_country_tier_2_buff = yes }',
                'force_update_dynamic_modifier = yes', 'nbv_refresh = yes', sample("tier2", RELATIONS),
                'ROM_clear_diplo_variables = yes', 'force_update_dynamic_modifier = yes',
                'nbv_refresh = yes', sample("cleared", RELATIONS)]
    if include_gusti:
        rom += [sample("gusti_initial", GUSTI), 'activate_advisor = ROM_dimitrie_gusti',
                'force_update_dynamic_modifier = yes', sample("gusti_frozen", GUSTI),
                'nbv_refresh = yes', sample("gusti_hired", GUSTI),
                'set_temp_variable = { nbv_entry_id = 9 }',
                'log = "TTBE_GUSTI_ROW [NBVRowTooltip] END_GUSTI_ROW"',
                'deactivate_advisor = ROM_dimitrie_gusti', 'force_update_dynamic_modifier = yes',
                'nbv_refresh = yes', sample("gusti_dismissed", GUSTI)]
    rom += ['nbv_close = yes', 'SOV = { country_event = { id = nbv_ttbe.2 } }']
    sov = ['add_ideas = SOV_desperate_measures_ns', 'force_update_dynamic_modifier = yes',
           'nbv_open = yes', sample("mobilization", SOV_SPEED), sample("training", SOV_TRAINING),
           'remove_ideas = SOV_desperate_measures_ns', 'force_update_dynamic_modifier = yes',
           'nbv_refresh = yes', sample("sov_removed", SOV_SPEED), 'log = "TTBE_END"']
    stages = [rom, sov]
    if game_version == "1.20.2":
        sov[-1] = 'SIA = { country_event = { id = nbv_ttbe.3 } }'
        sia = ['nbv_open = yes']
        for phase, effect in (("initial", None), ("active", "add_ideas"), ("removed", "remove_ideas")):
            if effect:
                sia += [f'{effect} = {WEATHER[0]}', 'force_update_dynamic_modifier = yes', 'nbv_refresh = yes']
            sia += [sample("weather_" + phase, WEATHER),
                    f'log = "TTBE_OLD_WEATHER {phase} native=[?ROOT.modifier@air_accidents|4]"']
        sia.extend(native_compliance_fixture(addon))
        sia.append('log = "TTBE_END"')
        stages.append(sia)
    events = ['add_namespace = nbv_ttbe']
    for i, steps in enumerate(stages, 1):
        events.extend([f'country_event = {{ id = nbv_ttbe.{i} hidden = yes is_triggered_only = yes immediate = {{',
                       *steps, '} }'])
    write(addon / "events/ttbe_probe.txt", "\n".join(events) + "\n")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("profile", type=Path, help="New isolated profile directory")
    cli.add_argument("--dlc", required=True, choices=("on", "off"))
    cli.add_argument("--game-version", choices=("1.20.0", "1.20.2"), default="1.20.0")
    args = cli.parse_args()
    prepare(args.profile.resolve(), args.dlc == "on", args.game_version)
