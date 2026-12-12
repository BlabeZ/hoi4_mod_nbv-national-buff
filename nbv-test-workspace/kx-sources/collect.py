"""Collect verified current-build runs; never reuse another version's passes."""
from datetime import datetime
import hashlib
import json
from pathlib import Path
import re

from analyze import analyze

BASE = Path(__file__).resolve().parent
MOD = BASE.parents[1] / 'nbv-national-buff'
DATASETS = ('vanilla', 'kr', 'kr_lkmt', 'kx', 'kx_kxx')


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
    descriptor = (MOD / 'descriptor.mod').read_text(encoding='utf-8-sig')
    version = re.search(r'(?m)^version="([^"]+)"', descriptor).group(1)
    static_path = MOD / 'tools/data/static-validation.json'
    static = read(static_path)
    assert static['通过']
    changed = [name for name, expected in static['输入_SHA256'].items()
               if digest(Path(name) if Path(name).is_absolute() else MOD / name) != expected]
    assert not changed, ('Static inputs changed', changed)
    results = []
    for dataset in DATASETS:
        pointer = BASE / dataset / 'prepared.json'
        prepared = read(pointer)
        result = analyze(pointer)
        assert prepared['mod_version'] == result['mod_version'] == version
        assert result['all_checks_passed'], (dataset, result['checks'])
        cleanup = read(Path(prepared['run']) / 'result.json')
        assert cleanup['completed'] and cleanup['launcher_restored'] and cleanup['playset_unchanged'], cleanup
        hashes = prepared['frozen_runtime_sha256']
        changed = [name for name, expected in hashes.items() if digest(MOD / name) != expected]
        assert not changed, (dataset, 'Production changed after run', changed)
        result['cleanup'] = cleanup
        write(Path(prepared['run']) / 'analysis.json', result)
        results.append(result)
    game = Path(static['原版目录'])
    game_version = read(game / 'launcher-settings.json')['rawVersion']
    # Re-check actual upstream content, including every overridden profile's
    # effective definitions, so a Steam update during testing cannot go unnoticed.
    drift = []
    upstream = {}
    for dataset in DATASETS[1:]:
        path = MOD / 'tools/data/major-mods' / (dataset + '.json')
        table = read(path)
        for name, record in table['source_files'].items():
            source = Path(record['root']) / record['file']
            if digest(source) != record['sha256']:
                drift.append([dataset, name])
        for layer in table['layers']:
            if layer['descriptor_sha256'] and digest(Path(layer['path']) / 'descriptor.mod') != layer['descriptor_sha256']:
                drift.append([dataset, layer['path'], 'descriptor.mod'])
        upstream[dataset] = dict(catalog_sha256=digest(path), statistics=table['statistics'], layers=table['layers'])
    for filename in ('source-bindings.json', 'leader-source-bindings.json', 'advisor-source-bindings.json',
                     'doctrine-technology-source-bindings.json', 'dynamic-source-bindings.json',
                     'dynamic-spirit-source-bindings.json', 'ideology-source-bindings.json',
                     'faction-source-bindings.json', 'special-source-bindings.json'):
        table = read(MOD / 'tools/data' / filename)
        for name, record in table['source_files'].items():
            if digest(game / name) != record['sha256']:
                drift.append([filename, name])
    assert not drift, ('Upstream source inputs changed', drift)
    unit = read(MOD / 'tools/data/kx-unit-validation.json')
    assert unit['mod_version'] == version and unit['all_checks_passed']
    assert all(digest(MOD / 'tools' / (name + '.py')) == expected
               for name, expected in unit['test_sha256'].items())
    output = dict(mod_version=version, game_version=game_version,
                  generated_at=datetime.now().astimezone().isoformat(), all_checks_passed=True,
                  static_checks=static['检查数'], static_report_sha256=digest(static_path),
                  unit_tests=unit['test_count'],
                  results=results, upstream=upstream, upstream_hashes_current=True,
                  refresh_policy='Capture on open/manual refresh; tabs and filters only rebuild cached layout.',
                  limitations=['Candidate mappings do not guarantee exhaustive decomposition of totals.',
                               'Engine source samples do not certify every possible lifecycle or every country.',
                               'No multiplayer, full playset, or rendering-speed benchmark claim.'])
    destination = MOD / 'tools/data/major-mod-source-validation.json'
    write(destination, output)
    print(json.dumps(dict(report=str(destination), mod_version=version, game_version=game_version,
                          passed=True, datasets=list(DATASETS), static_checks=static['检查数']), ensure_ascii=False))


if __name__ == '__main__':
    main()
