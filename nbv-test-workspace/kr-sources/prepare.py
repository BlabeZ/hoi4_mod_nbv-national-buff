"""Isolated source regression using real KR and LKMT definitions."""
import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import sys

BASE = Path(__file__).resolve().parent
WORKSPACE = BASE.parents[1]
MOD = WORKSPACE / 'nbv-national-buff'
sys.path.insert(0, str(MOD / 'tools'))
from major_mod_profiles import PROFILES, WORKSHOP
from build_mod import SOURCE_GATES, VERSION


def prepare(dataset):
    spec = importlib.util.spec_from_file_location('legacy_probe', BASE.parent / 'kr-compat/prepare.py')
    legacy = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(legacy)
    legacy.BASE = BASE / dataset
    manifest = legacy.prepare(MOD, WORKSHOP / '1521695605', 'tooltips')
    addon, profile = Path(manifest['addon']), Path(manifest['profile'])
    enabled = []
    if dataset != 'vanilla':
        for index, ident in enumerate(PROFILES[dataset]['ids']):
            name = 'mod/kr.mod' if index == 0 else f'mod/layer_{index}.mod'
            legacy.write(profile / name, legacy.descriptor(WORKSHOP / ident))
            enabled.append(name)
    # The engine de-duplicates descriptors by the referenced mod directory.
    # The inherited preparer already creates kr.mod; never register KR twice.
    duplicate = profile / 'mod/layer_0.mod'
    if duplicate.exists():
        duplicate.unlink()
    enabled += ['mod/nbv.mod', 'mod/kr_nbv_test.mod']
    legacy.write(profile / 'dlc_load.json', json.dumps(dict(disabled_dlcs=[], enabled_mods=enabled)))
    source_manifest = json.loads((MOD / 'tools/data/source-display-manifest.json').read_text(encoding='utf-8'))
    rows = source_manifest['records']
    active = {'vanilla'} if dataset == 'vanilla' else {dataset, 'kr_shared'}
    def source(source_id, key, profiles=active):
        found = [r for r in rows if r['source_id'] == source_id and r['key'] == key and r['profile'] in profiles]
        assert len(found) == 1, (source_id, key, len(found))
        return found[0]
    lines, probes = [], []
    def log_phase(label, phase, row, expected):
        ident, metric, key = row['index'], row['metric_id'], row['key']
        lines.extend([
            f' set_variable = {{ nbv_probe_delta = modifier@{key} }}',
            ' subtract_from_variable = { nbv_probe_delta = nbv_probe_base }',
            f' log = "NBV_PROBE case={label} phase={phase} delta=[?nbv_probe_delta|3] expected={expected}"',
            f' log = "NBV_SOURCE case={label} phase={phase} text=[NBVSource{ident}] END_NBV_SOURCE"',
            f' set_temp_variable = {{ nbv_entry_id = {metric} }}',
            f' log = "NBV_FULL case={label} phase={phase} text=[NBVRowTooltip] END_NBV_FULL"',
        ])
    def idea_probe(source_id, key, label):
        row = source(source_id, key)
        probes.append(dict(case=label, row=row, expected=row['value_literal'], type='idea'))
        lines.extend([f' remove_ideas = {source_id}', ' force_update_dynamic_modifier = yes',
                      f' set_variable = {{ nbv_probe_base = modifier@{key} }}', f' add_ideas = {source_id}',
                      ' force_update_dynamic_modifier = yes'])
        log_phase(label, 'added', row, row['value_literal'])
        lines.extend([f' remove_ideas = {source_id}', ' force_update_dynamic_modifier = yes'])
        log_phase(label, 'removed', row, '0')
        lines.extend([f' add_ideas = {source_id}', ' force_update_dynamic_modifier = yes'])
        log_phase(label, 'restored', row, row['value_literal'])
        lines.append(f' remove_ideas = {source_id}')
    if dataset != 'vanilla':
        idea_probe('CHI_army_discipline_idea', 'army_org_factor', 'shared_idea')
        idea_probe('CHI_chairmans_will_popular_support_idea', 'stability_factor', 'overridden_idea')
        if dataset == 'kr_lkmt':
            idea_probe('CHI_BRGXT_idea', 'army_org_factor', 'extension_idea')
        row = source('GER_The_Shogunate', 'army_org_factor')
        probes.append(dict(case='dynamic', row=row, type='dynamic'))
        lines.extend([' if = { limit = { has_dynamic_modifier = GER_The_Shogunate } remove_dynamic_modifier = { modifier = GER_The_Shogunate } }',
                      ' force_update_dynamic_modifier = yes',
                      ' set_variable = { nbv_probe_base = modifier@army_org_factor }',
                      ' set_variable = { GER_shogunate_army_org_factor = 0.07 }',
                      ' add_dynamic_modifier = { modifier = GER_The_Shogunate }',
                      ' force_update_dynamic_modifier = yes'])
        log_phase('dynamic', 'added', row, '0.07')
        lines.extend([' set_variable = { GER_shogunate_army_org_factor = 0.19 }'])
        log_phase('dynamic', 'before_native_refresh', row, '0.07')
        lines.append(' force_update_dynamic_modifier = yes')
        log_phase('dynamic', 'changed', row, '0.19')
        lines.extend([' set_variable = { GER_shogunate_army_org_factor = 0 }', ' force_update_dynamic_modifier = yes'])
        log_phase('dynamic', 'zero', row, '0')
        lines.extend([' remove_dynamic_modifier = { modifier = GER_The_Shogunate }', ' force_update_dynamic_modifier = yes'])
        log_phase('dynamic', 'removed', row, '0')
    effects_path = addon / 'common/scripted_effects/kr_nbv_effects.txt'
    scanner = effects_path.read_text(encoding='utf-8').replace('kr_nbv_run = {', 'kr_nbv_scan = {', 1).replace('KR_NBV_END run=', 'NBV_SCAN_END run=')
    checks = []
    for name, gate in SOURCE_GATES.items():
        expected = 'yes' if name in active else 'no'
        checks += [f' if = {{ limit = {{ {gate} = {expected} }} log = "KR_NBV_ASSERT gate_{name} PASS" }}',
                   f' else = {{ log = "KR_NBV_ASSERT gate_{name} FAIL" }}']
    foreign = [next(r for r in rows if r['profile'] == p) for p in SOURCE_GATES if p not in active]
    for row in foreign:
        checks.append(f' log = "NBV_FOREIGN profile={row["profile"]} text=[NBVSource{row["index"]}] END_NBV_FOREIGN"')
    outer = ['kr_nbv_run = {'] + checks + lines + [' kr_nbv_scan = yes']
    if dataset != 'vanilla':
        # KR's opening script annexes underground CHI. Restore one verified KR
        # state in this disposable profile to run a separate real country ROOT.
        # on_startup precedes player assignment; it cannot certify a UI tag switch.
        outer += [' CHI = { transfer_state = 595 }',
                  ' CHI = { country_event = { id = kr_nbv.2 } }']
        events = addon / 'events/kr_nbv_events.txt'
        legacy.write(events, events.read_text(encoding='utf-8') + '''
country_event = { id = kr_nbv.2 hidden = yes is_triggered_only = yes immediate = {
 if = { limit = { tag = CHI } log = "KR_NBV_ASSERT context_CHI PASS" }
 else = { log = "KR_NBV_ASSERT context_CHI FAIL" }
 kr_nbv_scan = yes
} }
''')
    outer += [' GER = { nbv_select_page_3 = yes }', f' log = "KR_NBV_END run={manifest["run_id"]} dataset={dataset}"', '}']
    legacy.write(effects_path, scanner + '\n' + '\n'.join(outer) + '\n')
    manifest.update(dataset=dataset, mod_version=VERSION, probes=probes, foreign=foreign,
                    expected_tooltips=528 * (1 if dataset == 'vanilla' else 2),
                    production_hashes={path.relative_to(MOD).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
                                       for part in ('common', 'interface', 'localisation') for path in (MOD / part).rglob('*') if path.is_file()})
    legacy.write(BASE / 'prepared.json', json.dumps(manifest, ensure_ascii=False, indent=2))
    return manifest


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dataset', choices=('vanilla', 'kr', 'kr_lkmt'), required=True)
    args = parser.parse_args()
    result = prepare(args.dataset)
    print(json.dumps({k: v for k, v in result.items() if k not in ('probes', 'foreign', 'production_hashes')}, ensure_ascii=False))
