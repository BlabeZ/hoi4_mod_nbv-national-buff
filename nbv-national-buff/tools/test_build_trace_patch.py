"""End-to-end tests with local, disposable mod directories. No running game."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import build_trace_patch as builder
from validate_mod import parse_script


class TraceBuildTest(unittest.TestCase):
    def put(self, file, text):
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(text.encode("utf8"))
        return file

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.profile = self.root / "profile"
        self.source = self.root / "other"
        self.game = self.root / "game"
        self.dest = self.root / "patch"
        self.order = self.put(self.profile / "dlc_load.json", '{"enabled_mods":["mod/first.mod"]}')
        self.put(self.profile / "mod/first.mod", f'name="First"\npath="{self.source.as_posix()}"')
        self.put(self.game / "common/ideas/overwritten.txt",
                 "ideas = { country = { ignored = { modifier = { stability_factor = 0.95 } } } }")
        self.put(self.game / "common/modifier_definitions/extra.txt",
                 "new_metric={ value_type=percentage precision=1 category=country }")
        self.file = self.put(self.source / "common/ideas/overwritten.txt",
                             "\ufeffideas = { new_slot = { law=yes abc={ modifier={ stability_factor=0.07 "
                             "new_metric=0.24 } } } }\r\n")
        self.put(self.source / "common/dynamic_modifiers/d.txt",
                 "policy={ enable={ always=yes } new_metric=policy_score }")
        self.put(self.source / "localisation/english/names.yml",
                 '\ufeffl_english:\n abc:0 "Sample law"\n policy:0 "[UntrustedFunction]"\n')
        self.args = (self.game, self.profile, self.order)

    def test_discovery_preserves_inputs_and_tracks_engine_values(self):
        before = self.file.read_bytes()
        result = builder.build(*self.args, self.dest)
        self.assertEqual(len(result["rows"]), 3)
        self.assertEqual({r["key"] for r in result["metrics"]}, {"new_metric", "stability_factor"})
        self.assertEqual(before, self.file.read_bytes())
        self.assertEqual(result, builder.verify(*self.args, self.dest))
        self.assertIn('"First"', (self.dest / "descriptor.mod").read_text())
        self.assertNotIn("remote_file_id", (self.dest / "descriptor.mod").read_text())
        names = (self.dest / "localisation/english/nbvt_trace_l_english.yml").read_text("utf-8-sig")
        self.assertIn("Sample law", names)
        self.assertIn("Law · Sample law", names)
        self.assertIn("Tracking 2 / 2 candidates", names)
        self.assertIn("Dynamic modifier · policy", names)
        self.assertIn("Tracking only, not added · New metric", names)
        self.assertIn("hidden_modifier = {", (self.dest / "common/ideas/overwritten.txt").read_text())
        self.assertNotIn("[UntrustedFunction]", names)
        self.assertNotIn("ignored", names)
        for row in result["rows"]:
            self.assertIn("ROOT.modifier@" + row["mirror"], names)
            self.assertIn(row["mirror"], (self.dest / row["file"]).read_text())
        for path in self.dest.rglob("*"):
            if path.suffix.lower() in (".txt", ".gui", ".mod") and "synchronized_dynamic_tokens" not in path.parts:
                parse_script(path.read_text("utf-8-sig"), str(path))
        self.assertFalse((self.profile / "mod/nbv_trace_patch.mod").exists())
        with self.assertRaises(FileExistsError):
            builder.build(*self.args, self.dest)
        self.put(self.file, "# revised")
        with self.assertRaisesRegex(ValueError, "重建"):
            builder.verify(*self.args, self.dest)

    def test_filtered_mirrors_and_output_tampering(self):
        manifest = builder.build(*self.args, self.dest, ["new_metric"], 1, ["policy"])
        self.assertEqual(manifest["rows"][0]["source_id"], "policy")
        self.assertFalse((self.dest / "common/ideas/overwritten.txt").exists())
        self.put(self.dest / "common/unexpected.txt", "test")
        with self.assertRaisesRegex(ValueError, "补丁文件"):
            builder.verify(*self.args, self.dest)

    def test_cross_file_collision_and_partial_file(self):
        self.put(self.source / "common/ideas/second.txt",
                 "ideas={other_slot={abc={modifier={stability_factor=0.02}}}}")
        manifest = builder.build(*self.args, self.dest)
        self.assertEqual(manifest["skipped"]["duplicate_definition"], 3)
        self.assertEqual({row["key"] for row in manifest["rows"]}, {"new_metric"})
        self.assertFalse((self.dest / "common/ideas/overwritten.txt").exists())

    def test_duplicate_without_selected_key_is_also_skipped(self):
        self.put(self.source / "common/ideas/second.txt", "ideas={other_slot={ABC={cost=20}}}")
        manifest = builder.build(*self.args, self.dest, ["new_metric"])
        self.assertEqual(manifest["skipped"]["duplicate_definition"], 1)
        self.assertEqual([r["source_id"] for r in manifest["rows"]], ["policy"])

    def test_never_copies_a_disputed_file(self):
        other = self.root / "second"
        self.put(self.profile / "mod/second.mod", f'name="Second"\npath="{other.as_posix()}"')
        self.put(self.order, '{"enabled_mods":["mod/first.mod","mod/second.mod"]}')
        self.put(other / "common/ideas/overwritten.txt",
                 "ideas={slot={test_law={modifier={stability_factor=0.17}}}}")
        manifest = builder.build(*self.args, self.dest)
        self.assertEqual(manifest["skipped"]["ambiguous_source_file"], 1)
        self.assertFalse((self.dest / "common/ideas/overwritten.txt").exists())
        self.assertEqual([r["source_id"] for r in manifest["rows"]], ["policy"])

    def test_builtins_and_custom_tokens_are_case_insensitive(self):
        self.put(self.source / "common/modifier_definitions/other.txt",
                 "STABILITY_FACTOR={ value_type=percentage category=country }")
        manifest = builder.build(*self.args, self.dest)
        self.assertEqual({r["key"] for r in manifest["rows"]}, {"new_metric", "stability_factor"})

    def test_default_portfolio_includes_traits_dynamics_and_decisions(self):
        self.put(self.source / "common/ideas/laws.txt", "ideas={laws={law=yes " +
                 " ".join(f"law{i}={{modifier={{new_metric=0.2}}}}" for i in range(100)) + "}}")
        self.put(self.source / "common/country_leader/minister.txt",
                 "leader_traits={minister={new_metric=0.35}}")
        self.put(self.source / "common/decisions/choice.txt",
                 "slot={choice={modifier={new_metric=0.10}}}")
        manifest = builder.build(*self.args, self.dest, limit=16)
        self.assertEqual({r["source_type"] for r in manifest["rows"]}, {"trait", "idea", "decision", "dynamic"})
        self.assertEqual(len(manifest["rows"]), 16)

    def test_rejects_protected_and_stale_destinations(self):
        for root in (self.source, self.profile, self.game):
            with self.assertRaises(ValueError):
                builder.build(*self.args, root / "new_patch")
            self.assertFalse((root / "new_patch").exists())
        with self.assertRaises(ValueError):
            builder.build(*self.args, self.dest, ["nonexistent"])
        first = builder.scan_playset(*self.args)
        with patch.object(builder, "scan_playset", side_effect=[first, ({}, {}, {"sha256":"changed"})]):
            with self.assertRaisesRegex(ValueError, "输入变动"):
                builder.build(*self.args, self.dest)
        self.assertFalse(self.dest.exists())


if __name__ == "__main__":
    unittest.main()
