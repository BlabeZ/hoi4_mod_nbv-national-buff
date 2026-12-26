"""Static trace names, with no game installation or launcher required."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from build_trace_patch import _native_labels, labels_for
from trace_view import source_names


class TraceLabelsTests(unittest.TestCase):
    def test_manifest_uses_localized_name_key_and_type(self):
        row = dict(source_id="manifest", name_loc_key="manifest_title", layer=1,
                   mirror="m", source_type="faction_manifest")
        labels = dict(english={"manifest_title": "Global Hegemony"}, simp_chinese={"manifest_title": "全球霸权"})
        self.assertEqual(source_names([row], labels, "english")["m"], "Faction manifest · Global Hegemony")
        self.assertEqual(source_names([row], labels, "simp_chinese")["m"], "阵营目标 · 全球霸权")

    def test_building_labels_are_bilingual(self):
        row = dict(source_id="city_hall", name_loc_key="city_hall", layer=1, mirror="m", source_type="building")
        labels = dict(english={"city_hall": "City Hall"}, simp_chinese={"city_hall": "市政厅"})
        self.assertEqual(source_names([row], labels, "english")["m"], "Building · City Hall")
        self.assertEqual(source_names([row], labels, "simp_chinese")["m"], "建筑 · 市政厅")

    def test_status_fallback_and_same_name_across_mods(self):
        names = dict(a="经济改革", b="经济改革", c="经济改革", d="新法律")
        labels = dict(simp_chinese=names, english={"s": "Stability"})
        rows = [dict(mirror=k, layer=i, owner=owner, source_id=k, name_loc_key=k,
                     source_type="idea", workshop_id="81234")
                for i, (k, owner) in enumerate(zip("abcd", ["原版", "改革包", "[Bad]$token$", "其他包"]))]
        rows.append(dict(source_id="stability_good_modifier", source_type="status",
                         mirror="s", layer=0, name_loc_key="s"))
        actual = source_names(rows, labels, "simp_chinese")
        self.assertEqual(actual, dict(a="经济改革 · 原版", b="经济改革 · 改革包", c="经济改革 · #81234",
                                      d="新法律", s="国家状态 · 高稳定度"))
        names["s"] = "团结度"
        self.assertEqual(source_names(rows, labels, "simp_chinese")["s"], "国家状态 · 团结度")

    def setUp(self):
        temporary = TemporaryDirectory(prefix='nbv-labels-')
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.files, self.owners = {}, {}

    def add(self, name, lines, *, layer=0, lang='simp_chinese', ambiguous=False):
        key = 'localisation/' + name + '.yml'
        path = self.root / key
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes((f'l_{lang}:\r\n' + lines).encode('utf-8-sig'))
        self.files[key] = path
        self.owners[key] = dict(layer=layer, ambiguous_layer=ambiguous)
        return path

    def labels(self, *names):
        return labels_for(self.files, self.owners, set(names))

    def test_mefo_alias_is_language_local_and_does_not_leak_other_names(self):
        self.add('ideas', ' GER_mefo_bills: "梅福券"\r\n')
        self.add('wuw', ' GER_mefo_bills_modifier: "$GER_mefo_bills$" # static\r\n')
        self.add('en', ' GER_mefo_bills_modifier:0 "$GER_mefo_bills$"\n'
                       ' GER_mefo_bills: "MEFO Bills"\n', lang='english')
        self.assertEqual(self.labels('GER_mefo_bills_modifier'), {
            'simp_chinese': {'GER_mefo_bills_modifier': '梅福券'},
            'english': {'GER_mefo_bills_modifier': 'MEFO Bills'}})

    def test_references_obey_layer_order_replace_precedence_and_language_boundaries(self):
        self.add('replace/tip', ' tip: "$phase$"\n', layer=1)
        self.add('replace/names', ' final: "§Y额外名称§!"\n', layer=2)
        self.add('plain_names', ' final: "普通名称"\n', layer=2)
        self.add('replace/earlier', ' final: "上一层"\n', layer=1)
        self.add('middle', ' phase: "$final$"\n tip: "旧名"\n', layer=1)
        self.add('mixed', ' foreign: "$only_english$"\nl_english:\n only_english: "English"\n'
                          'l_french:\n foreign: "Français"\n')
        result = self.labels('tip', 'foreign')
        self.assertEqual(result['simp_chinese'], {'tip': '额外名称', 'foreign': ''})
        self.assertEqual(result['english'], {})

    def test_conflicts_and_ambiguous_files_fail_closed_but_equal_duplicates_are_allowed(self):
        self.add('a', ' tip: "$final$"\n final: "甲"\n ok: "同名"\n bad: "$one$"\n one: "相同"\n')
        self.add('b', ' final: "乙"\n ok:0 "同名"\n bad: "$two$"\n two: "相同"\n')
        self.add('other', ' disputed: "有争议"\n', ambiguous=True)
        self.add('links', ' linked: "$disputed$"\n')
        self.assertEqual(self.labels('tip', 'ok', 'bad', 'linked')['simp_chinese'],
                         {'tip': '', 'ok': '同名', 'bad': '', 'linked': ''})
        self.add('new', ' final: "丙"\n', layer=1)
        self.assertEqual(self.labels('tip')['simp_chinese']['tip'], '丙')

    def test_dynamic_or_partial_alias_and_unsafe_terminal_text_are_not_expanded(self):
        unsafe = ['$good$ extra', '§Y$good$§!', '$good$$good$', '$good|Y$', '[ROOT.GetName]',
                  r'prefix\nsuffix', '£icon', '$[GetKey]$', 'text" "[GetOther]', '§$good§$', '\ufffd']
        lines = ' good: "安全"\n'
        for i, text in enumerate(unsafe):
            lines += f' alias{i}: "$bad{i}$"\n bad{i}: "{text}"\n'
        self.add('bad', lines)
        labels = self.labels(*(f'alias{i}' for i in range(len(unsafe))))['simp_chinese']
        self.assertEqual(labels, {f'alias{i}': '' for i in range(len(unsafe))})

    def test_icon_decorations_leave_static_names_including_aliases(self):
        self.add('inflation', ' inflation: "£inflation_texticon §RInflation§! Effect"\n'
                 ' effect: "$inflation$"\n agent: "£medal|3£Amelia"\n'
                 ' policy: "Tax £coins£ Policy"\n', lang='english')
        self.add('cn', ' agent: "§Y£badge£艾米莉亚§!"\n')
        labels = self.labels('inflation', 'effect', 'agent', 'policy')
        self.assertEqual(labels['english'], dict(inflation='Inflation Effect', effect='Inflation Effect',
                                                 agent='Amelia', policy='Tax Policy'))
        self.assertEqual(labels['simp_chinese'], {'agent': '艾米莉亚'})

    def test_icons_cannot_hide_interpolation_or_unknown_syntax(self):
        unsafe = ['£icon $name$', '£icon|$frame$ Example', '£icons|bad Example', '£icon [ROOT.GetName]',
                  '£icon£', '£100 each', '£icon§YName§! Surname', '£icon£ @GER Leader', '£icon £ label']
        self.add('bad_icons', ' name: "Name"\n' + ''.join(
            f' key{i}: "{value}"\n' for i, value in enumerate(unsafe)))
        keys = [f'key{i}' for i in range(len(unsafe))]
        self.assertEqual(self.labels(*keys)['simp_chinese'], dict.fromkeys(keys, ''))

    def test_static_rank_titles_and_composite_aliases_reject_unsafe_values(self):
        self.add('titles', r' rank: "安全\n（专家）"' + '\n'
                 r' desc: "\n\n我们可以将合作提升至第5级。"' + '\n'
                 r' note: "头衔\n（附加说明）"' + '\n'
                 ' mixed: "$army$ $tier$$rank$"\n'
                 ' title: "$army$$tier$"\n army: "§Y陆军§!"\n tier: "受制于人"\n'
                 ' join: "$army$ $tier$"\n nested: "$title$$tier$"\n'
                 ' unknown: "$army$$absent$"\n func: "[ROOT.GetName]"\n'
                 ' unsafe: "$func$$army$"\n conflict: "$tier$$second$"\n second: "冲突"\n')
        self.add('other', ' second: "不同"\n')
        self.add('titles_en', r' rank: "Army\n(Expert)"' + '\n', lang='english')
        actual = self.labels('rank', 'desc', 'title', 'join', 'nested', 'unknown', 'unsafe', 'conflict', 'note', 'mixed')
        self.assertEqual(actual['english'], dict(rank='Army (Expert)'))
        self.assertEqual(actual['simp_chinese'], dict(rank='安全（专家）', desc='', title='陆军受制于人',
                                                     join='陆军 受制于人', nested='', unknown='', unsafe='', conflict='',
                                                     note='', mixed=''))

    def test_native_templates_reject_aliases_duplicates_and_unknown_functions(self):
        self.add('first', ' ok: "[NORDIC_get_adjective]海军"\n irq: "[IRQ_navy_modifier_key]"\n'
                 ' leader: "[NORDIC_get_alliance_name]领袖"\n mixed: "[NORDIC_get_adjective]$ok$"\n'
                 ' other: "[Untrusted]军队"\n alias: "$ok$"\n dup: "[IRQ_navy_modifier_key]"\n')
        self.add('second', ' dup: "[IRQ_navy_modifier_key]"\n')
        keys = {'ok', 'irq', 'leader', 'mixed', 'other', 'alias', 'dup'}
        self.assertEqual(self.labels(*keys)['simp_chinese'], dict.fromkeys(keys, ''))
        actual = labels_for(self.files, self.owners, keys, native=True)['simp_chinese']
        self.assertEqual(actual, dict(ok='[NORDIC_get_adjective]海军', irq='[IRQ_navy_modifier_key]',
                                      leader='[NORDIC_get_alliance_name]领袖', mixed='', other='', alias='', dup=''))

    def test_native_labels_disabled_when_any_other_provider_can_override(self):
        import hashlib
        inputs = dict(mods=[], game_version="1.20.2.0", effective_files={})
        with patch('build_trace_patch._NATIVE_LABEL_SHA', hashlib.sha256(b'{}').hexdigest()):
            self.assertTrue(_native_labels(self.root, inputs))
            self.assertFalse(_native_labels(self.root, dict(inputs, mods=[{}])))
            self.assertFalse(_native_labels(self.root, dict(inputs, game_version="1.20.2.1")))
            files = {'localisation/simp_chinese/new.yml': {'sha256': 'changed'}}
            self.assertFalse(_native_labels(self.root, dict(inputs, effective_files=files)))
            file = self.root / 'common/scripted_localisation/new.txt'
            file.parent.mkdir(parents=True)
            file.write_text('defined_text = { name = NORDIC_get_adjective }', encoding='utf8')
            self.assertFalse(_native_labels(self.root, inputs))

    def test_alias_cycles_missing_targets_and_depth_limit(self):
        chain = ''.join(f' link{i}: "$link{i+1}$"\n' for i in range(9))
        self.add('chain', chain + ' link9: "终点"\n a: "$b$"\n b: "$a$"\n'
                                  ' self: "$self$"\n missing: "$undefined$"\n')
        self.assertEqual(self.labels('link0', 'link1', 'self', 'a', 'missing')['simp_chinese'],
                         {'link0': '', 'link1': '终点', 'self': '', 'a': '', 'missing': ''})

    def test_many_alias_hops_only_scan_each_file_once(self):
        first = self.add('one', ' a: "$b$"\n c: "$d$"\n e: "名称"\n')
        second = self.add('two', ' b: "$c$"\n d: "$e$"\n')
        original = Path.read_bytes
        with patch.object(Path, 'read_bytes', autospec=True, side_effect=original) as read:
            self.assertEqual(self.labels('a')['simp_chinese']['a'], '名称')
        self.assertCountEqual([call.args[0] for call in read.call_args_list], [first, second])


if __name__ == '__main__':
    unittest.main()
