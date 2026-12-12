"""Exercise local overlays on synthetic bytes only."""
from codecs import BOM_UTF8
import hashlib
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import trace_repairs as repairs


class RepairTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.files, self.owners, self.payload = {}, {}, {}
        self.loc = 'localisation/test.yml'
        self.originals = {
            self.loc: b'l_simp_chinese:\n',
            repairs.TRIGGER: BOM_UTF8 + b'condition = {}',
            repairs.DEBUG: b'log = ""',
            repairs.ICONS: '\n'.join(repairs.MISSING).encode(),
        }
        audited = {}
        for rel, raw in self.originals.items():
            path = self.root / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(raw)
            key = rel.casefold()
            self.files[key] = path
            digest = hashlib.sha256(raw).hexdigest()
            self.owners[key] = dict(relative=rel, layer=1, workshop_id='123', sha256=digest)
            audited[key] = ('123', digest)
        self.owners[repairs.GENERIC] = dict(layer=1)
        mock = patch.object(repairs, 'AUDITED', audited)
        mock.start()
        self.addCleanup(mock.stop)

    def apply(self):
        return repairs.repair_overlay(self.root, self.files, self.owners, self.payload)

    def test_only_patch_copy_and_leave_existing_icon(self):
        self.files[repairs.MISSING[0]] = self.root / 'present.dds'
        self.assertEqual(len(self.apply()), 4)
        self.assertEqual(self.payload[repairs.ICONS], (repairs.MISSING[0] + '\n' + repairs.GENERIC).encode())
        self.assertEqual(self.payload[repairs.TRIGGER], b'condition = {}')
        self.assertEqual(self.payload[repairs.DEBUG], b'log = " "')
        self.assertEqual(self.payload[self.loc], BOM_UTF8 + self.originals[self.loc])
        self.assertEqual(self.apply(), [])
        for rel, raw in self.originals.items():
            self.assertEqual(self.files[rel.casefold()].read_bytes(), raw)

    def test_skip_changed_files_ambiguous_layers_and_wrong_workshop(self):
        self.owners[self.loc]['sha256'] = 'unknown'
        self.owners[repairs.TRIGGER.casefold()]['ambiguous_layer'] = True
        self.owners[repairs.DEBUG]['workshop_id'] = '999'
        self.owners[repairs.GENERIC]['layer'] = 2
        self.assertEqual(self.apply(), [])
        self.assertEqual(self.payload, {})

    def test_reject_changes_during_generation(self):
        self.files[self.loc].write_bytes(b'new')
        with self.assertRaisesRegex(ValueError, '已变化'):
            self.apply()

    def test_registration_preserves_paths_comments_and_valid_versions(self):
        good = b'name="Test"\r\npath="mod/example"\nsupported_version="1.20.*"\n# thumbnail="thumbnail.png"\n'
        raw = good + b'supported_version = "1.*.*"\r\nthumbnail="thumbnail.png"\n'
        self.assertEqual(repairs.isolated_registration(raw), good)
