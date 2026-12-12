"""Audit active legacy minister ideas and their direct national trait values.

An idea being available is not employment: only has_idea activates a row. Slot
declarations must belong to the installed minister/military_staff categories.
Character advisors, designers, equipment and conditional traits stay outside
this adapter. Multiple verified values for one idea/metric are summed once.
"""
from collections import Counter, defaultdict
from decimal import Decimal
import json
from pathlib import Path
import re

from build_source_bindings import ROOT, TOKEN_ID, IDEA_FIELDS, CONDITIONAL_FIELDS, digest, localizations, number
from build_dynamic_source_bindings import source_display_names
from validate_mod import ParseError, TOKEN, parse_script


AUDITED_SLOTS = {
    'minister': {'head_of_government', 'person_of_influence'},
    'military_staff': {'chief_of_staff', 'chief_of_army', 'chief_of_navy', 'chief_of_air_force'},
}
TRAIT_METADATA = {'random', 'sprite', 'name', 'ai_will_do', 'custom_modifier_tooltip',
                  'command_cap_increase', 'command_power'}


def numeric(value, constants):
    if isinstance(value, str) and value.startswith('@'):
        value = constants.get(value)
    return number(value)


def file_constants(tree):
    values = defaultdict(list)
    for node in tree:
        if node.key and node.key.startswith('@'):
            values[node.key].append(node.value)
    return {key: items[0] for key, items in values.items() if len(items) == 1 and number(items[0]) is not None}


def direct_components(nodes, constants, modifier_keys, selected, file, kind, trait_id=None):
    """No conditional/nested/unresolved contributions may enter a merged row."""
    counts = Counter((node.key or '').lower() for node in nodes)
    if any(count > 1 for count in counts.values()):
        raise ValueError('duplicate_modifier_or_trait_field')
    components = []
    for node in nodes:
        key = (node.key or '').lower()
        if kind == 'trait' and key in TRAIT_METADATA:
            if isinstance(node.value, list) and key != 'ai_will_do':
                raise ValueError('conditional_nested_or_unknown_trait')
            continue
        if key == 'custom_modifier_tooltip' and isinstance(node.value, str):
            continue
        if key not in modifier_keys or isinstance(node.value, list):
            raise ValueError('conditional_nested_or_unknown_trait' if kind == 'trait' else 'unsupported_direct_modifier')
        value = numeric(node.value, constants)
        if value is None:
            raise ValueError('nonliteral_or_unresolved_modifier')
        if key in selected and value:
            components.append(dict(key=selected[key], value_literal=format(value, 'f'),
                                   kind=kind, trait_id=trait_id, file=file, line=node.line))
    return components


def build(game, index_path):
    selected = {row['key'].lower(): row['key'] for row in json.loads(index_path.read_text(encoding='utf-8'))['records']}
    registry = ROOT.parent / 'hoi4-modding-guide/vanilla-modifier-catalog/data/catalog.json'
    modifier_keys = {row['key'].lower() for row in json.loads(registry.read_text(encoding='utf-8'))['records']}
    files, failures, excluded = {}, [], []
    uncertain = defaultdict(set)

    def read(path, kind):
        relative = path.relative_to(game).as_posix()
        text = path.read_text(encoding='utf-8-sig')
        files[relative] = dict(sha256=digest(path))
        try:
            return relative, parse_script(text, relative)
        except ParseError as error:
            failures.append(dict(file=relative, reason=str(error)))
            # A damaged file can define multiple blocks on the same line.
            # Tokenize conservatively without guessing its broken nesting;
            # comments and quoted strings cannot invent conflicting IDs.
            tokens = [(match.lastgroup, match.group()) for match in TOKEN.finditer(text)
                      if match.lastgroup not in {'space', 'comment'}]
            uncertain[kind].update(tokens[i][1].casefold() for i in range(len(tokens) - 2)
                                   if tokens[i][0] == 'atom' and TOKEN_ID.fullmatch(tokens[i][1])
                                   and tokens[i + 1] == ('op', '=') and tokens[i + 2] == ('brace', '{'))
            return relative, []

    categories = defaultdict(list)
    for path in sorted((game / 'common/idea_tags').glob('*.txt')):
        relative, tree = read(path, 'slot')
        for outer in tree:
            if outer.key == 'idea_categories' and isinstance(outer.value, list):
                for category in outer.value:
                    if category.key in AUDITED_SLOTS and isinstance(category.value, list):
                        categories[category.key].append((category, relative))
    slots = {}
    for category, definitions in categories.items():
        if len(definitions) != 1 or category.casefold() in uncertain['slot']:
            continue
        node, relative = definitions[0]
        for field in node.value:
            if field.key == 'slot' and field.value in AUDITED_SLOTS[category]:
                slots[field.value] = dict(category=category, file=relative, line=field.line,
                                         sha256=files[relative]['sha256'])

    ideas = []
    for path in sorted((game / 'common/ideas').glob('*.txt')):
        relative, tree = read(path, 'idea')
        constants = file_constants(tree)
        for outer in tree:
            if outer.key == 'ideas' and isinstance(outer.value, list):
                for category in outer.value:
                    if isinstance(category.value, list):
                        ideas.extend((category.key, node, relative, constants) for node in category.value
                                     if node.key and isinstance(node.value, list))
    idea_counts = Counter(node.key.casefold() for _, node, _, _ in ideas)
    traits = defaultdict(list)
    for path in sorted((game / 'common/country_leader').glob('*.txt')):
        relative, tree = read(path, 'trait')
        constants = file_constants(tree)
        for outer in tree:
            if outer.key == 'leader_traits' and isinstance(outer.value, list):
                for node in outer.value:
                    if node.key and isinstance(node.value, list):
                        traits[node.key.casefold()].append((node, relative, constants))
    names = localizations(game)
    by_modifier = {key: [] for key in sorted(selected.values())}
    accepted, category_count, components_count = set(), Counter(), 0
    for category, idea, relative, constants in ideas:
        if category not in slots:
            continue
        category_count[category] += 1
        try:
            if not TOKEN_ID.fullmatch(idea.key):
                raise ValueError('unsupported_idea_identifier')
            if idea_counts[idea.key.casefold()] != 1 or idea.key.casefold() in uncertain['idea']:
                raise ValueError('duplicate_or_unverifiable_idea')
            fields = defaultdict(list)
            for field in idea.value:
                fields[field.key].append(field)
            if (set(fields) & CONDITIONAL_FIELDS) or (set(fields) - IDEA_FIELDS):
                raise ValueError('conditional_or_unknown_idea_fields')
            if any(len(fields[key]) > 1 for key in ('modifier', 'traits', 'name')):
                raise ValueError('duplicate_idea_field')
            name = fields['name'][0].value if fields['name'] else idea.key
            if not isinstance(name, str) or not TOKEN_ID.fullmatch(name):
                raise ValueError('unsupported_name')
            display = source_display_names(names, name)
            components = []
            if fields['modifier']:
                block = fields['modifier'][0].value
                if not isinstance(block, list):
                    raise ValueError('unsupported_direct_modifier')
                components.extend(direct_components(block, constants, modifier_keys, selected, relative, 'idea_modifier'))
            if fields['traits']:
                block = fields['traits'][0].value
                if not isinstance(block, list) or any(node.key is not None or not isinstance(node.value, str)
                                                     or not TOKEN_ID.fullmatch(node.value) for node in block):
                    raise ValueError('unsupported_trait_list')
                trait_ids = [node.value for node in block]
                if len({name.casefold() for name in trait_ids}) != len(trait_ids):
                    raise ValueError('duplicate_trait_reference')
                for trait_id in trait_ids:
                    definitions = traits[trait_id.casefold()]
                    if len(definitions) != 1 or trait_id.casefold() in uncertain['trait']:
                        raise ValueError('missing_duplicate_or_unverifiable_trait')
                    trait, trait_file, trait_constants = definitions[0]
                    components.extend(direct_components(trait.value, trait_constants, modifier_keys,
                                                        selected, trait_file, 'trait', trait_id))
            grouped = defaultdict(list)
            for component in components:
                component['sha256'] = files[component['file']]['sha256']
                grouped[component['key']].append(component)
            added = False
            for key, evidence in sorted(grouped.items()):
                total = sum((Decimal(item['value_literal']) for item in evidence), Decimal(0))
                if not total:
                    continue
                by_modifier[key].append(dict(
                    id=f'legacy_advisor_idea:{idea.key}:{key}', source_id=idea.key,
                    source_type='legacy_advisor_idea', source_category=category, name_loc_key=name,
                    name_zh=display['display_name_zh'], **display,
                    value=float(total), value_literal=format(total, 'f'),
                    activation_script=f'has_idea = {idea.key}',
                    source=dict(file=relative, line=idea.line, idea_line=idea.line,
                                sha256=files[relative]['sha256']),
                    contribution_evidence=evidence, slot_evidence=slots[category],
                    merged_component_count=len(evidence), runtime_validated=False))
                components_count += len(evidence)
                added = True
            if added:
                accepted.add(idea.key)
            else:
                raise ValueError('no_selected_nonzero_modifier')
        except ValueError as error:
            excluded.append(dict(source_id=idea.key, source_file=relative, source_line=idea.line,
                                 category=category, reason=str(error)))
    for rows in by_modifier.values():
        rows.sort(key=lambda row: (row['source_id'].casefold(), row['source']['file']))
    return dict(schema_version=1, game_root=str(game), scope='active_legacy_minister_ideas_national_constant_values',
                source_files=files, by_modifier=by_modifier, parse_failures=failures, excluded=excluded,
                statistics=dict(binding_count=sum(map(len, by_modifier.values())),
                                covered_modifier_count=sum(bool(rows) for rows in by_modifier.values()),
                                source_idea_count=len(accepted), verified_slots=sorted(slots),
                                candidate_count_by_slot=dict(category_count), component_count=components_count,
                                parse_failure_count=len(failures),
                                excluded_by_reason=dict(Counter(item['reason'] for item in excluded))),
                assumptions=['Only installed minister/military_staff legacy slot declarations are accepted.',
                             'has_idea proves employment; availability and recruitment are not employment.',
                             'Direct idea and verified trait values are merged once per idea and modifier.',
                             'Any ambiguous/conditional/unresolved trait excludes the complete idea.',
                             'Designers, character roles, equipment, units and historical grants are omitted.'])
