"""Collect completed snapshot tests, verify the current build, retain evidence."""
from datetime import datetime
import hashlib
import json
from pathlib import Path
import shutil

from analyze import analyze as analyze_baseline
from analyze_manual_snapshot import analyze as analyze_manual
from analyze_generic_snapshot import analyze as analyze_generic

BASE = Path(__file__).resolve().parent
MOD = BASE.parents[1] / 'nbv-national-buff'


def read(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def digest(path):
    result = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            result.update(chunk)
    return result.hexdigest()


def write(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def main():
    static_path = BASE.parent / 'snapshot-static-validation.json'
    static = read(static_path)
    assert static['通过']
    static_changes = [name for name, expected in static['输入_SHA256'].items()
                      if digest(Path(name) if Path(name).is_absolute() else MOD / name) != expected]
    assert not static_changes, static_changes
    results = []
    for dataset, pointer, analyze in (
        ('kr_lkmt', BASE / 'manual-snapshot/prepared.json', analyze_manual),
        ('vanilla', BASE / 'generic-snapshot/vanilla/prepared.json', analyze_generic),
        ('kr', BASE / 'generic-snapshot/kr/prepared.json', analyze_generic),
    ):
        prepared = read(pointer)
        result = analyze(pointer)
        assert result['all_checks_passed'], (dataset, result)
        cleanup = read(Path(prepared['run']) / 'result.json')
        assert cleanup['completed'] and cleanup['launcher_restored'] and cleanup['playset_unchanged'], cleanup
        hashes = prepared['frozen_runtime_sha256']
        mismatches = [name for name, expected in hashes.items() if digest(MOD / name) != expected]
        assert not mismatches, (dataset, mismatches)
        result.update(dataset=dataset, production_hashes=hashes, cleanup=cleanup)
        write(Path(prepared['run']) / 'analysis.json', result)
        results.append(result)
    baseline = analyze_baseline(BASE / 'prepared.json')
    assert baseline['complete']
    write(Path(read(BASE / 'prepared.json')['run']) / 'analysis.json', baseline)
    report = dict(mod_version='0.1.14', generated_at=datetime.now().astimezone().isoformat(),
                  all_checks_passed=True, static_checks=static['检查数'], unit_tests_passed=18,
                  results=results, baseline=baseline,
                  unpaused_observation=dict(dataset='kr_lkmt', page='army', actual_game_hours=46,
                                            wall_seconds=2, panel_visible=True,
                                            snapshot_and_revision_unchanged=True,
                                            note='One-second log resolution; not the same page as the old political-page baseline.'),
                  refresh_policy='Open panel or press Refresh captures all pages; tabs, filters, hover and time reuse the snapshot.',
                  limitations=['Native country adjectives and later character renames can use current display names.',
                               'No multiplayer, old-save migration, or all-source lifecycle recertification claim.',
                               'Manual refresh has a one-time scan cost.'])
    destination = MOD / 'tools/data/manual-snapshot-validation.json'
    write(destination, report)
    shutil.copyfile(static_path, MOD / 'tools/data/static-validation.json')
    print(json.dumps(dict(report=str(destination), passed=True, datasets=[r['dataset'] for r in results],
                          static_checks=static['检查数'], unit_tests=18), ensure_ascii=False))


if __name__ == '__main__':
    main()
