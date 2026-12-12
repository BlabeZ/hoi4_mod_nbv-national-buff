"""Synthetic, read-only tests for direct national technology contributions."""
import hashlib
import unittest

from trace_technology import collect_technologies
from validate_mod import parse_script


KEY = "production_speed_buildings_factor"
INDUSTRY = "common/technologies/industry.txt"
OTHER = "common/technologies/misc.txt"


class MemoryFile:
    def __init__(self, text):
        self.data = text.encode() if isinstance(text, str) else text

    def read_bytes(self):
        return self.data


def collect(texts, keys=(KEY,), disputed=()):
    files = {k: MemoryFile(v) for k, v in texts.items()}
    owners = {rel: dict(relative=rel, name="Example", layer=1, workshop_id="123",
                        vanilla_relative=INDUSTRY if rel == INDUSTRY else None,
                        ambiguous_layer=rel in disputed, sha256=hashlib.sha256(path.data).hexdigest())
              for rel, path in files.items()}
    diagnostics = []
    rows = collect_technologies(files, owners, set(keys), diagnostics)
    return rows, {d["reason"] for d in diagnostics}


class TechnologyTests(unittest.TestCase):
    def test_two_distinct_five_percent_technologies(self):
        text = ("\ufefftechnologies = {\r\n"
                "  building_construction_1 = { allow = { always = yes }\r\n"
                "    production_speed_buildings_factor = 0.05 # first\r\n }\r\n"
                "  administration_construction_1 = { production_speed_buildings_factor = +.050 }\r\n}")
        rows, issues = collect({INDUSTRY: text})
        self.assertFalse(issues)
        self.assertEqual([r["line"] for r in rows], [3, 5])
        self.assertEqual([r["value"] for r in rows], ["0.05", "+.050"])
        self.assertNotEqual(rows[0]["mirror"], rows[1]["mirror"])
        for row in rows:
            token = row["source_id"]
            self.assertEqual(row["name_loc_key"], token)
            self.assertEqual(row["file"], INDUSTRY)
            self.assertEqual(row["source_type"], "technology")
            self.assertEqual((row["owner"], row["layer"], row["workshop_id"]), ("Example", 1, "123"))
            self.assertFalse(row["new_file"])
            self.assertRegex(row["mirror"], r"^nbvt_tech_[0-9a-f]{20}$")
            self.assertEqual(row["activation"], f"AND = {{ has_tech = {token} "
                             f"is_in_array = {{ array = researched_techs value = token:{token} }} }}")
            self.assertEqual(len(parse_script(row["activation"])), 1)
        other, _ = collect({OTHER: text.replace("0.05", "-0.10").replace("building_construction_1",
                                                                         "BUILDING_CONSTRUCTION_1")})
        self.assertTrue(other[0]["new_file"])
        self.assertEqual(other[0]["mirror"], rows[0]["mirror"])

    def test_only_direct_unconditional_literal_assignments(self):
        text = """technologies = {
          @table = 1
          works = {
            name = shared_name
            stability_factor = -0.035
            start_year = 1962
            research_cost = 3
            infantry = { stability_factor = -0.2 }
            enable_equipments = { special }
            on_research_complete = { stability_factor = 0.1 }
            modifier = { production_speed_buildings_factor = 5 }
          }
          skipped = { conditional_modifier = {} stability_factor = 2 }
          bad = { do_effect = { always = no } stability_factor = 2 }
          unbalanced = { token stability_factor = 2 }
          "bad:key" = { stability_factor = 2 }
          bad_name = { name = ok name = duplicate stability_factor = 2 }
          parameter = { stability_factor = @table }
          duplicate = { stability_factor = 1 STABILITY_FACTOR = 2 }
          no = { stability_factor = -.000 }
          variable = { stability_factor = local_variable }
          quoted = { stability_factor = "2.00" }
          comparison = { stability_factor > 0.1 }
          nested = { stability_factor = { base = 2 } }
        }
        ignored = { wrong = { stability_factor = 3 } }"""
        rows, issues = collect({INDUSTRY: text}, (KEY, "stability_factor", "research_cost", "start_year"))
        row, = rows
        self.assertEqual((row["source_id"], row["key"], row["name_loc_key"], row["value"]),
                         ("works", "stability_factor", "shared_name", "-0.035"))
        self.assertTrue({"conditional_or_malformed_technology", "invalid_technology_definition",
                         "ambiguous_technology_name", "duplicate_modifier_key",
                         "nonliteral_technology_modifier"}.issubset(issues))

    def test_duplicate_ids_quarantined_even_without_matching_bonus(self):
        main = f"technologies = {{ tax = {{ {KEY} = 0.1 }} unique = {{ {KEY} = .02 }} }}"
        with_duplicate = "technologies = { TAX = { research_cost = 1 } }"
        broken = "technologies = { Tax = {"
        for extras in ({INDUSTRY: main + with_duplicate},
                       {INDUSTRY: main, OTHER: with_duplicate},
                       {INDUSTRY: main, OTHER: broken},
                       {INDUSTRY: main, OTHER: b'technologies={ "TAX"={}\xff'}):
            with self.subTest(files=extras):
                rows, issues = collect(extras)
                self.assertEqual([r["source_id"] for r in rows], ["unique"])
                self.assertIn("duplicate_or_unverifiable_technology", issues)

    def test_ambiguous_files_ignored_without_scanning_other_databases(self):
        text = f"technologies = {{ tax = {{ {KEY} = 0.1 }} }}"
        self.assertEqual(collect({"common/ideas/fake.txt": text}), ([], set()))
        self.assertEqual(collect({INDUSTRY: text}, disputed={INDUSTRY}),
                         ([], {"ambiguous_technology_file"}))
        self.assertEqual(collect({INDUSTRY: text, INDUSTRY.upper(): text.replace("tax", "other")}),
                         ([], {"ambiguous_technology_file"}))
        self.assertEqual(collect({INDUSTRY: text}, (KEY, KEY.upper())),
                         ([], {"invalid_or_ambiguous_target_keys"}))
        with self.assertRaises(ValueError):
            collect_technologies({INDUSTRY: MemoryFile(text)}, {INDUSTRY: dict(relative=INDUSTRY, sha256="bad")},
                                 {KEY}, [])


if __name__ == "__main__":
    unittest.main()
