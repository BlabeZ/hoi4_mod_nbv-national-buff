"""Check metric selection independently of the number of allowed mirrors."""
from pathlib import Path
import json
import tempfile
import unittest

from trace_selection import allocate, choose_metrics, read_rules, tiny_percent


def row(key, n, value="0.02", kind="idea", law=False):
    return dict(key=key, source_id=f"s{n}", mirror=f"{key}_{n}", file="mod.txt", line=n,
                new_file=True, layer=1, source_type=kind, law=law, value=value)


class TraceSelectionTests(unittest.TestCase):
    def test_budget_never_splits_an_idea_between_metrics(self):
        rows = [row('a', 1), row('b', 1), row('c', 2, kind='trait')]
        self.assertEqual(allocate(rows, 1, (), {}), rows[2:])
        self.assertEqual(allocate(rows, 2, ('s1',), {}), rows[:2])
        self.assertEqual(allocate(rows[:2], 1, ('s1',), {}), [])

    def test_preferred_country_and_unprefixed_history_references(self):
        rows = [row('a', 1, law=True), row('b', 2), row('c', 3), row('c', 4)]
        rows[2]['source_id'] = 'R56_SOV_industry'
        rows[3]['source_id'] = 'SOSOV_item'
        for seq in (rows, list(reversed(rows))):
            chosen = allocate(seq, 2, (), {}, country='SOV', starting={'s2'})
            self.assertEqual({r['source_id'] for r in chosen}, {'s2', 'R56_SOV_industry'})
            self.assertEqual(allocate(seq, 1, ('sosov',), {}, country='SOV', starting={'s2'}), rows[3:])

    def setUp(self):
        self.rules = read_rules()
        self.registry = {k: dict(fmt="+=%1", custom=k.startswith("extra"))
                         for k in ("primary", "rare", "frequent", "extra", "extra2", "extra3")}
        self.base = [dict(key=k, display_priority_band="high" if k == "primary" else "low")
                     for k in ("primary", "rare", "frequent")]

    def select(self, rows, **kwargs):
        return choose_metrics(self.base, self.registry, rows, self.rules, **kwargs)

    def test_preserve_common_and_drop_rare_inactive_or_tiny(self):
        entries = [row("rare", 1)] + [row("frequent", i, "0.0005") for i in range(25)]
        s = self.select(entries)
        self.assertEqual(s["included"], {"primary": "common"})
        self.assertEqual(s["omitted"], {"rare": "rare", "frequent": "small_percent"})
        self.assertEqual(self.select([])["reasons"], {"no_direct_source": 2})
        entries.append(row("frequent", 26, "-0.01"))
        self.assertEqual(self.select(entries)["included"]["frequent"], "recurring")

    def test_units_cannot_be_compared_without_known_scale(self):
        self.assertTrue(tiny_percent([row("x", 1, "0.5")], "Y=%%2", 1))
        self.assertFalse(tiny_percent([row("x", 1, "-1")], "Y=%%2", 1))
        self.assertFalse(tiny_percent([row("x", 1, "0.005")], "Y=3", 1))
        self.assertFalse(tiny_percent([row("x", 1, "input")], "Y=%1", 1))

    def test_custom_dynamics_laws_and_repeated_metrics(self):
        entries = [row("extra", 1, "input", "dynamic"), row("rare", 1, law=True),
                   row("extra3", 1)] + [row("extra2", i) for i in range(3)]
        s = self.select(entries)
        self.assertEqual(s["included"], {"primary": "common", "extra": "custom_dynamic",
                                         "rare": "law", "extra2": "recurring"})
        self.assertEqual(s["omitted"], {"extra3": "rare", "frequent": "no_direct_source"})
        self.assertIn("extra3", self.select(entries, all_metrics=True)["included"])

    def test_large_dynamic_recovers_only_variable_metrics_of_an_already_visible_source(self):
        self.rules.update(other_min_sources=3)
        rare = row("rare", 1, "global.amount", kind="dynamic")
        fixed = row("frequent", 1, "0.08", kind="dynamic")
        active = row("primary", 1, kind="dynamic")
        rows = [rare, fixed, active]
        chosen = self.select(rows)
        self.assertEqual(chosen["included"], {"primary": "common", "rare": "dynamic_group"})
        self.assertEqual(chosen["omitted"], {"frequent": "rare"})
        self.assertEqual(chosen["reasons"], {"rare": 1})
        self.assertNotIn("rare", self.select([active, rare, rare])["included"])
        self.assertNotIn("rare", self.select([rare, fixed, dict(active, source_id="s2")])["included"])
        self.assertNotIn("rare", self.select([active, fixed, dict(rare, value="@small")])["included"])
        self.rules.update(always_exclude=["rare"])
        self.assertEqual(self.select(rows)["omitted"]["rare"], "excluded")

    def test_preferences_and_explicit_pick(self):
        self.rules.update(always_include=["rare", "other_mod"], always_exclude=["primary"])
        s = self.select([])
        self.assertEqual(s["included"], {"rare": "pinned"})
        self.assertEqual(s["unknown_preferences"], ["other_mod"])
        self.assertEqual(s["omitted"]["primary"], "excluded")
        self.assertIn("primary", self.select([], keys=["primary"])["included"])
        self.assertIn("extra", self.select([row("extra", 17)], focus=("s17",))["included"])

    def test_ambiguous_configuration_stops_with_actionable_error(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "rules.json"
            for kwargs in (dict(other_min_sources=0), dict(min_percentage_points=-1),
                           dict(always_include=["rare"], always_exclude=["rare"]), dict(typo=1)):
                path.write_text(json.dumps(dict(self.rules, **kwargs)), encoding="utf8")
                with self.assertRaises(ValueError):
                    read_rules(path)

    def test_budget_does_not_drop_minor_parts_of_a_retained_metric(self):
        rows = [row("x", 1, "0.00001"), row("x", 2), row("x", 3, kind="trait"),
                row("y", 4, kind="dynamic"), row("y", 5, law=True)]
        reasons = {"x": "common", "y": "custom_dynamic"}
        self.assertEqual(allocate(rows, 5, (), reasons), rows)
        self.assertEqual(allocate(rows, 1, ("s1",), reasons), rows[:1])
        result = allocate(rows, 4, (), reasons)
        self.assertEqual(len({r["mirror"] for r in result}), 4)
        self.assertEqual({r["source_type"] for r in result}, {"idea", "dynamic", "trait"})
        self.assertTrue(any(r["law"] for r in result))
        self.assertEqual(allocate(list(reversed(rows)), 4, (), reasons), result)


if __name__ == "__main__":
    unittest.main()
