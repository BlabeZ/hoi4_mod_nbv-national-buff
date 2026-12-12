"""Compare the original crash with old/new KR and full-playset engine evidence."""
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


def read_json(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def fingerprint(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def inspect_run(path, fixed):
    path = path.resolve()
    result = read_json(path / 'result.json')
    game = (path / 'logs/game.log').read_text(encoding='utf-8-sig', errors='replace')
    error = (path / 'logs/error.log').read_text(encoding='utf-8-sig', errors='replace')
    system = (path / 'logs/system.log').read_text(encoding='utf-8-sig', errors='replace')
    prepared = read_json(path / 'prepared.json')
    active_mods = re.findall(r'Active Mod: ([^\r\n]+)', system)
    expected_mod_count = prepared.get('isolated_enabled_count', 3)
    logged_mod_counts = re.findall(r'Active Mod Count: (\d+)', system)
    expected_names = prepared.get('expected_active_mod_names',
                                  ['Kaiserreich', '国家BUFF统计 UI', 'KR NBV isolated regression'])
    cells = re.findall(r'KR_NBV_CELL page=(\d+) expected=(\d+) resolved=(\d+) name=(.*?) value=(.*?) END_KR_NBV_CELL', game)
    tips = re.findall(r'KR_NBV_TOOLTIP page=(\d+) metric=(\d+) text=(.*?) END_KR_NBV_TOOLTIP', game, re.S)
    expected_ids = [str(row['id']) for row in read_json(MOD / 'tools/data/display-layout.json')['records']]
    cell_map = {ident: (name, value) for _, ident, _, name, value in cells}
    tip_map = {ident: text for _, ident, text in tips}
    exact_totals_only = (set(tip_map) == set(cell_map) and bool(tip_map)
                        and all(tip_map[ident] == '\x11Y' + name + '\x11!  ' + value
                                for ident, (name, value) in cell_map.items()))
    nbv_errors = [line for line in error.splitlines() if 'nbv_' in line]
    checks = {
        'completed_and_survived': result['completed'] and not result['process_exited_early']
                                  and result['observed_after_end_seconds'] >= 30,
        'all_528_cells_and_tooltips': len(cells) == len(tips) == len(expected_ids) == 528
                                   and set(cell_map) == set(tip_map) == set(expected_ids)
                                   and all(expected == resolved for _, expected, resolved, _, _ in cells),
        'no_assertion_failures': not result['assert_failures'],
        'source_queries_not_expanded': exact_totals_only,
        'no_nbv_error_lines': not nbv_errors,
        'kaiserreich_actually_loaded': 'Kaiserreich' in active_mods and len(active_mods) == expected_mod_count,
        'actual_mod_list_matches': Counter(active_mods) == Counter(expected_names)
                                   and logged_mod_counts == [str(expected_mod_count)],
        'launcher_restored': result['launcher_restored'],
        'user_playset_unchanged': result['user_playset_unchanged'],
    }
    if fixed:
        assert all(checks.values()), (str(path), checks)
    return dict(path=str(path.relative_to(BASE)), result=result, checks=checks,
                nbv_error_lines=len(nbv_errors), all_error_lines=len(error.splitlines()),
                last_probe=re.findall(r'KR_NBV_BEFORE_TOOLTIP page=\d+ metric=\d+', game)[-1:],
                original_enabled_count=prepared.get('original_enabled_count'),
                isolated_enabled_count=prepared.get('isolated_enabled_count', 3),
                active_mod_names=active_mods,
                hashes={name: fingerprint(path / name)
                        for name in ('result.json', 'prepared.json', 'logs/game.log', 'logs/error.log', 'logs/system.log')})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--baseline', type=Path, required=True)
    parser.add_argument('--fixed', type=Path, required=True)
    parser.add_argument('--playset', type=Path, required=True)
    args = parser.parse_args()
    original = read_json(BASE / 'original-crash-evidence.json')
    old_exception = (args.baseline / 'exception.txt').read_text(encoding='utf-8-sig')
    frame = r'\d+\s+hoi4.exe\s+PHYSFS_swapULE64 \(\+ \d+\)'
    original_frames = re.findall(frame, original['exception'])[:10]
    reproduced_frames = re.findall(frame, old_exception)[:10]
    same_crash = (len(original_frames) == 10 and original_frames == reproduced_frames
                  and 'EXCEPTION_ACCESS_VIOLATION' in old_exception)
    baseline = inspect_run(args.baseline, False)
    fixed = inspect_run(args.fixed, True)
    playset = inspect_run(args.playset, True)
    assert baseline['result']['process_exited_early'] and not baseline['result']['completed'] and same_crash
    vanilla = read_json(MOD / 'tools/data/engine-validation.json')
    assert vanilla['mod_version'] == VERSION and vanilla['all_checks_passed']
    assert playset['original_enabled_count'] == 23 and playset['isolated_enabled_count'] == 24
    report = dict(mod_version=VERSION, game_version='1.19.3.0', kaiserreich_version='1.7',
                  all_checks_passed=True, original_crash=original['crash_directory'],
                  reproduced_same_top_10_frames=same_crash, baseline=baseline, kr_fixed=fixed,
                  full_playset_fixed=playset, vanilla_regression_passed=True,
                  vanilla_report_sha256=fingerprint(MOD / 'tools/data/engine-validation.json'),
                  vanilla_verified_reads=vanilla['verified_read_count'],
                  limitations=['KR-specific source breakdown is not implemented; totals remain native engine reads.',
                               'Mods retaining vanilla ideologies but overriding source definitions require separate auditing.',
                               'Automated scripts and post-open survival are verified; mouse interaction and performance are not benchmarked.'],
                  runtime_hashes={str(p.relative_to(MOD)): fingerprint(p)
                                  for directory in ('common', 'interface', 'localisation')
                                  for p in sorted((MOD / directory).rglob('*')) if p.is_file()})
    output = MOD / 'tools/data/kr-compatibility-validation.json'
    output.write_bytes((json.dumps(report, ensure_ascii=False, indent=2) + '\n').encode('utf-8'))
    print(json.dumps({'version': VERSION, 'all_checks_passed': True, 'same_crash': same_crash,
                      'kr_tooltips': fixed['result']['tooltip_count'], 'full_playset_tooltips': playset['result']['tooltip_count'],
                      'output': str(output)}, ensure_ascii=False))


if __name__ == '__main__':
    main()
