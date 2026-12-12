"""Streaming validation must retain parser semantics and reject late errors."""
from pathlib import Path
import tempfile
import tracemalloc
import unittest

from validate_mod import ParseError, StreamingScript, ScriptCollection, parse_script, script_signature, walk


class StreamingValidationTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.path = Path(self.directory.name) / 'source.txt'

    def write(self, text):
        self.path.write_text(text, encoding='utf-8')
        return StreamingScript(self.path, 'test')

    def test_equivalent_ast_order_line_numbers_quotes_and_comments(self):
        text = ('# ignored } " {\nvalue = "quoted { \\" }"\n'
                'defined_text = { name = one text = { localization_key = "a#b" } } '
                'defined_text = { name = two text = { localization_key = "two\\\\path" } }\n'
                'multiline = "first {\nsecond } # still text\nthird \\" fourth"\n'
                'array = { bare { inside = x } bare }\ntrailing_scalar\n')
        streamed = self.write(text)
        expected = parse_script(text, 'test')
        actual = list(streamed)
        self.assertEqual([script_signature(e) for e in actual], [script_signature(e) for e in expected])
        self.assertEqual([(e.key, e.line) for e in walk(actual)], [(e.key, e.line) for e in walk(expected)])
        self.assertEqual(list(streamed), actual, 'a second complete validation traversal must not be empty')

    def test_late_syntax_errors_match_the_original_parser(self):
        for suffix in ('\n}', '\nlate = { open = yes', '\nlate =', '\nlate >= { x = y }',
                       '\nlate = "unterminated', '\nlate = { field >= }'):
            text = 'first = { valid = yes }\n# intermediate comment\nsecond = { valid = no }' + suffix
            with self.subTest(suffix=suffix):
                with self.assertRaises(ParseError) as eager:
                    parse_script(text, 'test')
                with self.assertRaises(ParseError) as streamed:
                    list(self.write(text))
                self.assertEqual(str(streamed.exception), str(eager.exception))

    def test_orphan_scalars_after_a_valid_block_are_not_discarded(self):
        tree = self.write('first = { x = yes }\norphan\nsecond = { x = no }\n')
        self.assertEqual([e.value for e in tree if e.key is None], ['orphan'])
        combined = ScriptCollection([tree, [parse_script('third = 3')[0]]])
        self.assertEqual([e.key for e in combined], ['first', None, 'second', 'third'])
        self.assertEqual([e.key for e in combined], ['first', None, 'second', 'third'])

    def test_stream_peak_memory_does_not_scale_with_definition_count(self):
        text = ''.join(f'defined_text = {{ name = source_{i} text = {{ trigger = {{ check_variable = {{ nbv_x = {i} }} }} localization_key = loc_{i} }} }}\n'
                       for i in range(3000))
        tree = self.write(text)
        tracemalloc.start()
        try:
            count = sum(1 for _ in tree)
            stream_peak = tracemalloc.get_traced_memory()[1]
        finally:
            tracemalloc.stop()
        tracemalloc.start()
        try:
            eager = parse_script(text)
            eager_peak = tracemalloc.get_traced_memory()[1]
        finally:
            tracemalloc.stop()
        self.assertEqual(count, len(eager))
        self.assertLess(stream_peak * 5, eager_peak)


if __name__ == '__main__':
    unittest.main()
