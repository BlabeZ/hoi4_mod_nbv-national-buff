"""Read-only diagnostics on tiny local fixtures. No game or Steam required."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from diagnose_log import diagnose, digest, summary, save_summary


class DiagnosticTests(unittest.TestCase):
    def test_report_stays_in_run_and_cannot_replace_prior_evidence(self):
        self.log("incorrect checksum for DLC")
        report = diagnose(self.run)
        before = self.snapshot()
        path = save_summary(self.run, report)
        self.assertEqual(path, self.run / "diagnostics.txt")
        self.assertEqual(path.read_text("utf-8-sig"), summary(report) + "\n")
        with self.assertRaises(FileExistsError):
            save_summary(self.run, report)
        self.assertEqual(before, {k: v for k, v in self.snapshot().items() if k != path})

    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name).resolve()
        self.run, self.mod, self.game = root / "trial", root / "addon", root / "game"
        self.patch, self.profile = self.run / "patch", self.run / "profile"
        self.logs = self.profile / "logs"
        self.game.mkdir()
        self.mod.mkdir()
        self.reg = "mod/ugc_888.mod"
        self.write(self.profile / self.reg, f'name="示例"\npath="{self.mod.as_posix()}"\nremote_file_id="888"\n')
        self.write(self.profile / "mod/nbv_trace_patch.mod",
                   f'name="NBV"\npath="{self.patch.as_posix()}"\n')
        enabled = [self.reg, "mod/nbv_trace_patch.mod"]
        self.write(self.profile / "dlc_load.json", json.dumps(dict(enabled_mods=enabled)))
        entry = dict(registration=self.reg, layer=1, workshop_id="888", path=str(self.mod))
        self.inputs = dict(game_root=str(self.game), mods=[entry], effective_files={})
        self.manifest = self.patch / "nbv-trace-manifest.json"
        self.save_manifest()

    @staticmethod
    def write(path, text):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def save_manifest(self, files=None):
        self.write(self.manifest, json.dumps(dict(inputs=self.inputs, files=files or {})))
        self.write(self.run / "preview.json", json.dumps(dict(
            manifest_sha256=digest(self.manifest), profile_files={self.reg: digest(self.profile / self.reg)})))

    def log(self, *records, filename="error.log"):
        self.write(self.logs / filename, "".join(f"[20:05:10][no_game_date]: {r}\n" for r in records))

    def snapshot(self):
        return {file: digest(file) for file in self.run.parent.rglob("*") if file.is_file()}

    def test_groups_multiline_warnings_and_reverse_lookup_without_writing(self):
        self.write(self.game / "common/defines/00_graphics.lua", "OLD = 1\nNEEDED = 45")
        self.write(self.mod / "common/defines/00_graphics.lua", "OLD = 1")
        for name in ("original", "old"):
            self.write(self.mod / f"events/{name}.txt", "country_event = {\n id = repeated.1\n}")
        self.write(self.mod / "interface/old.gfx", 'texturefile = "gfx/icon.dds"')
        self.log("incorrect checksum for DLC", f"Invalid supported_version in file: {self.reg} line: 4",
                 "\nLUA Error: incorrect lua value: NEEDED",
                 'Warning for define "NMap.NEEDED": Value 0 is too small',
                 "Failed to create id 45 50. Already exists in game.", "Reverse id lookup: id 45 = repeated.1",
                 "Texture Handler encountered missing texture file: gfx/icon.dds",
                 "Couldn't find texture file: 'gfx/icon.dds'", "Unknown failure", "Unknown failure",
                 'Error in common/scripted_guis/nbv_scripted_gui.txt at line: 49')
        before = self.snapshot()
        report = diagnose(self.run)
        self.assertEqual(before, self.snapshot())
        self.assertEqual((report["error_records"], report["context_records"]), (11, 1))
        self.assertEqual(report["origins"], dict(game=1, mod=4, unknown=1, nbv=1))
        self.assertIn("示例（888）", summary(report))
        conflict = next(g for g in report["groups"] if g["category"] == "重复事件编号")
        self.assertEqual(len(conflict["files"]), 2)
        repeated = next(g for g in report["groups"] if g["kind"] == "unknown")
        self.assertEqual(repeated["details"][0]["records"], 2)
        json.dumps(report)

    def test_separate_preview_uses_registered_patch_and_rejects_conflicting_mods(self):
        shared = self.run.parent / "other-preview" / "patch"
        self.write(shared / self.manifest.name, self.manifest.read_text(encoding="utf-8"))
        self.write(self.profile / "mod/nbv_trace_patch.mod", f'name="NBV"\npath="{shared.as_posix()}"\n')
        self.write(self.manifest, "{}")  # Irrelevant copy beside the profile.
        self.write(self.game / "interface/menu.gui", 'name = "missing_button"')
        self.write(self.mod / "interface/menu.gui", 'name = "old_button"')
        self.log("Undefined GUI_TYPE: missing_button",
                 'Error: Failed to create containerWindowType "missing_button".')
        report = diagnose(self.run)
        self.assertEqual(report["origins"]["mod"], 1)
        other = self.run.parent / "other"
        self.write(other / "interface/menu.gui", 'name = "different_button"')
        self.write(self.profile / "mod/other.mod", f'name="other"\npath="{other.as_posix()}"\n')
        self.write(self.profile / "dlc_load.json", json.dumps(dict(
            enabled_mods=[self.reg, "mod/other.mod", "mod/nbv_trace_patch.mod"])))
        self.assertEqual(diagnose(self.run)["origins"]["unknown"], 1)

    def test_copied_sources_stale_hashes_and_ambiguous_paths_do_not_get_blame(self):
        source = "common/ideas/mine.txt"
        self.write(self.mod / source, "original")
        self.write(self.patch / source, "copy with edits")
        self.inputs["effective_files"][source] = dict(layer=1, relative=source, sha256=digest(self.mod / source))
        self.write(self.game / "history/units/original.txt", "data")
        self.save_manifest({source: digest(self.patch / source)})
        self.log("failure in " + source, "failure in history/units/original.txt",
                 "unknown in history/../other.txt", "unrecognized message")
        self.assertEqual(diagnose(self.run)["origins"], dict(game=1, mod=0, unknown=3, nbv=0))
        self.write(self.mod / source, "later update")
        self.save_manifest()
        self.assertTrue(diagnose(self.run)["warnings"])
        self.write(self.manifest, "{}")
        with self.assertRaises(ValueError):
            diagnose(self.run)

    def test_uses_actual_trigger_definition_not_file_which_calls_it(self):
        path = "common/scripted_triggers/foreign.txt"
        self.write(self.mod / path, "\ufefffirst_key = {}")
        self.write(self.game / "common/scripted_localisation/caller.txt", "first_key = yes")
        self.log(f'Warning: Possible portability issue with key "\ufefffirst_key" in file: "{path}"',
                 "Invalid trigger 'first_key' in common/scripted_localisation/caller.txt line : 23",
                 'Error: "Unknown trigger-type: first_key, near line: 23" in file: '
                 '"common/scripted_localisation/caller.txt" near line: 24')
        report = diagnose(self.run)
        self.assertEqual(report["origins"], dict(game=0, mod=1, unknown=0, nbv=0))
        self.assertEqual(report["groups"][0]["records"], 3)

    def test_localisation_duplicates_are_per_key_and_mixed_owners_are_explicit(self):
        paths = ["localisation/base.yml", "localisation/override.yml"]
        for root, rel in zip((self.game, self.mod), paths):
            self.write(root / rel, 'l_english:\n same: "example"')
        self.log("The game has loc key collisions. Check logs/text.log for more details",
                 f"Missing UTF8 BOM in {paths[1]}",
                 f"Localization file '{paths[1]}' should be in in utf-8-bom encoding")
        self.log(*(f"l_english: Duplicate localization found, key: same, file: {rel}, value: example"
                   for rel in paths), filename="text.log")
        result = diagnose(self.run)
        self.assertEqual(result["translation_keys"], 1)
        self.assertEqual(result["origins"], dict(game=0, mod=1, unknown=1, nbv=0))
        self.write(self.profile / self.reg, 'name="changed"')
        result = diagnose(self.run)
        self.assertTrue(result["warnings"])
        self.assertEqual(result["origins"]["mod"], 0)


if __name__ == "__main__":
    unittest.main()
