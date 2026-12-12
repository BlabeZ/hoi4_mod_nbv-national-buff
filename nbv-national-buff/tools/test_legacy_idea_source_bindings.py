"""Safety and attribution tests for installed legacy minister idea slots."""
import json
from pathlib import Path
import tempfile
import unittest

from build_legacy_idea_source_bindings import build


class LegacyIdeaSourceTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.write('index.json', json.dumps(dict(records=[dict(key=key) for key in
                   ('political_power_factor', 'stability_factor', 'army_org_factor')])))
        self.write('common/idea_tags/test.txt', 'idea_categories = { minister = { slot = head_of_government } }')
        self.write('localisation/simp_chinese/test.yml', 'l_simp_chinese:\n minister_a:0 "部长甲"\n')
        self.write('localisation/english/test.yml', 'l_english:\n minister_a:0 "Minister A"\n')

    def write(self, relative, text):
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding='utf-8' if path.suffix == '.json' else 'utf-8-sig')

    def fixture(self, idea, traits='leader_traits = { skilled = { political_power_factor = 0.1 } }',
                slot='head_of_government'):
        self.write('common/ideas/test.txt', 'ideas = { ' + slot + ' = { minister_a = { ' + idea + ' } } }')
        self.write('common/country_leader/test.txt', traits)
        return build(self.root, self.root / 'index.json')

    def test_merges_direct_and_multiple_traits_once_with_evidence(self):
        data = self.fixture('available = { always = no } modifier = { political_power_factor = 0.05 } '
                            'traits = { skilled diligent honorary }',
                            '@gain = 0.02 leader_traits = { skilled = { political_power_factor = 0.1 } '
                            'diligent = { political_power_factor = @gain stability_factor = -0.05 } honorary = {} }')
        rows = data['by_modifier']['political_power_factor']
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['value_literal'], '0.17')
        self.assertEqual(rows[0]['activation_script'], 'has_idea = minister_a')
        self.assertEqual(rows[0]['merged_component_count'], 3)
        self.assertEqual({e['kind'] for e in rows[0]['contribution_evidence']}, {'idea_modifier', 'trait'})
        self.assertEqual(data['by_modifier']['stability_factor'][0]['value_literal'], '-0.05')

    def test_cancellation_does_not_display_zero(self):
        data = self.fixture('modifier = { political_power_factor = -0.1 } traits = { skilled }')
        self.assertEqual(data['statistics']['binding_count'], 0)
        self.assertEqual(data['excluded'][0]['reason'], 'no_selected_nonzero_modifier')

    def test_unknown_conditional_and_nonliteral_traits_reject_whole_idea(self):
        for body in ('do_effect = { always = yes } political_power_factor = 0.1',
                     'hidden_modifier = { political_power_factor = 0.1 }',
                     'political_power_factor = runtime_value', 'unknown_modifier = 0.1'):
            with self.subTest(body=body):
                data = self.fixture('modifier = { stability_factor = 0.2 } traits = { skilled }',
                                    'leader_traits = { skilled = { ' + body + ' } }')
                self.assertEqual(data['statistics']['binding_count'], 0)

    def test_trait_and_idea_ambiguity_fail_closed(self):
        data = self.fixture('traits = { skilled skilled }')
        self.assertEqual(data['excluded'][0]['reason'], 'duplicate_trait_reference')
        self.write('common/country_leader/duplicate.txt', 'leader_traits = { skilled = { political_power_factor = 0.2 } }')
        data = self.fixture('traits = { skilled }')
        self.assertEqual(data['excluded'][0]['reason'], 'missing_duplicate_or_unverifiable_trait')
        self.write('common/ideas/duplicate.txt', 'ideas = { country = { minister_a = { modifier = { stability_factor = 0.2 } } } }')
        data = self.fixture('traits = { skilled }')
        self.assertEqual(data['excluded'][0]['reason'], 'duplicate_or_unverifiable_idea')

    def test_only_proven_legacy_slots_are_allowed(self):
        data = self.fixture('traits = { skilled }', slot='person_of_influence')
        self.assertEqual(data['statistics']['binding_count'], 0)
        self.write('common/idea_tags/test.txt', 'idea_categories = { research_production = { slot = head_of_government } }')
        data = self.fixture('traits = { skilled }')
        self.assertEqual(data['statistics']['binding_count'], 0)

    def test_on_add_grants_are_not_counted_as_direct_contributions(self):
        data = self.fixture('on_add = { add_stability = 0.5 } traits = { skilled }')
        self.assertEqual(data['by_modifier']['stability_factor'], [])
        self.assertEqual(data['by_modifier']['political_power_factor'][0]['value_literal'], '0.1')

    def test_unparseable_trait_cannot_be_accepted_from_another_file(self):
        self.write('common/country_leader/broken.txt', 'leader_traits = {\n skilled = { political_power_factor = 0.3 }')
        data = self.fixture('traits = { skilled }')
        self.assertEqual(data['statistics']['binding_count'], 0)
        self.assertEqual(data['excluded'][0]['reason'], 'missing_duplicate_or_unverifiable_trait')

    def test_inline_definition_in_broken_file_is_also_ambiguous(self):
        self.write('common/country_leader/broken.txt',
                   'leader_traits = { skilled = { political_power_factor = 0.3 }')
        data = self.fixture('traits = { skilled }')
        self.assertEqual(data['statistics']['binding_count'], 0)
        self.assertEqual(data['excluded'][0]['reason'], 'missing_duplicate_or_unverifiable_trait')


if __name__ == '__main__':
    unittest.main()
