"""Re-run M1–M5 assertions without an installed copy of the game."""
import json
import unittest
from zipfile import ZipFile

from build_bar import make_payload
from check_mirror import DIST, EVIDENCE, SHOTS, digest, expected_pins, validate


class MirrorReplay(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sessions = json.loads((EVIDENCE / "mirror-sessions.json").read_bytes())
        cls.pins = expected_pins()

    def test_runs_and_cleanup(self):
        env = json.loads((EVIDENCE / "environment-mirror.json").read_bytes())
        self.assertFalse(env["changed"])
        self.assertTrue(all(env[key] for key in ("launcher_equal", "copy_launcher_equal", "playset_equal", "exe_equal")))
        self.assertEqual(len(self.sessions), len(SHOTS))
        self.assertEqual(len(set(row["marker"] for row in self.sessions)), len(SHOTS))
        for n, row, proc in zip(SHOTS, self.sessions, env["test_results"], strict=True):
            self.assertEqual(row["name"], f"probe-m{n}")
            self.assertEqual((row["name"], row["pid"]), (proc["name"], proc["pid"]))
            self.assertTrue(all(proc[key] for key in ("absent", "completed", "restored", "unchanged", "stopped")))
            validate(n, row["log"], row["diagnostics"], self.pins)
            self.assertEqual(set(row["screenshots"]), {f"m{n}-{name}.jpg" for name in SHOTS[n]})
            for name, signature in row["screenshots"].items():
                self.assertEqual(digest(EVIDENCE / name), signature)

    def test_new_package_matches_test_and_rebuild(self):
        package = DIST / "NBV-Native-Bar-0.6.0.zip"
        report = json.loads((EVIDENCE / "build-bar.json").read_bytes())
        self.assertEqual(digest(package), self.sessions[-1]["zip_sha256"])
        self.assertEqual(digest(package), report["zip_sha256"])
        self.assertEqual(package.stat().st_size, report["zip_bytes"])
        _, files = make_payload()
        with ZipFile(package) as z:
            self.assertEqual(len(z.infolist()), self.sessions[-1]["files"])
            self.assertEqual(sum(i.file_size for i in z.infolist()), report["unpacked_bytes"])
            self.assertEqual({p: z.read(p) for p in z.namelist()}, files)
            self.assertFalse(any(p.startswith("common/operations/") for p in z.namelist()))
        for row in self.sessions[:3]:
            self.assertEqual(row["zip_sha256"], digest(DIST / "NBV-Native-Science-0.5.0.zip"))

    def test_reject_early_capture_lost_pin_or_diagnostic(self):
        row = self.sessions[-1]
        lines = row["log"]
        wrong = lines.copy()
        wrong[-1] = "NBB_VALUE stale 230 -0.28500 -0.28500"
        with self.assertRaises(ValueError):
            validate(5, wrong, row["diagnostics"], self.pins)
        with self.assertRaises(ValueError):
            validate(5, [s for s in lines if s != "NBB_PIN 230"], row["diagnostics"], self.pins)
        with self.assertRaises(ValueError):
            validate(5, lines, self.sessions[2]["diagnostics"], self.pins)
        with self.assertRaises(ValueError):
            validate(3, self.sessions[2]["log"][:-1], self.sessions[2]["diagnostics"], self.pins)


if __name__ == "__main__":
    unittest.main()
