"""Offline signature checks. Never execute the game, launcher or Workshop inputs."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import lab

DRIVER = """
internal static class OfficialCheck
{
    public static int Main(string[] args)
    {
        if (args.Length == 5)
            return ReleaseFile.KnownAchievement(args[0], args[1], int.Parse(args[2]), args[3], args[4]) ? 0 : 1;
        if (args.Length != 2) return 2;
        return OfficialFile.Trusted(args[0], args[1] == "launcher") ? 0 : 1;
    }
}
"""


class OfficialFiles(unittest.TestCase):
    local = None

    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir=HERE, prefix="nbv signature 测试 ")
        self.root = Path(temp.name).resolve()
        self.addCleanup(lambda: self.assertFalse(self.root.exists()))
        self.addCleanup(temp.cleanup)
        self.assertEqual(self.root.parent, HERE)
        self.assertFalse(self.root.is_junction())
        self.checker = self.root / "OfficialCheck.exe"
        driver = self.root / "OfficialCheck.cs"
        driver.write_text(DRIVER, "ascii")
        lab.compile_cs(self.checker, driver, HERE / "OfficialFile.cs", HERE / "ReleaseFile.cs")

    def verify(self, path, launcher, trusted):
        result = subprocess.run([self.checker, path, "launcher" if launcher else "game"],
                                cwd=self.root, timeout=15)
        self.assertEqual(result.returncode, 0 if trusted else 1, (path.name, launcher, trusted))

    def test_real_first_install_exception_requires_the_entire_reviewed_identity(self):
        # The live build should never accept a test-only identity or let the
        # package opt an arbitrary third-party input into this exception.
        t = lab.target
        fields = [lab.image.ORIGINAL, t.VERSION, str(t.BUILD), t.REVISION, t.RETAIL]
        unknown = [lab.digest(b"fixture achievement"), "2.0.0.0", str(t.BUILD + 1), "0" * 40, "0" * 64]
        for index in range(-1, len(fields)):
            with self.subTest(field=index):
                case = fields.copy()
                if index >= 0:
                    case[index] = unknown[index]
                result = subprocess.run([self.checker, *case], cwd=self.root, timeout=15)
                self.assertEqual(result.returncode, 0 if index == -1 else 1)

    def test_unverified(self):
        for name, launcher in (("hoi4.exe", False), ("dowser.exe", True)):
            file = self.root / name
            self.verify(file, launcher, False)
            file.write_bytes(b"MZ" + bytes(2048))
            self.verify(file, launcher, False)
            file.write_bytes(lab.CSC.read_bytes())  # Another vendor, correct file name.
            self.verify(file, launcher, False)

    def test_signed_files(self):
        if not self.local:
            self.skipTest("Supply --local GAME PROFILE for the private retail reference")
        game, profile = self.local
        target = lab.target
        exe, launch = game / "hoi4.exe", game / "dowser.exe"
        settings, playset = game / "launcher-settings.json", profile / "dlc_load.json"
        before = {p: p.read_bytes() for p in (settings, playset)}
        self.assertEqual(json.loads(before[settings])["gameDataPath"], target.DAILY_PATH)
        self.assertEqual(json.loads(before[settings])["rawVersion"], target.VERSION)
        self.assertEqual((game / "hoi4_rev.txt").read_text().strip(), target.REVISION)
        self.assertEqual(json.loads(before[playset])["disabled_dlcs"], [])
        inputs = {p: target.digest(p) for p in (exe, launch)}

        def unchanged():
            for p, data in before.items():
                self.assertTrue(p.read_bytes() == data, p.name)
            for p, expected in inputs.items():
                self.assertEqual(target.digest(p), expected)

        self.addCleanup(unchanged)
        self.verify(launch, True, True)
        source = exe.read_bytes()
        if lab.digest(source) == target.RETAIL:
            self.verify(exe, False, True)
        else:
            self.assertEqual(lab.digest(source), lab.image.ORIGINAL)
            self.verify(exe, False, False)
            builds = [lab.stats.OUTPUT / name / lab.integrated.EXE
                      for name in (lab.integrated.FOLDERS["stats"], lab.integrated.LEGACY_AE)]
            source = lab.original_for_replay(source, *(p.read_bytes() for p in builds))
        self.assertEqual(lab.digest(source), target.RETAIL)
        copied = self.root / "hoi4.exe"
        copied.write_bytes(source)
        self.assertEqual(target.digest(copied), target.RETAIL)
        self.verify(copied, False, True)
        self.verify(copied, True, False)
        with copied.open("r+b") as stream:
            stream.seek(4096)
            stream.write(bytes([source[4096] ^ 1]))
        self.verify(copied, False, False)
        # Even on a valid publisher match, the two roles must be distinct.
        copied.write_bytes(launch.read_bytes())
        self.verify(copied, False, False)
        fake_launcher = self.root / "dowser.exe"
        fake_launcher.write_bytes(source)
        self.verify(fake_launcher, True, False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--local", type=Path, nargs=2, metavar=("GAME", "PROFILE"))
    args = parser.parse_args()
    if args.local:
        OfficialFiles.local = tuple(p.resolve(strict=True) for p in args.local)
    unittest.main(argv=[sys.argv[0]], verbosity=2)
