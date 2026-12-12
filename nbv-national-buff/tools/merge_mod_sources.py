"""Share identical base/extension rows within each audited mod family."""
from collections import Counter
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import re
from major_mod_profiles import SOURCE_FAMILIES, SOURCE_PROFILES

DATA = Path(__file__).resolve().parent / 'data'
PROFILES = SOURCE_PROFILES
SEMANTICS = ('source_id', 'source_type', 'source_category', 'name_loc_key',
             'display_name_zh', 'display_name_en', 'native_dynamic_name',
             'requires_single_line_alias', 'name_single_line_zh', 'name_single_line_en',
             'value_literal', 'value_kind', 'value_expression', 'activation_script')


def normalize_name(text):
    """Decode native quoted-string escapes once; preserve Unicode and line tokens."""
    return re.sub(r'\\([\\"])', lambda match: match.group(1), text)


def merge_family(tables, family, family_profiles):
    result = {}
    for key in sorted(set().union(*(table['by_modifier'] for table in tables.values()))):
        groups = {}
        for profile, table in tables.items():
            for row in table['by_modifier'].get(key, []):
                row = deepcopy(row)
                for field in ('display_name_zh', 'display_name_en', 'name_single_line_zh', 'name_single_line_en'):
                    if row.get(field):
                        row[field] = normalize_name(row[field])
                signature = json.dumps({field: row.get(field) for field in SEMANTICS}, sort_keys=True, ensure_ascii=False)
                if signature not in groups:
                    groups[signature] = (deepcopy(row), {})
                groups[signature][1][profile] = row['source']
        result[key] = []
        for row, provenance in groups.values():
            profiles = sorted(provenance)
            row['profile'] = family + '_shared' if profiles == sorted(family_profiles) else profiles[0]
            row['available_in'] = profiles
            row['source_by_profile'] = provenance
            result[key].append(row)
    return result


def merge(tables):
    # Even identical definitions in unrelated conversions keep separate gates.
    # A row must never inherit only the first profile of a cross-family group.
    unknown = set(tables) - set(PROFILES)
    if unknown:
        raise ValueError(f'Unaudited source profiles: {sorted(unknown)}')
    result = {}
    for family, profiles in SOURCE_FAMILIES.items():
        selected = {profile: tables[profile] for profile in profiles if profile in tables}
        if not selected:
            continue
        for key, rows in merge_family(selected, family, profiles).items():
            result.setdefault(key, []).extend(rows)
    return result


def main():
    paths = {profile: DATA / 'major-mods' / (profile + '.json') for profile in PROFILES}
    tables = {profile: json.loads(path.read_text(encoding='utf-8')) for profile, path in paths.items()}
    merged = merge(tables)
    rows = [row for entries in merged.values() for row in entries]
    output = dict(schema_version=1, profiles=list(PROFILES), by_modifier=merged,
                  statistics=dict(binding_count=len(rows), by_gate=dict(Counter(row['profile'] for row in rows))),
                  input_hashes={profile: hashlib.sha256(path.read_bytes()).hexdigest() for profile, path in paths.items()})
    (DATA / 'mod-source-bindings.json').write_text(json.dumps(output, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(output['statistics']))


if __name__ == '__main__':
    main()
