"""Offline tests for the integrated topbar packages. No executable is launched."""
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import build_achievement as ae
import build_current as base
import build_integrated as combined
import build_topbar as ui
import release_target as target


GAME = Path("E:/Steam/steamapps/common/Hearts of Iron IV")
HAS_RUNTIME = all((base.OUTPUT / src.FOLDER / "manifest.json").is_file() for src in (base, ae))
HAS_RELEASE = all((base.OUTPUT / name / "manifest.json").is_file() for name in combined.FOLDERS.values())


class InputSafety(unittest.TestCase):
    def test_unknown_edition_and_output_inside_input_are_rejected_before_writing(self):
        with TemporaryDirectory() as tmp:
            game = Path(tmp)
            with self.assertRaisesRegex(ValueError, "Unknown edition"):
                combined.build(game, "neither", root=game.parent)
            with self.assertRaisesRegex(ValueError, "outside the game"):
                combined.build(game, "stats", root=game / "game-copy")
            with patch.object(base, "OUTPUT", game):
                for source in (base, ae):
                    with self.assertRaisesRegex(ValueError, "outside the source"):
                        combined.build(game.parent / "readonly", "stats", root=game / source.FOLDER)
            with self.assertRaisesRegex(ValueError, "outside the source"):
                combined.build(game.parent / "readonly", "stats", root=game / combined.AE_FOLDER,
                               from_packages=game)
            with self.assertRaisesRegex(ValueError, "Missing source package"):
                combined.build(game.parent / "readonly", "ae", root=game / "out", from_packages=game)
            with self.assertRaisesRegex(ValueError, "Select verification"):
                combined.build(game.parent / "readonly", "ae", root=game / "out",
                               verify_only=True, from_packages=game)
            self.assertEqual(list(game.iterdir()), [])

    def test_changed_stock_ui_never_enters_output(self):
        with TemporaryDirectory() as tmp:
            game = Path(tmp)
            bad = game / "interface/topbar.gui"
            bad.parent.mkdir()
            bad.write_bytes(b"edited")
            with self.assertRaisesRegex(ValueError, "Unexpected input"):
                combined.plan(game, "stats")
            self.assertEqual(bad.read_bytes(), b"edited")


@unittest.skipUnless((GAME / "hoi4_rev.txt").is_file() and (HAS_RUNTIME or HAS_RELEASE),
    "Requires this release's local game and both inspected program packages")
class IntegratedPackages(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Each UI build modifies only its own dictionary of immutable bytes.
        rows, payload = base.make_payload()
        cls.enterClassContext(patch.object(base, "make_payload", side_effect=lambda: (rows, payload.copy())))
        cls.source = None if HAS_RUNTIME else base.OUTPUT

    @unittest.skipUnless(HAS_RELEASE, "Needs both current packages for the independent rebuild")
    def test_complete_archive_without_runtime_folders(self):
        archive = base.OUTPUT
        with TemporaryDirectory(prefix="nbv-integrated-") as tmp:
            out = Path(tmp)
            with patch.object(base, "OUTPUT", out / "absent"):
                for edition, name in combined.FOLDERS.items():
                    with self.subTest(edition=edition):
                        expected = combined.build(GAME, edition, root=archive, verify_only=True)
                        actual = combined.build(GAME, edition, root=out, from_packages=archive)
                        self.assertEqual(actual, expected)
                        self.assertEqual(combined.build(GAME, edition, root=out, verify_only=True), expected)
                        self.assertEqual((out / name / "manifest.json").read_bytes(),
                                         (archive / name / "manifest.json").read_bytes())
                self.assertEqual(set(p.name for p in out.iterdir()), set(combined.FOLDERS.values()))

    def test_identical_ui_unchanged_programs_and_only_three_rule_files(self):
        topbar = ui.plan(GAME, "base", None)
        ui_digest = sha256(topbar.pop("manifest.json")).hexdigest()
        topbar.pop("README.txt")
        with TemporaryDirectory(prefix="nbv-integrated-") as tmp:
            out = Path(tmp)
            for edition, src in (("stats", base), ("ae", ae)):
                with self.subTest(edition=edition):
                    old = base.OUTPUT / (src.FOLDER if HAS_RUNTIME else combined.FOLDERS[edition])
                    result = combined.build(GAME, edition, root=out, from_packages=self.source)
                    folder = out / combined.FOLDERS[edition]
                    self.assertEqual(result["folder"], folder.name)
                    self.assertEqual(result["executable"], src.PROGRAM)
                    self.assertEqual(target.digest(old / combined.EXE), target.digest(folder / combined.EXE))
                    manifest = json.loads((folder / "manifest.json").read_bytes())
                    self.assertEqual(manifest["ui_manifest_sha256"], ui_digest)
                    self.assertEqual(manifest["release"], ui.RELEASE)
                    self.assertEqual(manifest["runtime"], base.RELEASE)
                    self.assertEqual(manifest["layout"], "base")
                    self.assertEqual(manifest["game_version"], target.VERSION)
                    self.assertEqual(manifest["steam_build"], target.BUILD)
                    self.assertEqual(manifest["source_sha256"], src.PROGRAM)
                    self.assertEqual(manifest["vanilla_order"],
                                     [ae.RULE_MOD, base.MOD] if edition == "ae" else [base.MOD])
                    payload = {p.relative_to(folder).as_posix(): p.read_bytes()
                               for p in (folder / "mod").rglob("*") if p.is_file()}
                    extra = {}
                    if edition == "ae":
                        extra = {name: (old / name).read_bytes() for name in (
                            ae.RULE_FILE, f"mod/{ae.RULE_MOD}.mod", f"mod/{ae.RULE_MOD}/descriptor.mod")}
                        self.assertEqual(manifest["rules_sha256"], ae.RULES)
                        self.assertEqual(manifest["rules_release"], base.RELEASE)
                    self.assertEqual(payload.keys(), topbar.keys() | extra.keys())
                    for name, data in (topbar | extra).items():
                        self.assertEqual(sha256(payload[name]).digest(), sha256(data).digest(), name)
                    self.assertEqual(set(manifest["sha256"]), payload.keys() | {"README.txt", combined.EXE})
                    self.assertEqual(result["files"], len(payload) + 3)
                    notes = (folder / "README.txt").read_text("utf-8-sig")
                    for phrase in ("右上角", "柱状图", "一次", "Steam", "Paradox", "未签名",
                                   "停用原版成就", "加载齐全", "AGENTS.md"):
                        self.assertIn(phrase, notes)
                    # The re-check does not rely on keeping the old packages.
                    with patch.object(base, "OUTPUT", out / "no-intermediate-builds"):
                        self.assertEqual(result, combined.build(GAME, edition, root=out, verify_only=True))
            self.assertEqual(set(p.name for p in out.iterdir()), set(combined.FOLDERS.values()))

    def test_no_overwrite_or_self_certification(self):
        with TemporaryDirectory(prefix="nbv-integrated-") as tmp:
            out = Path(tmp)
            folder = out / combined.AE_FOLDER
            with self.assertRaises(ValueError):
                combined.build(GAME, "ae", root=out, verify_only=True)
            self.assertEqual(list(out.iterdir()), [])
            first = combined.build(GAME, "ae", root=out, from_packages=self.source)
            self.assertEqual(combined.build(GAME, "ae", root=out, from_packages=self.source), first)
            icon = f"mod/{base.MOD}/gfx/interface/nbv/overview.dds"
            manifest = folder / "manifest.json"
            original_icon = (folder / icon).read_bytes()
            original_manifest = manifest.read_bytes()
            forged = json.loads(original_manifest)
            (folder / icon).write_bytes(b"substitute")
            forged["sha256"][icon] = target.digest(folder / icon)
            manifest.write_text(json.dumps(forged, indent=2) + "\n", encoding="ascii", newline="\n")
            for verify_only in (True, False):
                with self.assertRaisesRegex(ValueError, "Incomplete, mixed or changed"):
                    combined.build(GAME, "ae", root=out, verify_only=verify_only,
                                   from_packages=None if verify_only else self.source)
                self.assertEqual((folder / icon).read_bytes(), b"substitute")
            with self.assertRaisesRegex(ValueError, "Incomplete, mixed or changed"):
                combined.build(GAME, "ae", root=out / "recovery", from_packages=out)
            self.assertFalse((out / "recovery").exists())
            (folder / icon).write_bytes(original_icon)
            manifest.write_bytes(original_manifest)
            unexpected = folder / "old-layout"
            unexpected.mkdir()
            with self.assertRaisesRegex(ValueError, "Unexpected folder"):
                combined.build(GAME, "ae", root=out, verify_only=True)
            self.assertTrue(unexpected.is_dir())
            unexpected.rmdir()
            (folder / ae.RULE_FILE).write_bytes(b"substitute")
            with self.assertRaisesRegex(ValueError, "Unexpected input"):
                combined.build(GAME, "ae", root=out, verify_only=True)
            with self.assertRaisesRegex(ValueError, "Unexpected input"):
                combined.build(GAME, "ae", root=out / "recovery", from_packages=out)
            self.assertFalse((out / "recovery").exists())
