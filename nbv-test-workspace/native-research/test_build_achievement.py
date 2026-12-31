"""Build/packaging tests. No game, launcher, Steam or Workshop code is run."""
import json
from pathlib import Path
import shutil
import tempfile
import unittest

import build_achievement as ae
import build_current as base
import build_integrated as integrated
import live_image as image
from release_target import digest
from test_achievement_rules import BASE, ENABLED


class BuildSafety(unittest.TestCase):
    def test_rejects_unknown_program_rules_and_wrong_item(self):
        self.assertRaises(ValueError, ae.compose, b"wrong")
        self.assertRaises(ValueError, ae.plan, b"changed")
        self.assertRaises(ValueError, ae.build, Path("game"), Path("other"))

    def test_no_replacement_on_input_change(self):
        data = b"example"
        pin = base.sha256(data).hexdigest()
        plan = base.file_plan({"mod/sample": b"sample"}, pin, pin)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            def changed():
                raise ValueError("changed input")
            for name in ("../wrong", "wrong/path", ".", "candidate"):
                with self.assertRaises(ValueError):
                    base.stage_build(root, name, data, plan, changed)
                self.assertEqual(list(root.iterdir()), [])


@unittest.skipUnless(ENABLED.is_file() and BASE.is_file(), "Requires both local rules")
class DataLayer(unittest.TestCase):
    def test_order_never_forces_vanilla_data_from_statistics(self):
        rules = ENABLED.read_bytes()
        files, manifest, hashes = ae.plan(rules)
        metadata = json.loads(manifest)
        self.assertEqual(metadata["vanilla_order"], [ae.RULE_MOD, base.MOD])
        self.assertEqual(metadata["source_sha256"], image.ORIGINAL)
        self.assertEqual(metadata["sha256"]["game/hoi4.exe"], ae.PROGRAM)
        self.assertEqual(metadata["verification"], "external")
        self.assertEqual([k for k in hashes if k.endswith((".exe", ".dll", ".py", ".cmd"))],
                         ["game/hoi4.exe"])
        for name in metadata["vanilla_order"]:
            descriptor = files[f"mod/{name}/descriptor.mod"]
            self.assertNotIn(b"remote_file_id", descriptor)
            self.assertNotIn(b"replace_path", descriptor)
            self.assertEqual(files[f"mod/{name}.mod"], descriptor + f'path="mod/{name}"\n'.encode())
        originals = base.player_files()
        self.assertEqual({k:v for k,v in files.items() if k in originals and k.startswith("mod/")},
                         {k:v for k,v in originals.items() if k.startswith("mod/")})
        self.assertEqual(set(files)-set(originals), {f"mod/{ae.RULE_MOD}.mod",
                         f"mod/{ae.RULE_MOD}/descriptor.mod", ae.RULE_FILE})
        def layer(name):
            prefix = f"mod/{name}/"
            return {k[len(prefix):]: v for k, v in files.items() if k.startswith(prefix)}
        stats, vanilla = layer(base.MOD), layer(ae.RULE_MOD)
        self.assertNotIn(ae.RULE_PATH, stats)
        self.assertEqual((vanilla | stats)[ae.RULE_PATH], rules)
        overhaul = {ae.RULE_PATH: b"# intentionally empty"}
        for layers in (overhaul | stats, vanilla | overhaul | stats):
            self.assertEqual(layers[ae.RULE_PATH], overhaul[ae.RULE_PATH])

    @unittest.skipUnless(shutil.which("as.exe") and shutil.which("gcc.exe") and
                         (ENABLED.parents[1] / "hoi4.exe").is_file(),
                         "Requires the local AE image and MinGW")
    def test_exact_combination_and_tamper_detection(self):
        item = ENABLED.parents[1]
        source = (item / "hoi4.exe").read_bytes()
        self.assertRaises(ValueError, base.replacement, source)
        self.assertRaises(ValueError, ae.compose, source[:-1]+bytes([source[-1] ^ 1]))
        with tempfile.TemporaryDirectory(prefix="nbv-ae-") as tmp:
            root = Path(tmp)
            dest = root / ae.FOLDER
            report = ae.build(BASE.parents[1], item, root)
            self.assertEqual(report["rules"]["unchanged_happened"], 298)
            self.assertEqual(report["manifest"], ae.verify(dest)["manifest"])
            self.assertEqual(report, ae.build(BASE.parents[1], item, root))
            self.assertRaises(ValueError, base.verify, dest)
            binary = dest / "game/hoi4.exe"
            result = binary.read_bytes()
            start = 0
            for offset, block in image.layout_parts(*base.assemble(), extra_space=base.EXTRA_SPACE):
                self.assertEqual(result[start:offset], source[start:offset])
                start = offset + len(block)
                self.assertEqual(result[offset:start], block)
            self.assertEqual(start, len(result))
            self.assertRaises(ValueError, ae.compose, result)
            self.assertEqual(digest(item / "hoi4.exe"), image.ORIGINAL)
            for relative in (ae.RULE_FILE, "manifest.json", "game/hoi4.exe"):
                path = dest / relative
                saved = path.read_bytes()
                path.write_bytes(b"changed")
                with self.assertRaises(ValueError):
                    ae.verify(dest)
                path.write_bytes(saved)
            (dest / "extra.dll").write_bytes(b"unexpected")
            self.assertRaises(ValueError, ae.build, BASE.parents[1], item, root)
            self.assertEqual((dest/"extra.dll").read_bytes(), b"unexpected")

    @unittest.skipUnless(shutil.which("as.exe") and shutil.which("gcc.exe") and
                         any((base.OUTPUT / n).is_dir() for n in (base.FOLDER, integrated.FOLDER)),
                         "Optional comparison with an archived stats sample")
    def test_historical_statistics_blocks(self):
        normal = base.OUTPUT / base.FOLDER
        if normal.is_dir():
            base.verify(normal)
        else:
            normal = base.OUTPUT / integrated.FOLDER
            integrated.build(BASE.parents[1], "stats", verify_only=True)
        self.assertRaises(ValueError, ae.verify, normal)
        vanilla = (normal / "game/hoi4.exe").read_bytes()
        for offset, block in image.layout_parts(*base.assemble(), extra_space=base.EXTRA_SPACE):
            self.assertEqual(vanilla[offset:offset + len(block)], block)
        self.assertEqual(offset + len(block), len(vanilla))
