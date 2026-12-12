"""Check real KR/LKMT source values, lifecycle, complete tooltips and profile isolation."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import sys

BASE = Path(__file__).resolve().parent
MOD = BASE.parents[1] / 'nbv-national-buff'
sys.path.insert(0, str(MOD / 'tools'))
from build_mod import VERSION
from analyze_smoke_test import is_expanded, plain


def analyze(run):
    prepared = json.loads((run / 'prepared.json').read_text(encoding='utf-8-sig'))
    result = json.loads((run / 'result.json').read_text(encoding='utf-8-sig'))
    content = (run / 'logs/game.log').read_text(encoding='utf-8-sig', errors='replace')
    system = (run / 'logs/system.log').read_text(encoding='utf-8-sig', errors='replace')
    error = (run / 'logs/error.log').read_text(encoding='utf-8-sig', errors='replace')
    dataset = prepared['dataset']
    checks = []
    def check(name, passed, **details):
        checks.append(dict(check=name, passed=bool(passed), **details))
    check('Completed current-version run and restored user configuration',
          result['completed'] and result['launcher_restored'] and result['user_playset_unchanged']
          and prepared['mod_version'] == VERSION and result['run_id'] == prepared['run_id'])
    fingerprints = prepared.get('production_hashes', {})
    check('Tested production files match current build', len(fingerprints) == 12 and all(
        (MOD / name).is_file() and hashlib.sha256((MOD / name).read_bytes()).hexdigest() == digest
        for name, digest in fingerprints.items()))
    mods = re.findall(r'Active Mod: ([^\r\n]+)', system)
    expected_mods = ['Kaiserreich', 'Kaiserreich(CN.Ver)', '国家BUFF统计 UI', 'KR NBV isolated regression']
    if dataset == 'kr_lkmt':
        expected_mods.append('Kaiserreich：LKMT 内容拓展')
    check('Actual active mod list matches tested stack', Counter(mods) == Counter(expected_mods), actual=mods)
    countries = re.findall(r'KR_NBV_BEGIN [^\r\n]*country=([A-Z]{3})', content)
    check('Separate real country event ROOTs exercised', countries == ['GER', 'CHI'], actual=countries)
    assertions = re.findall(r'KR_NBV_ASSERT ([\w_]+) (PASS|FAIL)', content)
    check('All engine assertions pass', len(assertions) == 1079 and all(v == 'PASS' for _, v in assertions),
          count=len(assertions), failures=[n for n, v in assertions if v != 'PASS'])
    cells = re.findall(r'KR_NBV_CELL page=(\d+) expected=(\d+) resolved=(\d+) name=(.*?) value=(.*?) END_KR_NBV_CELL', content)
    tips = re.findall(r'KR_NBV_TOOLTIP page=(\d+) metric=(\d+) text=(.*?) END_KR_NBV_TOOLTIP', content, re.S)
    expected_ids = [r['id'] for r in json.loads((MOD / 'tools/data/display-layout.json').read_text(encoding='utf-8'))['records']]
    check('528 cells per country: IDs, names and values resolved', len(cells) == 1056
          and Counter(int(c[1]) for c in cells) == Counter(expected_ids * 2)
          and all(c[1] == c[2] and is_expanded(c[3]) and is_expanded(c[4]) for c in cells), count=len(cells))
    check('528 complete tooltips per country resolve', len(tips) == 1056
          and Counter(int(t[1]) for t in tips) == Counter(expected_ids * 2)
          and all(is_expanded(t[2]) for t in tips), count=len(tips))
    foreign = re.findall(r'NBV_FOREIGN profile=(\w+) text=(.*?) END_NBV_FOREIGN', content, re.S)
    check('Other profile leaves stay empty', len(foreign) == len(prepared['foreign'])
          and all(not text.strip() for _, text in foreign), profiles=[p for p, _ in foreign])
    sources = {(case, phase): text for case, phase, text in re.findall(r'NBV_SOURCE case=(\w+) phase=(\w+) text=(.*?) END_NBV_SOURCE', content, re.S)}
    full = {(case, phase): text for case, phase, text in re.findall(r'NBV_FULL case=(\w+) phase=(\w+) text=(.*?) END_NBV_FULL', content, re.S)}
    deltas = {(case, phase): float(value) for case, phase, value in re.findall(r'NBV_PROBE case=(\w+) phase=(\w+) delta=([\d.+-]+)', content)}
    source_table = json.loads((MOD / 'tools/data/mod-source-bindings.json').read_text(encoding='utf-8'))['by_modifier']
    snapshots = []
    for probe in prepared['probes']:
        case, row = probe['case'], probe['row']
        binding = next(r for r in source_table[row['key']] if r['source_id'] == row['source_id'] and r['profile'] == row['profile'])
        label = plain(binding['display_name_zh'])
        if case == 'dynamic':
            phases = [('added', .07, .07), ('before_native_refresh', .07, .19), ('changed', .19, .19), ('zero', 0, 0), ('removed', 0, 0)]
        else:
            value = {'shared_idea': .15, 'overridden_idea': .2 if dataset == 'kr_lkmt' else .15, 'extension_idea': .1}[case]
            phases = [('added', value, value), ('removed', 0, 0), ('restored', value, value)]
        for phase, expected_delta, expected_source in phases:
            ident = case, phase
            leaf, tooltip = plain(sources.get(ident, '')), plain(full.get(ident, ''))
            actual = deltas.get(ident)
            values = re.findall(r'([+-][\d.]+)%', leaf)
            display_ok = (len(values) == 1 and abs(float(values[0]) / 100 - expected_source) < 1e-6
                          and label in leaf and is_expanded(leaf) and tooltip.count(leaf) == 1) if expected_source else not leaf and label not in tooltip
            ok = actual is not None and abs(actual - expected_delta) < .0011 and display_ok and is_expanded(tooltip)
            detail = dict(case=case, phase=phase, expected_delta=expected_delta, expected_source=expected_source,
                          actual_delta=actual, source=leaf, tooltip=tooltip)
            snapshots.append(detail)
            check('Native lifecycle: ' + case + '/' + phase, ok, **detail)
    relevant_errors = [line for line in error.splitlines() if re.search(r'nbv_|NBV|kr_nbv', line)]
    check('No production or probe errors in engine error log', not relevant_errors, errors=relevant_errors[:30],
          other_error_lines=len(error.splitlines()) - len(relevant_errors))
    output = dict(mod_version=VERSION, dataset=dataset, run_id=prepared['run_id'], evidence=str(run),
                  all_checks_passed=all(c['passed'] for c in checks), checks=checks,
                  production_hashes=fingerprints,
                  log_sha256=hashlib.sha256((run / 'logs/game.log').read_bytes()).hexdigest(),
                  limitation='Separate GER/CHI country event ROOTs, not an interactive player-tag switch. Script and text evaluation, not mouse/scroll or pixel-level visual acceptance. Candidate mappings are not exhaustive.')
    (run / 'analysis.json').write_text(json.dumps(output, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    return output


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('runs', type=Path, nargs='+')
    args = parser.parse_args()
    results = [analyze(run) for run in args.runs]
    output = dict(mod_version=VERSION, all_checks_passed={r['dataset'] for r in results} == {'kr', 'kr_lkmt'}
                  and all(r['all_checks_passed'] for r in results), results=results)
    if len(results) == 2:
        (MOD / 'tools/data/kr-lkmt-source-validation.json').write_text(json.dumps(output, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps([dict(dataset=r['dataset'], passed=r['all_checks_passed'], checks=len(r['checks']),
                           failed=[c for c in r['checks'] if not c['passed']]) for r in results], ensure_ascii=False))
    sys.exit(0 if all(r['all_checks_passed'] for r in results) else 1)
