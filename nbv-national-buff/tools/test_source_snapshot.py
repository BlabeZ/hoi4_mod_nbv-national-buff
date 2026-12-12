"""Focused regression checks for frozen source state and deferred mod binding."""
import re
import unittest

from source_snapshot import ARRAY, NativeNameSnapshots, SourceSnapshotBuilder, snapshot_value_plan
from validate_mod import parse_script


def entry(activation='has_idea = test_spirit', profile='vanilla', **changes):
    result = dict(activation_script=activation, profile=profile, value_literal='0.15',
                  name_loc_key='test_spirit', source_type='idea')
    result.update(changes)
    return result


class SourceSnapshotTests(unittest.TestCase):
    def builder(self):
        return SourceSnapshotBuilder({'vanilla': 'vanilla_available', 'kr': 'kr_available'}, ({}, {}))

    def test_only_dynamic_inputs_warn_about_engine_update_timing(self):
        builder = self.builder()
        expression = dict(variable="ROOT.test_input", coefficient="1", offset="0")
        for index, (kind, cached) in enumerate([("dynamic_modifier_variable", False),
                                               ("dynamic_modifier_variable", True),
                                               ("advisor_trait", False)], 1):
            source = entry(value_kind="runtime", source_type=kind, value_expression=expression,
                           cached_contribution_read=cached)
            builder.add_source(source, index, 1, "industry", ["+=%1", "+=%2"])
        builder.add_source(entry(source_type="dynamic_modifier"), 4, 1, "static", ["+=%1"])
        for locale, note in zip(builder.locales, ("变量值，结算前可能不同", "input value, may differ until applied")):
            self.assertIn(note, locale["nbv_snapshot_source_line_1"])
            self.assertIn(note, locale["nbv_snapshot_source_line_1_p2"])
            for index in (2, 3, 4):
                self.assertNotIn(note, locale[f"nbv_snapshot_source_line_{index}"])
        self.assertNotIn("force_update_dynamic_modifier", builder.capture_effect())

    def test_refresh_clears_removed_sources_and_deduplicates_activation(self):
        builder = self.builder()
        builder.add_source(entry(), 1, 1, 'test_spirit', ['%+=1'])
        builder.add_source(entry(value_literal='-0.05'), 2, 2, 'test_spirit', ['%+=1'])
        builder.add_source(entry('has_idea = mod_spirit', 'kr'), 3, 1, 'mod_spirit', ['%+=1'])
        capture = builder.capture_effect()
        parse_script(capture)
        self.assertLess(capture.index('clear_array'), capture.index('resize_array'))
        self.assertIn('size = 4 value = 0', capture)
        self.assertEqual(capture.count('has_idea = test_spirit'), 1)
        self.assertEqual(capture.count('vanilla_available = yes'), 1)
        self.assertEqual(capture.count('kr_available = yes'), 1)
        self.assertEqual(builder.manifest()['activation_groups'], 2)
        # Every native database query is textual and guarded by its dataset.
        tree = parse_script(capture)[0].value
        for profile_if in [node for node in tree if node.key == 'if']:
            self.assertEqual(profile_if.value[0].key, 'limit')
            for active_if in [node for node in profile_if.value if node.key == 'if']:
                self.assertEqual(active_if.value[0].value[0].key, 'meta_trigger')

    def test_affine_runtime_value_is_captured_without_modifying_native_input(self):
        runtime = entry(value_kind='runtime', value_expression=dict(
            variable='ROOT.test_input', coefficient='-2', offset='0.125'))
        commands = snapshot_value_plan(runtime, ARRAY + '^4')
        values = {'ROOT.test_input': 0.25}
        # Independently execute the generated arithmetic against a tiny state.
        for node in parse_script('\n'.join(commands)):
            target, operand = node.value[0].key, node.value[0].value
            value = values[operand] if operand in values else float(operand)
            if node.key == 'set_variable':
                values[target] = value
            elif node.key == 'multiply_variable':
                values[target] *= value
            elif node.key == 'add_to_variable':
                values[target] += value
            else:
                self.fail(node.key)
        self.assertEqual(values[ARRAY + '^4'], -0.375)
        self.assertEqual(values['ROOT.test_input'], 0.25)
        values['ROOT.test_input'] = 0.75
        self.assertEqual(values[ARRAY + '^4'], -0.375)

    def test_display_uses_only_saved_values_and_preserves_precision(self):
        builder = self.builder()
        runtime = entry(value_kind='runtime', source_type='country_leader_trait',
                        value_expression=dict(variable='ROOT.test_input', coefficient='1', offset='0'))
        builder.add_source(runtime, 1, 1, 'test_trait', ['%+=1', '%+=2', '%+=3'])
        script = '\n'.join(builder.script)
        parse_script(script)
        self.assertNotIn('ROOT.test_input', script)
        self.assertNotIn('has_idea', script)
        self.assertNotIn('_available', script)
        self.assertIn('nbv_snapshot_source_values^1 = 0', script)
        self.assertIn('= -0.00001 compare = less_than_or_equals', script)
        for locale in builder.locales:
            value = locale['nbv_snapshot_source_line_1']
            self.assertIn('[?nbv_snapshot_leader.GetName]', value)
            self.assertNotIn('[ROOT.GetLeader]', value)

    def test_group_tree_has_short_expansions_and_all_sources_once(self):
        builder = self.builder()
        for index in range(1, 82):
            builder.add_source(entry(), index, 1, 'test_spirit', ['%+=1'])
        root = builder.metric_roots(1)
        self.assertEqual(len(re.findall(r'\[NBVSnapshotSource', root)), 1)
        locale = builder.locales[0]
        nodes = parse_script('\n'.join(builder.script))
        mappings = {}
        for node in nodes:
            name = next(child.value for child in node.value if child.key == 'name')
            if 'Group' in name:
                text = next(child for child in node.value if child.key == 'text')
                key = next(child.value for child in text.value if child.key == 'localization_key')
                members = re.findall(r'\[([^\]]+)\]', locale[key])
                self.assertLessEqual(len(members), 8)
                mappings[name] = members
        def leaves(name):
            return [leaf for member in mappings[name] for leaf in leaves(member)] if name in mappings else [name]
        self.assertEqual(leaves(root[1:-1]), [f'NBVSnapshotSource{i}' for i in range(1, 82)])

    def test_name_branch_capture_retains_order_and_isolates_vanilla_queries(self):
        names = NativeNameSnapshots({})
        names.functions['example'] = dict(variable='nbv_snapshot_name_example', branches=[
            ('has_cosmetic_tag = first_name', 'first_loc'),
            ('has_cosmetic_tag = second_name', 'second_loc')])
        script = 'test = {\n' + '\n'.join(names.capture('vanilla_available')) + '\n}'
        parse_script(script)
        self.assertLess(script.index('token:nbv_empty_text'), script.index('vanilla_available'))
        self.assertLess(script.index('first_name'), script.index('second_name'))
        self.assertIn('else_if', script)
        self.assertEqual(script.count('meta_trigger'), 2)


if __name__ == '__main__':
    unittest.main()
