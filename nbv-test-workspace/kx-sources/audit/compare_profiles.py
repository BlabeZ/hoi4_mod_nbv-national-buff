"""Compare already generated read-only effective-stack audit tables."""
from pathlib import Path
from collections import Counter
import json

BASE = Path(__file__).resolve().parents[3]
DATA = BASE / 'nbv-national-buff/tools/data/major-mods'
tables = {p: json.loads((DATA / (p + '.json')).read_text(encoding='utf8')) for p in ('kx', 'kx_kxx')}

def flatten(table):
    return {(r['source_type'], r['source_id'], key): dict(r, key=key) for key, rows in table['by_modifier'].items() for r in rows}

flat = {p: flatten(t) for p,t in tables.items()}
before, after = flat.values()
changed = []
for identity in before.keys() & after.keys():
    a, b = before[identity], after[identity]
    fields = ('value_literal', 'value_expression', 'activation_script', 'display_name_zh', 'display_name_en')
    differences = [key for key in fields if a.get(key) != b.get(key)]
    if differences:
        changed.append(dict(before=a, after=b, fields=differences))
new = [after[key] for key in after.keys() - before.keys()]
key_order = {'army_org_factor':0, 'stability_factor':1,'political_power_factor':2,'production_speed_buildings_factor':3}
priority = lambda r: (not r['source_id'].startswith(('GER_', 'CHI_', 'FRA_')), key_order.get(r['key'],10), r['source_type'] != 'idea', r['source_id'])
changed.sort(key=lambda r: priority(r['after']))
new.sort(key=priority)
report = dict(
    counts={p:table['statistics'] for p,table in tables.items()},
    diff_counts=dict(added=len(new), removed=len(before.keys()-after.keys()), changed=len(changed),
                     added_by_type=dict(Counter(r['source_type'] for r in new))),
    changed_samples=changed[:60], added_samples=new[:60],
    kx_runtime_samples=sorted([r for r in before.values() if r.get('value_kind')=='runtime' and r['source_type']=='dynamic_modifier_variable'],key=priority)[:40],
    kxx_runtime_samples=sorted([r for r in new if r.get('value_kind')=='runtime'],key=priority)[:40],
    audits={p:table['audits'] for p,table in tables.items()})
(Path(__file__).parent/'profile-comparison.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')
print(json.dumps(report['diff_counts'],ensure_ascii=True))
print(json.dumps([dict(id=x['after']['source_id'], key=x['after']['key'], before=x['before']['value_literal'],after=x['after']['value_literal'],fields=x['fields']) for x in changed[:12]],ensure_ascii=True))
print(json.dumps([dict(id=x['source_id'],key=x['key'],value=x['value_literal']) for x in new[:12]],ensure_ascii=True))
