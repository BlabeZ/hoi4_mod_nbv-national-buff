"""Generate source snapshots captured only by an explicit NBV refresh effect.

The runtime view reads private persisted values. It never asks whether an idea,
trait, technology or dynamic modifier is active, and never reads native input
variables. Live source definitions remain separately available for diagnostics.
"""
from collections import OrderedDict
from decimal import Decimal
import hashlib
from pathlib import Path
import re


ARRAY = 'nbv_snapshot_source_values'
EFFECT = 'nbv_capture_source_snapshot'


def nonzero(variable):
    return 'NOT = { check_variable = { ' + variable + ' = 0 } }'


def deferred(body):
    """Bind foreign database names only after the enclosing profile gate passed."""
    return 'meta_trigger = { text = { ' + body + ' } }'


def snapshot_value_plan(entry, variable):
    """Translate an audited affine input expression into private persistent data."""
    if entry.get('value_kind') != 'runtime':
        return ['set_variable = { ' + variable + ' = ' + entry['value_literal'] + ' }']
    expression = entry['value_expression']
    native = expression['variable']
    assert re.fullmatch(r'(?:ROOT|global|[A-Z]{3})\.[A-Za-z_][A-Za-z0-9_]*', native), native
    coefficient, offset = expression['coefficient'], expression['offset']
    assert all(re.fullmatch(r'[+-]?\d+(?:\.\d+)?', s) for s in (coefficient, offset))
    result = ['set_variable = { ' + variable + ' = ' + native + ' }']
    if Decimal(coefficient) != 1:
        result.append('multiply_variable = { ' + variable + ' = ' + coefficient + ' }')
    if Decimal(offset) != 0:
        result.append('add_to_variable = { ' + variable + ' = ' + offset + ' }')
    return result


class NativeNameSnapshots:
    """Freeze audited scripted-name branch selection, not rendered game strings.

    HOI4 exposes localisation tokens and character references, but not arbitrary
    rendered text assignment. Country adjective calls inside selected text are
    still native display-time names; this limitation is recorded explicitly.
    """
    def __init__(self, tables):
        self.tables = tables
        self.names = None
        self.functions = OrderedDict()
        self.aliases = {}
        self.tokens = {'nbv_empty_text'}
        self.file_hashes = {}
        self.dynamic_adjectives = set()
        self.source_root = None

    def source(self):
        if self.source_root is None:
            table = self.tables['dynamic-source-bindings.json']
            if table.get('scope') == 'explicit_ordered_playset_candidate':
                from mod_source_overlay import OverlayRoot
                self.source_root = OverlayRoot('current_playset', [Path(p) for p in table['source_layers']])
            else:
                self.source_root = Path(table['game_root'])
        return self.source_root

    def function(self, name):
        from build_dynamic_source_bindings import NATIVE_DYNAMIC_NAME_FUNCTIONS, render_native_trigger
        from validate_mod import parse_script
        if name not in self.functions:
            table = self.tables['dynamic-source-bindings.json']
            game = self.source()
            relative = NATIVE_DYNAMIC_NAME_FUNCTIONS[name]
            data = (game / relative).read_bytes()
            digest = hashlib.sha256(data).hexdigest()
            assert digest == table['source_files'][relative]['sha256'], (relative, 'refresh source audit first')
            self.file_hashes[relative] = digest
            blocks = [node.value for node in parse_script(data.decode('utf-8-sig'))
                      if node.key == 'defined_text' and isinstance(node.value, list)
                      and any(child.key == 'name' and child.value == name for child in node.value)]
            assert len(blocks) == 1, name
            branches = []
            for text in (node for node in blocks[0] if node.key == 'text'):
                triggers = [node for node in text.value if node.key == 'trigger']
                keys = [node.value for node in text.value if node.key == 'localization_key']
                assert len(keys) == 1 and len(triggers) <= 1, name
                assert re.fullmatch(r'[A-Za-z0-9_.-]+', keys[0]), keys
                self.tokens.add(keys[0])
                branches.append((render_native_trigger(triggers[0].value) if triggers else None, keys[0]))
            self.functions[name] = dict(variable='nbv_snapshot_name_' + name.lower(), branches=branches)
        return self.functions[name]['variable']

    def alias(self, entry, index, source_name, locales):
        if not entry.get('native_dynamic_name'):
            return source_name
        key = entry['name_loc_key']
        if key in self.aliases:
            return self.aliases[key]
        from build_dynamic_source_bindings import NATIVE_DYNAMIC_NAME_FUNCTIONS, flatten_native_name
        from build_source_bindings import localizations
        if self.names is None:
            self.names = localizations(self.source())
        alias = 'nbv_snapshot_source_name_' + str(index)
        for language, locale in zip(('simp_chinese', 'english'), locales):
            text = flatten_native_name(self.names, key, language, allow_dynamic=True)
            def replace(match):
                name = match.group(1)
                if name in NATIVE_DYNAMIC_NAME_FUNCTIONS:
                    return '[?' + self.function(name) + '.GetTokenLocalizedKey]'
                assert re.fullmatch(r'(?:ROOT|[A-Z]{3})\.GetAdjective', name), name
                self.dynamic_adjectives.add(key)
                return match.group(0)
            locale[alias] = re.sub(r'\[([^\[\]]+)\]', replace, text)
        self.aliases[key] = alias
        return alias

    def capture(self, gate):
        result = []
        for plan in self.functions.values():
            variable = plan['variable']
            result.append('    set_variable = { ' + variable + ' = token:nbv_empty_text }')
        if self.functions:
            result.append('    if = {\n        limit = { ' + gate + ' = yes }')
            for plan in self.functions.values():
                variable = plan['variable']
                for i, (trigger, key) in enumerate(plan['branches']):
                    if trigger is None:
                        result.append('        else = { set_variable = { ' + variable + ' = token:' + key + ' } }')
                    else:
                        result.append('        ' + ('if' if i == 0 else 'else_if') + ' = {\n'
                                      '            limit = { ' + deferred(trigger) + ' }\n'
                                      '            set_variable = { ' + variable + ' = token:' + key + ' }\n        }')
            result.append('    }')
        return result


class SourceSnapshotBuilder:
    def __init__(self, gates, locales, tables=None):
        self.gates = gates
        self.locales = locales
        self.script = []
        self.groups = OrderedDict()
        self.fragments = {}
        self.count = 0
        self.names = NativeNameSnapshots(tables or {})

    def add_source(self, entry, index, metric_id, source_name, display_formats):
        assert index == self.count + 1, index
        self.count = index
        profile = entry.get('profile', 'vanilla')
        variable = ARRAY + '^' + str(index)
        self.groups.setdefault((profile, entry['activation_script']), []).extend(snapshot_value_plan(entry, variable))
        source_name = self.names.alias(entry, index, source_name, self.locales)
        function = 'NBVSnapshotSource' + str(index)
        value = 'nbv_source_value_' + str(index)
        branches = []
        for ordinal, display_format in enumerate(display_formats):
            digits = int(re.search(r'\d+$', display_format).group())
            locname = 'nbv_snapshot_source_line_' + str(index) + (f'_p{digits}' if ordinal else '')
            # Variable-backed dynamic modifiers read the script input. The game
            # may apply that input only on its next dynamic modifier update.
            notes = ('（变量值，结算前可能不同）', ' (input value, may differ until applied)') if (
                entry.get('source_type') == 'dynamic_modifier_variable' and entry.get('value_kind') == 'runtime'
                and not entry.get('cached_contribution_read')) else ('', '')
            for locale, separator, note in zip(self.locales, ('：', ': '), notes):
                source_text = '$' + source_name + '$'
                if entry.get('source_type') == 'country_leader_trait':
                    source_text = '[?nbv_snapshot_leader.GetName]' + separator + source_text + separator
                else:
                    source_text += ' '
                locale[locname] = '\\n' + source_text + '[?' + value + '|' + display_format + ']' + note
            commands = [nonzero(variable), 'set_temp_variable = { ' + value + ' = ' + variable + ' }']
            if entry.get('value_kind') == 'runtime':
                scale = 100 if '%' in display_format and '%%' not in display_format else 1
                threshold = format(Decimal(10) ** -digits / scale, 'f')
                commands.append('OR = { check_variable = { ' + value + ' = ' + threshold + ' compare = greater_than_or_equals } '
                                'check_variable = { ' + value + ' = -' + threshold + ' compare = less_than_or_equals } }')
            branches.append('    text = {\n        trigger = { ' + deferred(' '.join(commands)) + ' }\n'
                            '        localization_key = ' + locname + '\n    }\n')
        self.script.append('defined_text = {\n    name = ' + function + '\n' + ''.join(branches)
                           + '    text = { localization_key = nbv_empty_text }\n}\n')
        self.fragments.setdefault(metric_id, {}).setdefault(profile, []).append((f'[{function}]', [index]))
        return dict(snapshot_variable=variable, snapshot_function=function, snapshot_name_loc_key=source_name)

    def metric_roots(self, metric_id):
        roots = []
        for profile, fragments in self.fragments.get(metric_id, {}).items():
            layer = 0
            while len(fragments) > 1:
                grouped = []
                for offset in range(0, len(fragments), 8):
                    members = fragments[offset:offset + 8]
                    group_id = f'{metric_id}_{profile}_{layer}_{offset // 8}'
                    function = 'NBVSnapshotSourceGroup' + group_id
                    locname = 'nbv_snapshot_source_group_' + group_id
                    indices = [index for _, items in members for index in items]
                    for locale in self.locales:
                        locale[locname] = ''.join(ref for ref, _ in members)
                    condition = 'OR = { ' + ' '.join(nonzero(ARRAY + '^' + str(index)) for index in indices) + ' }'
                    self.script.append('defined_text = {\n    name = ' + function + '\n    text = {\n'
                                       '        trigger = { ' + condition + ' }\n'
                                       '        localization_key = ' + locname + '\n    }\n'
                                       '    text = { localization_key = nbv_empty_text }\n}\n')
                    grouped.append((f'[{function}]', indices))
                fragments = grouped
                layer += 1
            roots.extend(ref for ref, _ in fragments)
        return ''.join(roots)

    def capture_effect(self):
        lines = ['# Explicit refresh only. Native inputs are never read by the snapshot view.',
                 EFFECT + ' = {', '    clear_array = ' + ARRAY,
                 '    resize_array = { array = ' + ARRAY + ' size = ' + str(self.count + 1) + ' value = 0 }']
        lines.extend(self.names.capture(self.gates['vanilla']))
        for profile, gate in self.gates.items():
            plans = [(activation, commands) for (p, activation), commands in self.groups.items() if p == profile]
            if not plans:
                continue
            lines.append('    if = {\n        limit = { ' + gate + ' = yes }')
            for activation, commands in plans:
                lines.append('        if = {\n            limit = { ' + deferred(activation) + ' }')
                lines.extend('            ' + command for command in commands)
                lines.append('        }')
            lines.append('    }')
        lines.append('}')
        return '\n'.join(lines) + '\n'

    def manifest(self):
        return dict(array=ARRAY, effect=EFFECT, size=self.count + 1, activation_groups=len(self.groups),
                    refresh='panel_open_or_manual_refresh_only', group_children_limit=8,
                    names=dict(leader='nbv_snapshot_leader character identity',
                               branch_functions=list(self.names.functions),
                               branch_source_hashes=self.names.file_hashes,
                               native_adjective_sources=sorted(self.names.dynamic_adjectives),
                               limitation='Native country adjectives remain display-time text; arbitrary rendered strings cannot be persisted.'))
