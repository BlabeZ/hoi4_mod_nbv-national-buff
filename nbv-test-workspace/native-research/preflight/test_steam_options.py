"""Offline install and rollback of the Steam wrapper. All data is disposable."""
from pathlib import Path
import os
import subprocess
import tempfile
import unittest


HERE = Path(__file__).resolve().parent
CSC = Path(os.environ.get("WINDIR", "C:/Windows")) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
DRIVER = r"""
using System;
using System.Text;
class Test {
    static int Main(string[] args) {
        Console.OutputEncoding = new UTF8Encoding(false);
        try {
#if STEAM_OPTIONS_FIXTURE
            if (args[0].Contains("race-")) {
                SteamOptions.SimulateWriter = (file, swapped) => {
                    if (args[0].EndsWith("race-after") == swapped)
                        System.IO.File.AppendAllText(file, "// external edit");
                };
            }
#endif
            if (args[0] == "strip") Console.Write(SteamOptions.Strip(args[1], args[2]));
            else if (args[0] == "preview") Console.Write(SteamOptions.Attached(args[1], args[2]));
            else if (args[0].StartsWith("attach")) Console.Write(SteamOptions.Attach(args[1], args[2]));
            else Console.Write(SteamOptions.Detach(args[1], args[2]));
            return 0;
        } catch (Exception e) { Console.Write(e.Message); return 2; }
    }
}
"""


def encode(options):
    return options.replace("\\", "\\\\").replace('"', '\\"')


def config(options, extra=""):
    value = encode(options)
    return (
        '\ufeff"UserLocalConfigStore"\r\n{\r\n// "394360" { }\r\n'
        '"Software" { "Valve" { "steam" {\r\n'
        '"apps" {\r\n\t"394360" {\r\n\t"LaunchOptions"\t\t"' + value +
        '"\r\n' + extra + '\t"Nested" { "LaunchOptions" "untouched" } }\r\n'
        '"201" { "LaunchOptions" "%command% -debug" } }\r\n'
        '"Other" { "394360" { "LaunchOptions" "另一个" } } } } }\r\n'
        '"Misc" { "394360" { "LaunchOptions" "keep" } }\r\n}\r\n'
    ).encode("utf-8")


@unittest.skipUnless(CSC.is_file(), "Windows .NET Framework required")
class SteamRollback(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory(prefix="nbv-steam-")
        cls.addClassCleanup(temp.cleanup)
        cls.root = Path(temp.name).resolve()
        driver = cls.root / "Test.cs"
        driver.write_text(DRIVER, "ascii")
        cls.tool = cls.root / "Test.exe"
        source = HERE / "SteamOptions.cs"
        for output, options in ((cls.root / "compile-only.exe", []),
                                (cls.tool, ["/define:STEAM_OPTIONS_FIXTURE"])):
            subprocess.run([CSC, "/nologo", "/warnaserror+", "/out:" + str(output),
                            *options, source, driver], check=True, cwd=cls.root, timeout=40)
        (cls.root / "nbv-steam.fixture").touch()
        cls.file = cls.root / "userdata/123/config/localconfig.vdf"
        cls.file.parent.mkdir(parents=True)
        cls.entry = cls.root / "测试 路径" / "Entry.exe"
        cls.entry.parent.mkdir()
        cls.entry.write_bytes(b"synthetic entry - never executed")
        cls.wrapper = f'"{cls.entry}" %command%'

    def invoke(self, operation, value=None, *, reject=False):
        proc = subprocess.run([self.tool, operation, self.file if value is None else value,
                               self.entry], capture_output=True, text=True, encoding="utf-8",
                              cwd=self.root, timeout=10)
        self.assertEqual(proc.returncode, 2 if reject else 0, (proc.stdout, proc.stderr))
        return proc.stdout

    def test_preserve_original_and_later_arguments(self):
        w = self.wrapper
        for options, expected in (
            (w, ""), (w + ' -debug "中文 路径"', '-debug "中文 路径"'),
            ("-before " + w + " -after", "-before -after"),
            ('-name "two words" ' + w, '-name "two words"'),
            ('"C:\\Other\\Wrapper.exe" %command% -x', '"C:\\Other\\Wrapper.exe" %command% -x'),
            (f'"{self.entry}.old" %command%', f'"{self.entry}.old" %command%'),
            ("%command% -x", "%command% -x"), ("", ""),
        ):
            with self.subTest(options=options):
                self.assertEqual(self.invoke("strip", options), expected)

    def test_reject_ambiguous_without_changes(self):
        w = self.wrapper
        for bad in (w + " %command%", w + " " + w, w.replace(" %", " -x %"),
                    w + "suffix", '"nested ' + w + '"', str(self.entry) + " %command%",
                    w.replace("\\", "/")):
            with self.subTest(options=bad):
                before = config(bad)
                self.file.write_bytes(before)
                self.assertEqual(self.invoke("detach", reject=True), "ambiguous-steam-options")
                self.assertEqual(self.file.read_bytes(), before)

    def test_exact_path_and_idempotent_commit(self):
        remaining = r'-debug "a b" -参数 "C:\old path\\" -last "q\"x"'
        before, expected = config(self.wrapper + " " + remaining), config(remaining)
        self.file.write_bytes(before)
        prior = self.file.with_suffix(".vdf.nbv-previous.bak")
        prior.write_bytes(b"old")
        try:
            self.assertEqual(self.invoke("preview"), "True")
            self.assertEqual(self.file.read_bytes(), before)
            self.assertEqual(self.invoke("detach"), "True")
            self.assertEqual(self.file.read_bytes(), expected)
            self.assertEqual(self.invoke("preview"), "False")
            stamp = self.file.stat().st_mtime_ns
            self.assertEqual(self.invoke("detach"), "False")
            self.assertEqual(self.file.stat().st_mtime_ns, stamp)
            self.assertEqual(prior.read_bytes(), b"old")
            self.assertEqual(set(self.file.parent.iterdir()), {prior, self.file})
        finally:
            prior.unlink()

    def test_missing_app_and_conflicting_keys(self):
        data = config(self.wrapper)
        for source, reject in (
            (data.replace(b'"394360"', b'"111"'), False),
            (config(self.wrapper, '"LaunchOptions" "-x"\r\n'), True),
            (data.replace(b'"201"', b'"394360"'), True),
            (data[:data.rindex(b'}')], True),
            (b'"Other" {}', True),
        ):
            self.file.write_bytes(source)
            stamp = self.file.stat().st_mtime_ns
            result = self.invoke("detach", reject=reject)
            if not reject:
                self.assertEqual(result, "False")
            self.assertEqual(self.file.read_bytes(), source)
            self.assertEqual(self.file.stat().st_mtime_ns, stamp)

    def test_offline_guard_and_unrelated_file(self):
        before = config(self.wrapper)
        self.file.write_bytes(before)
        running = self.root / "steam.running"
        running.touch()
        try:
            self.assertEqual(self.invoke("preview"), "True")
            self.assertEqual(self.invoke("detach", reject=True), "steam-running")
            self.assertEqual(self.invoke("attach", reject=True), "steam-running")
            self.assertEqual(self.file.read_bytes(), before)
        finally:
            running.unlink()
        other = self.root / "unrelated.vdf"
        other.write_bytes(before)
        self.invoke("detach", other, reject=True)
        self.invoke("attach", other, reject=True)
        self.assertEqual(other.read_bytes(), before)

    def test_attach_round_trip_preserves_raw_arguments_and_other_accounts(self):
        other = self.root / "userdata/456/config/localconfig.vdf"
        other.parent.mkdir(parents=True)
        other.write_bytes(config("-other"))
        stamp = other.stat().st_mtime_ns
        for options in ("", "-debug", '  -name "北 京" -extra "q\\"x"  ', "\t-debug +fps 60"):
            with self.subTest(options=options):
                before = config(options)
                self.file.write_bytes(before)
                self.assertEqual(self.invoke("attach"), "True")
                after = config(self.wrapper + (" " + options if options else ""))
                self.assertEqual(self.file.read_bytes(), after)
                updated = self.file.stat().st_mtime_ns
                self.assertEqual(self.invoke("preview"), "True")
                self.assertEqual(self.invoke("attach"), "False")
                self.assertEqual(self.file.stat().st_mtime_ns, updated)
                self.assertEqual(self.invoke("detach"), "True")
                self.assertEqual(self.file.read_bytes(), before)
                self.assertEqual(other.read_bytes(), config("-other"))
                self.assertEqual(other.stat().st_mtime_ns, stamp)
                self.assertEqual(set(self.file.parent.iterdir()), {self.file})

    def test_attach_missing_field_only_in_existing_app(self):
        before = config("").replace(b'\t"LaunchOptions"\t\t""\r\n', b"")
        for blob in (before, before.replace(b"\r\n", b"\n")):
            self.file.write_bytes(blob)
            self.assertEqual(self.invoke("attach"), "True")
            self.assertEqual(self.invoke("attach"), "False")
            self.assertEqual(self.invoke("preview"), "True")
            self.assertEqual(self.invoke("detach"), "True")
            self.assertEqual(self.invoke("preview"), "False")
            self.assertEqual(self.file.read_bytes().replace(b'\t"LaunchOptions"\t\t"" \r\n', b"")
                             .replace(b'\t"LaunchOptions"\t\t"" \n', b""), blob)
        for bad in (before.replace(b'"394360"', b'"42"'), config("", '"LaunchOptions" "-dup"'),
                    before.replace(b'"201"', b'"394360"')):
            self.file.write_bytes(bad)
            self.invoke("attach", reject=True)
            self.assertEqual(self.file.read_bytes(), bad)

    def test_attach_refuses_commands_and_ambiguous_wrappers(self):
        for bad in (r'"C:\Tool\Other.exe" %command%', "%Command% -debug", r"C:\custom.bat",
                    'powershell -noexit', '-debug "broken', '--skip-launcher', '-flag -launcher-skip',
                    r'-debug "C:\other.exe"', '-debug && another', '-debug\n-next',
                    self.wrapper + ' %command%', self.wrapper + ' -debug "unclosed',
                    '-before ' + self.wrapper):
            with self.subTest(options=bad):
                before = config(bad)
                self.file.write_bytes(before)
                stamp = self.file.stat().st_mtime_ns
                self.assertEqual(self.invoke("attach", reject=True), "ambiguous-steam-options")
                self.assertEqual(self.file.read_bytes(), before)
                self.assertEqual(self.file.stat().st_mtime_ns, stamp)

    def test_missing_entry_blocks_attach_but_never_detach(self):
        self.file.write_bytes(config("-debug"))
        self.assertEqual(self.invoke("attach"), "True")
        contents = self.entry.read_bytes()
        self.entry.unlink()
        try:
            self.assertEqual(self.invoke("detach"), "True")
            self.assertEqual(self.invoke("attach", reject=True), "invalid-steam-entry")
            self.assertEqual(self.file.read_bytes(), config("-debug"))
        finally:
            self.entry.write_bytes(contents)

    def test_concurrent_edits_survive_on_either_side_of_replace(self):
        attached, detached = config(self.wrapper + " -debug"), config("-debug")
        for mode, before, after in (("detach", attached, detached), ("attach", detached, attached)):
            with self.subTest(mode=mode):
                self.file.write_bytes(before)
                self.assertEqual(self.invoke(mode + "-race-before", reject=True), "steam-config-changed")
                self.assertEqual(self.file.read_bytes(), before + b"// external edit")
                self.assertEqual(set(self.file.parent.iterdir()), {self.file})
                self.file.write_bytes(before)
                error = self.invoke(mode + "-race-after", reject=True)
                backup, = self.file.parent.glob("localconfig.vdf.nbv-*.bak")
                try:
                    self.assertEqual(error, "steam-backup-retained: " + backup.name)
                    self.assertEqual(backup.read_bytes(), before)
                    self.assertEqual(self.file.read_bytes(), after + b"// external edit")
                finally:
                    backup.unlink()


if __name__ == "__main__":
    unittest.main()
