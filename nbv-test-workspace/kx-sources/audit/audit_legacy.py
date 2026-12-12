"""Read installed stacks and retain source evidence outside production output."""
from pathlib import Path
import json
import sys

BASE = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(BASE / 'nbv-national-buff/tools'))
from build_legacy_idea_source_bindings import build
from build_source_bindings import DEFAULT_GAME, ROOT
from major_mod_profiles import WORKSHOP, PROFILES
from mod_source_overlay import OverlayRoot

report = {}
for profile in ('kx', 'kx_kxx'):
    overlay = OverlayRoot(profile, [DEFAULT_GAME] + [WORKSHOP / i for i in PROFILES[profile]['ids']])
    data = build(overlay, ROOT / 'tools/data/metric-index.json')
    rows = [dict(row, key=key) for key, values in data['by_modifier'].items() for row in values]
    german = [row for row in rows if row['source_id'].startswith('GER_')]
    multi = [row for row in rows if row['merged_component_count'] > 1]
    summary = dict(statistics=data['statistics'], parse_failures=data['parse_failures'],
                   german_samples=german[:25], multiple_component_samples=multi[:25],
                   excluded_samples=data['excluded'][:25])
    (Path(__file__).parent / (profile + '-legacy.json')).write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf8')
    report[profile] = summary
    print(json.dumps(dict(profile=profile, statistics=data['statistics']), ensure_ascii=True), flush=True)
(Path(__file__).parent / 'legacy-summary.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf8')
