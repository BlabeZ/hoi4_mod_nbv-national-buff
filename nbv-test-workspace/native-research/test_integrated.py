"""Offline tests for the integrated topbar packages. No executable is launched."""
from contextlib import redirect_stderr, redirect_stdout
from hashlib import sha256
from io import StringIO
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
HAS_RUNTIME = (base.OUTPUT / ae.FOLDER / "manifest.json").is_file()
HAS_RELEASE = (base.OUTPUT / combined.AE_FOLDER / "manifest.json").is_file()


class InputSafety(unittest.TestCase):
    def test_cli_builds_only_ae_and_verifies_one_archive_at_a_time(self):
        for args, edition, read_only, source in (
            ([], "ae", False, None),
            (["--from-packages", "archive"], "ae", False, Path("archive")),
            (["--verify"], "ae", True, None),
            (["--verify-stats"], "stats", True, None),
        ):
            with self.subTest(args=args), patch.object(combined, "build", return_value={}) as build:
                with redirect_stdout(StringIO()) as out:
                    combined.main(["game", *args])
                build.assert_called_once_with(Path("game"), edition, verify_only=read_only, from_packages=source)
                self.assertEqual(json.loads(out.getvalue()), {edition: {}})
        with patch.object(combined, "build") as build, redirect_stderr(StringIO()):
            for args in (["--edition", "both"], ["--edition", "stats"],
                         ["--verify-stats", "--from-packages", "archive"]):
                with self.subTest(args=args), self.assertRaises(SystemExit) as error:
                    combined.main(["game", *args])
                self.assertEqual(error.exception.code, 2)
            build.assert_not_called()

    def test_statistics_generation_rejected_before_any_input_or_output(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            for source in (None, root / "archive"):
                with self.assertRaisesRegex(ValueError, "read-only"):
                    combined.build(root / "missing-game", "stats", root=root / "out", from_packages=source)
            with self.assertRaisesRegex(ValueError, "read-only"):
                base.build(root / "missing-game", root / "out")
            with self.assertRaisesRegex(ValueError, "read-only"):
                base.stage_build(root, "renamed", b"", base.file_plan({}, target.RETAIL, base.PROGRAM), None)
            with patch.object(base, "verify", return_value={}) as verify, redirect_stdout(StringIO()):
                base.main(["--verify"])
                verify.assert_called_once_with(base.OUTPUT / base.FOLDER)
                with redirect_stderr(StringIO()), self.assertRaises(SystemExit):
                    base.main(["--source", "game"])
            self.assertEqual(list(root.iterdir()), [])

    def test_ae_input_alone_is_enough_and_rechecked_before_publish(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            archive = root / "archive"
            folder = archive / combined.AE_FOLDER
            program = b"isolated text sample"
            pin = sha256(program).hexdigest()
            expected = base.file_plan({}, pin, pin)
            image = folder / combined.EXE
            image.parent.mkdir(parents=True)
            image.write_bytes(program)
            (folder / "manifest.json").write_bytes(expected[1])
            with (patch.object(base, "OUTPUT", archive), patch.object(combined, "PROGRAM", pin),
                  patch.object(combined, "plan", return_value=expected) as plan,
                  patch.object(base, "stage_build") as stage):
                combined.build(root / "game", root=root / "out", from_packages=archive)
                plan.assert_called_once_with(root / "game", rule_source=folder)
                stage.assert_called_once()
                self.assertEqual(stage.call_args.args[:4], (root / "out", combined.AE_FOLDER, program, expected))
                check_input = stage.call_args.args[4]
                check_input()
                image.write_bytes(b"changed")
                with self.assertRaisesRegex(ValueError, "Incomplete, mixed or changed"):
                    check_input()
                self.assertFalse((root / "out").exists())

    def test_unknown_edition_and_output_inside_input_are_rejected_before_writing(self):
        with TemporaryDirectory() as tmp:
            game = Path(tmp)
            with self.assertRaisesRegex(ValueError, "Unknown edition"):
                combined.build(game, "neither", root=game.parent)
            with self.assertRaisesRegex(ValueError, "outside the game"):
                combined.build(game, root=game / "game-copy")
            with patch.object(base, "OUTPUT", game):
                for name in (base.FOLDER, ae.FOLDER, *combined.FOLDERS.values()):
                    with self.assertRaisesRegex(ValueError, "outside the source"):
                        combined.build(game.parent / "readonly", root=game / name)
            with self.assertRaisesRegex(ValueError, "outside the source"):
                combined.build(game.parent / "readonly", root=game / combined.AE_FOLDER,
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
                combined.plan(game)
            self.assertEqual(bad.read_bytes(), b"edited")


@unittest.skipUnless((GAME / "hoi4_rev.txt").is_file() and (HAS_RUNTIME or HAS_RELEASE),
    "Requires the local game and an inspected AE package")
class IntegratedPackages(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Each UI build modifies only its own dictionary of immutable bytes.
        rows, payload = base.make_payload()
        cls.enterClassContext(patch.object(base, "make_payload", side_effect=lambda: (rows, payload.copy())))
        cls.source = None if HAS_RUNTIME else base.OUTPUT

    @unittest.skipUnless(HAS_RELEASE, "Needs the archived AE package")
    def test_read_only_archive_checks(self):
        with patch.object(base, "stage_build", side_effect=AssertionError("Unexpected build")):
            archive = json.loads((base.HERE / "evidence/current-0.8.9.json").read_bytes())
            for edition, (name, _) in combined.ARCHIVE.items():
                if edition == "stats" and not (base.OUTPUT / name).is_dir():
                    continue
                with self.subTest(edition=edition):
                    report = combined.verify_archive(base.OUTPUT, edition)
                    for key, value in report.items():
                        self.assertEqual(value, archive["packages"][edition][key])

    @unittest.skipUnless(HAS_RELEASE, "Needs the archived AE package")
    def test_complete_archive_without_runtime_folders(self):
        archive = base.OUTPUT
        with TemporaryDirectory(prefix="nbv-integrated-") as tmp:
            out = Path(tmp)
            with patch.object(base, "OUTPUT", out / "absent"):
                expected = combined.build(GAME, root=archive, verify_only=True)
                actual = combined.build(GAME, root=out, from_packages=archive)
                self.assertEqual(actual, expected)
                self.assertEqual(combined.build(GAME, root=out, verify_only=True), expected)
                self.assertEqual((out / combined.AE_FOLDER / "manifest.json").read_bytes(),
                                 (archive / combined.AE_FOLDER / "manifest.json").read_bytes())
                self.assertEqual([p.name for p in out.iterdir()], [combined.AE_FOLDER])

    def test_single_mod_selects_private_rules_and_has_no_topbar_overrides(self):
        topbar = ui.plan(GAME, "base", None)
        ui_digest = sha256(topbar.pop("manifest.json")).hexdigest()
        topbar.pop("README.txt")
        with TemporaryDirectory(prefix="nbv-integrated-") as tmp:
            out = Path(tmp)
            result = combined.build(GAME, root=out, from_packages=self.source)
            folder = out / combined.AE_FOLDER
            self.assertEqual(result["folder"], folder.name)
            self.assertEqual(result["executable"], combined.PROGRAM)
            self.assertEqual(target.digest(folder / combined.EXE), combined.PROGRAM)
            self.assertNotEqual(combined.PROGRAM, ae.PROGRAM)
            self.assertFalse((folder / "mod" / base.MOD / ae.RULE_PATH).exists())
            manifest = json.loads((folder / "manifest.json").read_bytes())
            self.assertEqual(manifest["ui_manifest_sha256"], ui_digest)
            self.assertEqual(manifest["release"], combined.RELEASE)
            self.assertEqual(manifest["runtime"], combined.RELEASE)
            self.assertEqual(manifest["layout"], "shared")
            self.assertEqual(manifest["game_version"], target.VERSION)
            self.assertEqual(manifest["steam_build"], target.BUILD)
            self.assertEqual(manifest["source_sha256"], combined.PROGRAM)
            self.assertEqual(manifest["vanilla_order"], [base.MOD])
            payload = {p.relative_to(folder).as_posix(): p.read_bytes()
                       for p in (folder / "mod").rglob("*") if p.is_file()}
            prefix = f"mod/{base.MOD}/"
            self.assertEqual(sorted(k for k in payload if k.endswith(".mod")),
                             [f"mod/{base.MOD}.mod", prefix + "descriptor.mod"])
            self.assertTrue(all(k == f"mod/{base.MOD}.mod" or k.startswith(prefix) for k in payload))
            self.assertEqual(manifest["rules_sha256"], sha256(payload[combined.RULE_FILE]).hexdigest())
            self.assertEqual(manifest["rules_source_sha256"], ae.RULES)
            self.assertEqual(manifest["rules_release"], combined.RELEASE)
            self.assertEqual(payload[prefix + combined.gate.TRIGGER_PATH], combined.gate.TRIGGER)
            self.assertEqual(payload[prefix + combined.gate.LOG_PATH], combined.gate.LOG)
            self.assertEqual(combined.gate.verify_guard(combined.verified_rules(GAME),
                                                        payload[combined.RULE_FILE]), 298)
            for name in combined.STOCK_GUI:
                self.assertNotIn(prefix + name, payload)
            for name, data in topbar.items():
                if name.endswith(".mod") or name.endswith(".gui"):
                    continue
                self.assertEqual(sha256(payload[name]).digest(), sha256(data).digest(), name)
            self.assertEqual(set(manifest["sha256"]), payload.keys() | {"README.txt", combined.EXE})
            self.assertEqual(result["files"], len(payload) + 3)
            notes = (folder / "README.txt").read_text("utf-8-sig")
            for phrase in ("右上角", "柱状图", "一次", "Steam", "Paradox", "未签名",
                           "无需切换文件", "加载齐全", "AGENTS.md"):
                self.assertIn(phrase, notes)
            with patch.object(base, "OUTPUT", out / "no-intermediate-builds"):
                self.assertEqual(result, combined.build(GAME, root=out, verify_only=True))
            self.assertEqual([p.name for p in out.iterdir()], [combined.AE_FOLDER])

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
            (folder / combined.RULE_FILE).write_bytes(b"substitute")
            with self.assertRaisesRegex(ValueError, "Unexpected input"):
                combined.build(GAME, "ae", root=out, verify_only=True)
            with self.assertRaisesRegex(ValueError, "Unexpected input"):
                combined.build(GAME, "ae", root=out / "recovery", from_packages=out)
            self.assertFalse((out / "recovery").exists())
