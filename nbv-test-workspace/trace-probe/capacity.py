"""Synthetic modifier capacity check. Never install or start the game."""
from collections import Counter
from decimal import Decimal
import json
from pathlib import Path
import re
import sys
from uuid import uuid4


ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parents[1] / 'nbv-national-buff/tools'))
from build_trace_patch import catalog, load_display_records
from trace_view import viewer_layout, render_view


def prepare(name, size):
    if not re.fullmatch(r'[a-z0-9-]+', name) or not 1 <= size <= 80000:
        raise ValueError('Use a new run name and a size between 1 and 80000')
    out = ROOT / 'runs' / name
    out.mkdir(exist_ok=False)
    probe = out / 'patch'
    def put(rel, raw):
        dest = out / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        with dest.open('xb') as f:
            f.write(raw if isinstance(raw, bytes) else raw.encode('utf-8'))

    registry = catalog({}, [])
    base = [r for r in load_display_records() if r['display_priority_band'] == 'high']
    layout = viewer_layout(base, registry, [])
    keys = [r['key'] for r in layout if r['key'] != 'stability_factor']
    keys.sort()
    slots = sorted(x for x in {1, 2, 21500, 21501, 30000, 32767, 32768, 40000, 60000,
                               65535, 65536, size//2, size-1, size} if 1 <= x <= size)
    rows = []
    for i in range(1, size+1):
        key = 'stability_factor' if i in slots else keys[i % len(keys)]
        token = f'cap_source_{i:05d}'
        rows.append(dict(key=key, source_type='idea', layer=1, mirror=f'nbv_trace_{i:020d}',
                         source_id=token, name_loc_key=token))
    counts = Counter(r['key'] for r in rows)
    metrics = [dict(registry[k], candidates=n) for k, n in counts.items()]
    files = render_view(rows, metrics, {'english': {}, 'simp_chinese': {}}, layout)
    for rel, data in files.items():
        put('patch/'+rel, data)
    marker = 'NBV_CAP_DONE '+uuid4().hex
    tip = next(r['tip'] for r in metrics if r['key']=='stability_factor')
    active = [rows[i-1] for i in slots]
    assignments = ' '.join(r['mirror']+' = 0.01' for r in active)
    put('patch/common/ideas/nbv_cap.txt', 'ideas = { country = { nbv_cap_sample = { allowed = { always = no } '
        f'modifier = {{ stability_factor = {len(active)/100:.2f} hidden_modifier = {{ {assignments} }} }} }} }} }}\n')
    lines = ['add_namespace = nbv_cap', 'country_event = { id = nbv_cap.1 hidden = yes is_triggered_only = yes immediate = {']
    for phase, action in [('base',''),('active','add_ideas = nbv_cap_sample'),('removed','remove_ideas = nbv_cap_sample')]:
        lines.extend([action, 'nbv_refresh = yes',
                      f'log = "NBV_CAP {phase} total=[?ROOT.modifier@stability_factor|5] [{tip}] CAP_END"'])
        for slot, r in zip(slots, active):
            lines.append(f'log = "NBV_SLOT {phase} {slot} [?ROOT.modifier@{r["mirror"]}|5] [{r["function"]}] SLOT_END"')
    put('patch/events/nbv_cap.txt', '\n'.join(lines+[f'log = "{marker}"','} }','']))
    put('patch/common/on_actions/zzz_nbvcap.txt',
        'on_actions = { on_startup = { effect = { GER = { country_event = { id = nbv_cap.1 } } } } }\n')
    desc = 'name="NBV isolated capacity check"\nsupported_version="1.20.*"\n'
    put('patch/descriptor.mod', desc)
    put('profile/mod/nbv_cap.mod', desc+f'path="{probe.as_posix()}"\n')
    put('profile/dlc_load.json', json.dumps(dict(enabled_mods=['mod/nbv_cap.mod'], disabled_dlcs=[])))
    put('profile/settings.txt', 'language="l_english"\ngraphics={ size={ x=1280 y=720 } fullScreen=no borderless=no '
        'shadows=no vsync=yes }\nmaster_volume=0.000000\nautosave="NEVER"\nautosave_tocloud=no\nsave_career_to_cloud=no\nhints=no\n')
    put('capacity.json', json.dumps(dict(marker=marker, slots=slots, size=size)))
    print(marker)


def check(name):
    if not re.fullmatch(r'[a-z0-9-]+', name):
        raise ValueError('Invalid name')
    out = ROOT / 'runs' / name
    meta = json.loads((out/'capacity.json').read_text('utf-8'))
    p = out/'profile'
    result = json.loads((p/'result.json').read_text('utf-8-sig'))
    log = (p/'logs/game.log').read_text('utf-8-sig', errors='replace')
    log = re.sub('[§\x11].', '', log)
    errors = (p/'logs/error.log').read_text('utf-8-sig', errors='replace')
    phases = ['base', 'active', 'removed']
    samples = re.findall(r'NBV_CAP (\w+) total=([-+.\d]+) (.*?) CAP_END', log, re.S)
    rows = re.findall(r'NBV_SLOT (\w+) (\d+) ([-+.\d]+) (.*?) SLOT_END', log, re.S)
    slots = meta['slots']
    failures = []
    if (not all(result[k] for k in ('process_stopped', 'launcher_restored', 'user_playset_unchanged', 'completed'))
            or log.count(meta['marker']) != 1):
        failures.append('runner')
    if [phase for phase, _, _ in samples] != phases or [(ph,int(i)) for ph,i,_,_ in rows] != [
            (ph,i) for ph in phases for i in slots]:
        failures.append('missing or repeated readings')
    for phase, total, tip in samples:
        delta = Decimal(len(slots))/100 if phase == 'active' else 0
        if Decimal(total) != Decimal(samples[0][1])+delta or re.findall(
                r'cap_source_(\d+) \+1.00%', tip) != ([f'{i:05d}' for i in slots] if delta else []):
            failures.append(phase+' total or tooltip')
    for phase, slot, raw, text in rows:
        active = phase=='active'
        if (Decimal(raw) != (Decimal('0.01') if active else 0)
                or text.strip() != ('cap_source_'+slot.zfill(5)+' +1.00%' if active else '')):
            failures.append(phase+' '+slot)
    issues = [l[:200] for l in errors.splitlines() if re.search('nbv|cap_source|overflow|too many modifier', l, re.I)]
    return dict(size=meta['size'], checked=len(rows), failures=failures, issues=issues[:4],
                passed=not failures and not issues)


if __name__ == '__main__':
    if sys.argv[1] == '--check':
        report = check(sys.argv[2])
        print(json.dumps(report, indent=2))
        sys.exit(0 if report['passed'] else 1)
    prepare(sys.argv[1], int(sys.argv[2]))
