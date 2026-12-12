"""Strict, in-memory graphics merge fixtures. No Lua or game environment."""
import unittest

from trace_graphics import merge_missing


def graphics(text):
    return ('NDefines_Graphics = {\n' + text + '\n}\n'
            'for k,v in pairs( NDefines_Graphics ) do NDefines[k] = v end\n').encode()


class GraphicsTests(unittest.TestCase):
    def test_exact_groups_and_existing_values(self):
        base = graphics('NGraphics={X=1, Y=365*5}, NMapMode={X=2}, NSound={X=3}')
        mod = b'\xef\xbb\xbf' + graphics('NGraphics={X=9; OTHER=1}, NMapMode={ -- X=4 \n }').replace(b'\n', b'\r\n')
        merged, count = merge_missing(base, mod)
        self.assertEqual(count, 2)
        self.assertEqual(merged, mod.replace(b'NGraphics={', b'NGraphics={\r\n\tY = 365*5,')
                         .replace(b'NMapMode={', b'NMapMode={\r\n\tX = 2,'))
        self.assertEqual(merge_missing(base, merged), (merged, 0))

    def test_only_stock_constants_and_identical_duplicate_priorities(self):
        base = graphics('NMapIcons={P=13, P=13, A={{-1,0}, {140.0/255,1}}, B=true; '
                        'C="-- }", D={-- offset\n -90,-12}}')
        mod = graphics('NMapIcons={--[[ } A=2 ]] P=13, P=13, B=false}')
        merged, count = merge_missing(base, mod)
        self.assertEqual(count, 3)
        self.assertIn(b'A = {{-1,0}, {140.0/255,1}},', merged)
        self.assertIn(b'C = "-- }",', merged)
        self.assertIn(b'D = {-- offset\n -90,-12},', merged)
        self.assertIn(b'P=13, P=13, B=false', merged)

    def test_rejects_invalid_or_ambiguous_inputs_in_either_direction(self):
        good = graphics('NGraphics={NEW=1}')
        for bad in (
                graphics('NGraphics={A=get()}'), graphics('NGraphics={A=old}'),
                graphics('NGraphics={A=1,A=2}'), graphics('NGraphics={}, NGraphics={}'),
                graphics('NGraphics={A=1 B=2}'), graphics('NGraphics={A={{X=1}}}'),
                graphics('NGraphics={A=2/0}'), graphics('NGraphics={A=1/0.0}'),
                graphics('NGraphics={--[[ no end\n A=4}'), graphics('NGraphics={A={1,2}'),
                graphics('NGraphics={A=1}') + b'\nNDefines.NGraphics.B=3',
                graphics('NGraphics={A=2}').replace(b'pairs', b'unknown'),
                b'', b'\xff', b'\x00' + good):
            with self.subTest(bad=bad):
                for original, mod in ((bad, good), (good, bad)):
                    notes = []
                    self.assertEqual(merge_missing(original, mod, diagnostics=notes), (mod, 0))
                    self.assertEqual(notes, [dict(reason='graphics_unsupported')])

    def test_extends_only_exact_rgba_prefix_when_new_index_needs_it(self):
        base = graphics('NMapMode={OLD_COLOR_INDEX=0, NEW_COLOR_INDEX=1}, '
                        'NGraphics={BORDER_COLOR_CUSTOM_HIGHLIGHTS={0,1,0,1, 1,0,1,0}}')
        for tail in ('', ',', '; -- unchanged\n'):
            mod = graphics('NMapMode={OLD_COLOR_INDEX=0}, '
                           'NGraphics={BORDER_COLOR_CUSTOM_HIGHLIGHTS={0,1,0,1' + tail + '}}')
            notes = []
            merged, count = merge_missing(base, mod, diagnostics=notes)
            self.assertEqual(count, 1)
            self.assertEqual(notes, [dict(reason='graphics_palette_extended', before=1, after=2)])
            self.assertIn(b'NEW_COLOR_INDEX = 1,', merged)
            self.assertIn(b'BORDER_COLOR_CUSTOM_HIGHLIGHTS={0,1,0,1' + tail.encode(), merged)
            self.assertIn(b'1, 0, 1, 0,', merged)
            self.assertEqual(merge_missing(base, merged), (merged, 0))

    def test_custom_or_unaligned_palette_skips_unsafe_indices(self):
        base = graphics('NMapMode={OLD_COLOR_INDEX=0, NEW_COLOR_INDEX=1, OTHER=9}, '
                        'NGraphics={BORDER_COLOR_CUSTOM_HIGHLIGHTS={0,1,0,1, 1,0,1,0}}')
        for palette, index in (('1,1,0,1', 0), ('0,1,0', 0), ('0,1,0,1', 1)):
            mod = graphics(f'NMapMode={{OLD_COLOR_INDEX={index}}}, '
                           f'NGraphics={{BORDER_COLOR_CUSTOM_HIGHLIGHTS={{{palette}}}}}')
            notes = []
            merged, count = merge_missing(base, mod, diagnostics=notes)
            self.assertEqual(count, 1)
            self.assertEqual(notes, [dict(reason='graphics_index_skipped', key='NEW_COLOR_INDEX')])
            self.assertEqual(merged, mod.replace(b'NMapMode={', b'NMapMode={\n\tOTHER = 9,'))


if __name__ == '__main__':
    unittest.main()
