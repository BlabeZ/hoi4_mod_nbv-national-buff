"""Check the compact, anonymized replay and the package without a local game."""
import json
from hashlib import sha256
import unittest

from build_preview import BASE, make_payload
from check_preview import verify
from light.build_light import archive


class PreviewReplayTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ev = BASE / "evidence"
        cls.session = json.loads((cls.ev/"d7.json").read_bytes())

    def test_release_matches_exercised_build(self):
        _, files = make_payload()
        package = archive(files)
        self.assertEqual(self.session["zip_sha256"], sha256(package).hexdigest())
        self.assertEqual(self.session["zip_bytes"], len(package))
        self.assertEqual(self.session["files"], len(files))
        self.assertFalse(self.session["errors"]["probe_or_unclassified"])
        self.assertFalse(self.session["negative_control_seen"])
        self.assertEqual(self.session["distinct_rows"], 57)
        for stem, digest in self.session["screenshots"].items():
            self.assertEqual(sha256((self.ev/f"d7-{stem}.jpg").read_bytes()).hexdigest(), digest)

    def test_observed_click_sequence(self):
        record = self.session
        verify(record["lines"], record["marker"], record["name"])
        for i in (1, 2, 5, 6, 7, 8):
            with self.subTest(i=i), self.assertRaises(ValueError):
                lines = list(record["lines"])
                lines[i] = lines[0]
                verify(lines, record["marker"], record["name"])
