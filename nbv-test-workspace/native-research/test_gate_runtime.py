"""Exercise the native selector offline and check its ABI against the pinned input."""
from hashlib import sha256
from pathlib import Path
import struct
import subprocess
from tempfile import TemporaryDirectory
import unittest

import achievement_runtime as runtime
from engine import Image
from live_image import ORIGINAL
from test_achievement_rules import ENABLED

HERE = Path(__file__).resolve().parent
SOURCE = ENABLED.parents[1] / "hoi4.exe"
PRIVATE = "common/nbv_achieves.txt"
DEFAULT = "common/achievements.txt"


class RuleSelection(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        scratch = TemporaryDirectory(prefix="nbv-rules-")
        cls.addClassCleanup(scratch.cleanup)
        cls.exe = Path(scratch.name) / "gate-fixture.exe"
        subprocess.run(["gcc.exe", "-std=c11", "-Oz", "-m64", "-Wall", "-Wextra", "-Werror",
                        f"-DNBV_RULE_BYTES={runtime.RULE_BYTES}",
                        "-o", str(cls.exe), str(HERE / "gate_fixture.c")],
                       cwd=scratch.name, check=True, timeout=60)

    def replay(self, *cases):
        # The fixture verifies open/close and array ownership, including early returns.
        run = subprocess.run([str(self.exe), *(name for name, _ in cases)], cwd=self.exe.parent,
                             capture_output=True, text=True, timeout=15)
        self.assertEqual(run.returncode, 0, run.stderr)
        lines = run.stdout.splitlines()
        self.assertEqual(len(lines), len(cases))
        for (name, expected), line in zip(cases, lines):
            with self.subTest(case=name):
                actual, status, path = line.split()
                self.assertEqual(actual, name)
                self.assertEqual(path, expected)
                self.assertEqual(int(status) == 2, expected == PRIVATE)

    def test_playset_changes_take_effect_without_persisting_selection(self):
        self.replay(("mod-off", DEFAULT), ("no-replacements", PRIVATE), ("custom", DEFAULT),
                    ("technology-expansion", PRIVATE), ("stock-override", DEFAULT),
                    ("mod-off", DEFAULT), ("no-replacements", PRIVATE))

    def test_only_matching_achievement_files_and_replace_paths_trigger_yield(self):
        self.replay(*((name, PRIVATE) for name in (
            "empty-dir", "notes-only", "directory-only", "backup-only", "replace-neighbor",
            "replace-backup")),
            *((name, DEFAULT) for name in (
                "custom", "mixed", "replace-parent", "replace-directory", "replace-file",
                "replace-normalized", "stock-empty", "stock-override", "common-override")))

    def test_unavailable_or_ambiguous_resources_keep_the_engine_path(self):
        self.replay(*((name, DEFAULT) for name in (
            "marker-missing", "private-override", "stock-missing", "stock-anchor-missing",
            "root-missing", "listing-error", "missing-table", "negative-count", "oversized-count",
            "count-limit", "missing-string", "bad-length", "name-limit")),
            *((f"{file}-{reason}", DEFAULT) for file in ("stock", "private")
              for reason in ("open-error", "size-error", "resized", "close-error")))


@unittest.skipUnless(SOURCE.is_file(), "Requires the local reviewed game input")
class EngineLayout(unittest.TestCase):
    """Read bytes only. Neither the Workshop program nor the game is launched."""
    @classmethod
    def setUpClass(cls):
        cls.im = Image(SOURCE)
        if sha256(cls.im.b).hexdigest() != ORIGINAL:
            raise AssertionError("Review engine ABI for changed source program")

    def expect(self, rva, pattern):
        data = bytes.fromhex(pattern)
        offset = self.im.offset(rva, len(data))
        self.assertEqual(self.im.b[offset:offset + len(data)], data, hex(rva))

    def relative(self, rva, pattern, target):
        self.expect(rva, pattern)
        position = rva + len(bytes.fromhex(pattern))
        distance, = struct.unpack_from("<i", self.im.b, self.im.offset(position, 4))
        self.assertEqual(position + 4 + distance, target, hex(rva))

    def test_mount_table_reader_and_writer_agree_on_stride_and_path(self):
        # The mod loader passes its path declarations to the table writer.
        self.relative(0x20E81DB, "e8", 0x256A5B0)
        self.relative(0x256A659, "48 63 05", 0x36A217C)  # count
        self.relative(0x256A660, "8b 0d", 0x36A2178)     # capacity
        self.expect(0x256A752, "48 c1 e3 06")            # stride 64
        self.relative(0x256A756, "48 03 1d", 0x36A2170)
        self.expect(0x256A773, "48 8d 4b 20")            # second Text is path
        self.relative(0x256A782, "ff 05", 0x36A217C)
        # File enumeration reads this same path string and checks its capacity.
        self.relative(0x25690A5, "4c 63 35", 0x36A217C)
        self.relative(0x25690BA, "4c 8b 25", 0x36A2170)
        self.expect(0x25690C1, "49 83 c4 20")
        self.expect(0x25690E0, "4d 8b 44 24 10 49 8b cc 49 83 7c 24 18 0f 76 04 49 8b 0c 24")
        self.expect(0x25691B8, "49 83 c4 40 49 83 ee 01")

    def test_virtual_filesystem_exports_and_stable_mount_identity(self):
        im = self.im
        pe = struct.unpack_from("<I", im.b, 60)[0]
        directory = struct.unpack_from("<I", im.b, pe + 24 + 112)[0]
        count, functions, names, ordinals = struct.unpack_from("<4I", im.b, im.offset(directory) + 24)
        expected = {"getRealDir": 0x2583DF0, "enumerateFiles": 0x2583350, "freeList": 0x2583560,
                    "isDirectory": 0x2584370, "openRead": 0x2584A20, "fileLength": 0x2583500,
                    "close": 0x25829C0}
        found = {}
        for index in range(count):
            name = im.string(im.u32(names + 4 * index)).removeprefix("?PHYSFS_").split("@")[0]
            if name in expected:
                ordinal, = struct.unpack_from("<H", im.b, im.offset(ordinals + 2 * index))
                found[name] = im.u32(functions + 4 * ordinal)
        self.assertEqual(found, expected)
        # getRealDir returns the mount's stored pointer, not a new copy.
        self.relative(0x2583DF4, "e8", 0x2588770)
        self.expect(0x2583DF9, "48 85 c0 74 09 48 8b 40 08")
        # Verify the compiled selector actually targets the reviewed export addresses.
        code, _, _ = runtime.assemble()
        jumps = {runtime.START + i + 5 + struct.unpack_from("<i", code, i + 1)[0]
                 for i in range(len(code) - 4) if code[i] == 0xE9}
        self.assertEqual(set(found.values()) - jumps, set())
        self.assertEqual(code[7:10], bytes.fromhex("48 8d 15"))
        self.assertEqual(runtime.START + 14 + struct.unpack_from("<i", code, 10)[0], 0x36A2170)


if __name__ == "__main__":
    unittest.main()
