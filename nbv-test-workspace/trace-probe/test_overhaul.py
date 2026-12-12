"""In-memory TNO probe tests, independent of the game and Workshop."""
import unittest

import overhaul as probe


class ConstructionTests(unittest.TestCase):
    def setUp(self):
        self.techs = [dict(source_type="technology", source_id=source, key=probe.CONSTRUCTION,
                           value="0.05", function=f"NBVTSource{i}") for i, source in enumerate(probe.GER_TECHS)]
        self.lines = ["Technology · Construction I +5.00%", "Technology · Administration I +5.00%"]
        self.log = "\n".join(f"NBV_TNO_TECH test before {source} source=\n{line} NBV_TECH_END"
                             for source, line in zip(probe.GER_TECHS, self.lines))
        self.tip = "Construction +14.99% Tracking 4 / 4. Trait -5.00% Law +9.99% " + " ".join(self.lines)

    def test_only_auto_tno_with_technology_rows_requires_both(self):
        manifest = {"rows": self.techs}
        self.assertEqual(probe.construction_techs(manifest, "tno", True), self.techs)
        for mod, auto in (("kx", True), ("tno", False)):
            self.assertEqual(probe.construction_techs(manifest, mod, auto), [])
        self.assertEqual(probe.construction_techs({"rows": []}, "tno", True), [])
        for rows in (self.techs[:1], self.techs * 2, [self.techs[0], dict(self.techs[1], value="0.10")],
                     [self.techs[0], dict(self.techs[1], function="NBVTSource0")]):
            with self.assertRaises(ValueError):
                probe.construction_techs({"rows": rows}, "tno", True)

    def test_event_reads_existing_technologies_at_every_phase(self):
        text = probe.event_text("tno", [], "test", [("good", "a"), ("bad", "b")], self.techs)
        probe.parse_script(text, "fixture.txt")
        self.assertNotIn("set_technology", text)
        for phase in ("before", "idea_only", "active", "updated", "removed"):
            for row in self.techs:
                entry = f'NBV_TNO_TECH test {phase} {row["source_id"]} source=[{row["function"]}] NBV_TECH_END'
                self.assertEqual(text.count(entry), 1)

    def test_summary_accepts_display_truncation_and_rejects_missing_or_wrong_rows(self):
        for log, tip, expected in (
            (self.log, self.tip, True),
            (self.log, self.tip.replace("Law +9.99%", "Law +8.99%"), False),
            (self.log, self.tip.replace("Administration I", "Other"), False),
            (self.log, self.tip.replace(self.lines[0], ""), False),
            (self.log + "\n" + self.log, self.tip, False),
            (self.log.replace("+5.00%", "+4.99%"), self.tip.replace("+5.00%", "+4.99%"), False),
        ):
            with self.subTest(log=log, tip=tip):
                checks = {}
                obs = dict(tip=tip, total=.14998, phase="before")
                probe.check_construction(checks, obs, self.techs, log, "test")
                self.assertEqual(all(checks.values()), expected)
                if expected:
                    self.assertAlmostEqual(obs["displayed_sum"], .1499)
                    self.assertEqual(list(obs["technologies"].values()), self.lines)


if __name__ == "__main__":
    unittest.main()
