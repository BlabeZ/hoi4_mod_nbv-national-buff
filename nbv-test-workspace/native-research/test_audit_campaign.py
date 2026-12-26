"""Synthetic probe records only. No game files, launches or temporary data."""
import unittest

import audit_campaign as audit
import catalog_labels
import check_live
import probe_current as pc


STEM = "nbtest_abcd1234"
MARKER = "NBL_DONE_" + "d" * 32


def catalogue():
    # 13 custom keys, 2 precision keys, 365 stock aliases and 232 other labels.
    extra = catalog_labels.generated_names().keys() | catalog_labels.overhaul_names().keys()
    extra |= catalog_labels.plain_names().keys()
    aliases = sorted({name[4:] for name in catalog_labels.messages()} - extra)
    rows = [(f"{STEM}_x{i:02}", f"NBX-{i:02}") for i in range(pc.COUNT)]
    rows += [(key, "Name") for key in aliases]
    rows += [(f"stock{i}", f"Stock {i}") for i in range(pc.BASE_ROWS - len(aliases))]
    rows += [(f"{STEM}_{key}", f"{STEM}_{key}") for key in ("rate", "flat")]

    for page in range(pc.PAGES):
        actual = page % 14
        yield f"NBX BOOK {page} {actual+1} / 14 ENDBOOK"
        for slot in range(10):
            n = actual * 10 + slot
            fields = "<> <> <> <> <> <>"
            if n < 137:
                key, name = rows[n]
                pair = f"NBXMinus: -{n+1}%\nNBXPlus: +{n+1}%" if n < pc.COUNT else "—"
                fields = f"<{key}> <{name}> <{key}> <0%> <1 / 1> <{pair}>"
            yield f"NBX ROW {page} {slot} {fields} ENDNBX"
    for page in range(pc.LIST_PAGES):
        actual = page % 62
        yield f"NBX LIST {page} {actual+1} / 62 ENDLIST"
        for slot in range(10):
            n = actual * 10 + slot
            key, name = rows[n] if n < len(rows) else ("", "")
            yield f"NBX ITEM {page} {slot} <{key}> <{name}> ENDITEM"


def campaign(lang):
    """Seven live stages, signed pairs for all six categories and cursor checks."""
    names = {k: pair[lang == "english"] for k, pair in check_live.LABELS.items()}
    for step in check_live.STAGES:
        yield f"NBL COUNTRY {step} GER Germany"
        yield f"NBL AGENCY {step} no"
        for key in check_live.KEYS:
            lines = []
            if key != "political_power_factor" and step not in ("before", "removed"):
                minus = 3 if step == "settled" else 5
                lines += [f"{names['hidden']}: +5%", f"{names['plain']}: -{minus}%"]
                if step not in ("pair", "repeat"):
                    lines += [f"{names['visible']}: +17%", f"{names['icon']}: -17%"]
            total = "0.02" if lines and step == "settled" else "0"
            body = "\n".join(lines) if lines else "—"
            yield f"NBL ROW {step} {key} {total} <{body}> ENDROW"
    yield "NBL UNKNOWN <?> ENDROW"

    for i in range(528):
        body = f"NBV-A{i//24:02}: +1%\nNBV-B{i%24:02}: -1%"
        for stage in ("BASE", "CHECK", "AFTER", "END"):
            value = "—" if stage in ("BASE", "END") else body
            yield f"NBL {stage} {i} 0 <{value}> END{stage}"
        yield f"NBL PIN {i%6+1} {i} <{body}> ENDPIN"
        yield f"NBL PAGE {i} 1 / 1 <{body}> ENDPAGE"
        yield f"NBL PANEL {i} <Title {i}    0%> <0%> ENDPANEL"
        yield f"NBL SUM positive {i} 0.01 <+1%> <0.01> <+1%> ENDSUM"
        yield f"NBL SUM balanced {i} 0 <0%> <0> <0%> ENDSUM"

    all_lines = [f"Test {j:02d}: +1%" for j in range(1, 13)]
    yield "NBL LONG <" + "\n".join(all_lines) + "> ENDLONG"
    for i in (0, 1, 2, 3, -1, -2, -3, 200, -200):
        start = i % 3 * 5
        body = "\n".join(all_lines[start:start+5])
        yield f"NBL CURSOR {i} {i%3 + 1} / 3 <{body}> ENDCURSOR"
    yield "NBL SHORT 1 / 1 <—> ENDSHORT"

    for step in ("empty", "added", "removed"):
        for name, raw, value in (("rate", "0.00001", "+0.001%"), ("flat", "-0.00017", "-0.00017")):
            source = "NBV-Extra: " + value
            if step != "added":
                raw, value, source = "0.00000", "0%" if name == "rate" else "0", "—"
            yield f"NBL EXTRA {step} {STEM}_{name} {raw} <{value}> <{source}> <—> ENDEXTRA"
    yield from catalogue()


class Campaign(unittest.TestCase):
    def test_only_correct_campaign_and_before_user_interactions(self):
        definitions = "".join(f"{STEM}_x{i:02} = {{}}\n" for i in range(pc.COUNT))
        script = f"event {STEM}_rate {MARKER}"
        value = f"test {STEM}_flat\n"
        log = f"{value}{MARKER}\nmanual input"
        self.assertEqual(audit.completed(log, MARKER, script, definitions), (value, STEM))
        for invalid in (log + MARKER, log.replace(MARKER, ""), log.replace(STEM, "nbtest_deafbeef"),
                        log + "NBL_DONE_" + "a"*32, "nbtest_aaaaaaaa_x00\n" + log):
            self.assertRaises(ValueError, audit.completed, invalid, MARKER, script, definitions)
        self.assertRaises(ValueError, audit.completed, log, MARKER, script[:-1], definitions)
        self.assertRaises(ValueError, audit.completed, log, MARKER, script, definitions[1:])

    def test_catalogue_loops_labels_and_filtered_selection(self):
        text = "\n".join(catalogue())
        item = [("3", "political_power_factor")]
        panel = "NBL PANEL 3 <\x11Y\x13nbv_mi_texticon 政治点数\x11!    0%> <0%> ENDPANEL"
        self.assertEqual(pc.check_catalogue(text, STEM), dict(registered=13, pages=14, paired=13))
        self.assertEqual(pc.check_inventory(text, STEM),
                         dict(rows=597, samples=15, pages=62, wrap=2, untranslated=0))
        self.assertEqual(audit.titles(text + "\n" + panel, item, STEM),
                         dict(fixed=1, stock=597, stock_aliases=365))
        for original, wrong, check in (
            ("NBX ITEM 61 9 <> <>", "NBX ITEM 61 9 <> <stale>", pc.check_inventory),
            ("NBX LIST 63 2", "NBX LIST 63 3", pc.check_inventory),
            ("NBX ITEM 25 1", "NBX ITEM 25 0", pc.check_inventory),
            ("<stock1> <Stock 1>", "<stock0> <Stock 1>", pc.check_inventory),
            ("<Stock 1>", "< >", pc.check_inventory),
            ("<Stock 1>", "<$VAR$>", pc.check_inventory),
            ("<Stock 1>", "<[?ROOT.Var]>", pc.check_inventory),
            ("NBX BOOK 15 2", "NBX BOOK 15 1", pc.check_catalogue),
            ("NBXMinus: -1%", "NBXMinus: -2%", pc.check_catalogue),
            ("NBX ROW 13 4", "NBX ROW 13 5", pc.check_catalogue),
        ):
            bad = text.replace(original, wrong, 1)
            self.assertNotEqual(text, bad)
            self.assertRaises(ValueError, check, bad, STEM)
        for wrong in ("", " ", "?", "—", "\x11Y\x11!", "$RIGHT$", "nbvn3", "[?ROOT.NBVzzz]",
                      "political_power_factor", "§gHidden§!"):
            with self.subTest(title=wrong):
                bad = panel.replace("\x11Y\x13nbv_mi_texticon 政治点数\x11!", wrong)
                self.assertRaises(ValueError, audit.titles, text + "\n" + bad, item, STEM)
        bad = text.replace("<Name>", "<Other>", 1)
        self.assertRaises(ValueError, audit.titles, bad + "\n" + panel, item, STEM)

    def test_both_languages_and_changed_game_results(self):
        items = [(str(i), "metric" + str(i)) for i in range(528)]
        rows = [dict(id=i, fmt="+%2") for i in range(528)]
        for lang in ("simp_chinese", "english"):
            text = "\n".join(campaign(lang))
            result = audit.audit_text(text, STEM, lang, items, rows)
            self.assertEqual(result["registry"]["checked_totals_and_snapshots"], 1056)
            self.assertEqual(result["registry"]["restored"], 528)
            self.assertEqual(result["pages"]["positions_checked"], 9)
            self.assertEqual(result["custom"], {"rate": "NBV-Extra: +0.001%", "flat": "NBV-Extra: -0.00017"})
        self.assertRaises(ValueError, audit.audit_text, text, STEM, "simp_chinese", items, rows)
        for original, wrong in (("+0.001%", "0%"), ("-0.00017", "-0.0002"), ("<—> ENDEXTRA", "<0> ENDEXTRA"),
                                ("NBV-A00: +1%", "NBV-A00: +2%"), ("NBL END 527 0", "NBL END 527 1"),
                                ("NBL CURSOR 200 3", "NBL CURSOR 200 1"), ("NBL CHECK 11 ", "NBL CHECK 12 "),
                                ("NBL SUM balanced 24 0 <0%>", "NBL SUM balanced 24 0 <+10%>")):
            with self.subTest(corruption=original):
                bad = text.replace(original, wrong, 1)
                self.assertNotEqual(text, bad)
                self.assertRaises(ValueError, audit.audit_text, bad, STEM, lang, items, rows)


if __name__ == "__main__":
    unittest.main()
