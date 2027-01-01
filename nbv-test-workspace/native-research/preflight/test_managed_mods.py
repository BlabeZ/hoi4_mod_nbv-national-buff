"""Compile only the local mod manager. All manifests, profiles and packages are disposable."""
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest


HERE = Path(__file__).resolve().parent
CSC = Path(os.environ.get("WINDIR", "C:/Windows")) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
UI = "nbv-native"
GUI = UI + "/interface/nbv.gui"
RULES = UI + "/common/nbv_achieves.txt"
DRIVER = r"""
using System;
using System.IO;
class Test {
    static int Main(string[] args) {
        string home = args[1], package = args[2];
        try {
            switch (args[0]) {
                case "init": ManagedMods.Initialize(home, package); break;
                case "off": ManagedMods.Disable(home); break;
                case "on": ManagedMods.Enable(home, package); break;
                case "status": Console.Write(ManagedMods.Initialized(home)); break;
                case "race":
                    ManagedMods.BeforeSwitch = (old, stage) =>
                        File.AppendAllText(Path.Combine(old, "nbv-native/interface/nbv.gui"), "edit");
                    ManagedMods.Disable(home);
                    break;
                case "interrupt":
                    ManagedMods.BeforeSwitch = (old, stage) => Directory.Move(stage, stage + "-held");
                    ManagedMods.Enable(home, package);
                    break;
                default: throw new ArgumentException();
            }
            return 0;
        } catch (Exception e) { Console.Write(e.Message); return 2; }
    }
}
"""


def snapshot(root):
    return {f.relative_to(root).as_posix(): f.read_bytes() for f in root.rglob("*") if f.is_file()}


@unittest.skipUnless(os.name == "nt" and CSC.is_file(), "Windows .NET Framework required")
class ManagedMods(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory(prefix="nbv-ui-")
        cls.addClassCleanup(temp.cleanup)
        cls.root = Path(temp.name).resolve()
        driver = cls.root / "Driver.cs"
        driver.write_text(DRIVER, "ascii")
        cls.tool = cls.root / "Test.exe"
        flags = [CSC, "/nologo", "/warnaserror+", "/platform:x64", "/r:System.Web.Extensions.dll"]
        source = HERE / "ManagedMods.cs"
        subprocess.run([*flags, "/target:library", "/out:" + str(cls.root / "Mods.dll"), source],
                       check=True, cwd=cls.root, timeout=40)
        subprocess.run([*flags, "/define:MANAGED_MODS_FIXTURE", "/out:" + str(cls.tool), source, driver],
                       check=True, cwd=cls.root, timeout=40)

    def setUp(self):
        root = self.enterContext(tempfile.TemporaryDirectory(dir=self.root, prefix="独立 profile "))
        self.box = Path(root)
        self.package = self.box / "workshop/AE"
        self.home = self.box / "profile/NBV"
        self.home.mkdir(parents=True)
        self.active = self.home / "active"
        self.manifest = self.package / "manifest.json"
        self.descriptors = {UI + "/descriptor.mod": UI.encode()}
        self.files = {**self.descriptors, GUI: b"topbar", UI + "/localisation/test.yml": b"labels",
                      UI + "/interface/topbar.gui": b"bar", UI + "/interface/alerts.gui": b"alerts",
                      RULES: b"rules",
                      UI + "/common/scripted_triggers/nbv_achievements.txt": b"trigger"}
        self.publish()
        for rel in ("profile/mod/other.mod", "profile/save games/user.hoi4", "profile/dlc_load.json",
                    "game/hoi4.exe", "profile/NBV/install.json"):
            path = self.box / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"preserve")
            self.addCleanup(self.check_protected, path, path.stat().st_mtime_ns)

    def check_protected(self, path, stamp):
        self.assertEqual((path.read_bytes(), path.stat().st_mtime_ns), (b"preserve", stamp))

    def publish(self, **extra):
        hashes = {}
        for name, data in self.files.items():
            file = self.package / "mod" / name
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_bytes(data)
            hashes["mod/" + name] = sha256(data).hexdigest()
        hashes.update({"mod/nbv-native.mod": "a"*64, "game/hoi4.exe": "b"*64, **extra})
        self.manifest.write_text(json.dumps({"sha256": hashes}), encoding="utf-8")

    def call_tool(self, action, *, reject=False, home=None, package=None):
        p = subprocess.run([self.tool, action, home or self.home, package or self.package],
                           cwd=self.box, capture_output=True, timeout=20)
        self.assertEqual(p.returncode, 2 if reject else 0, (action, p.stdout, p.stderr))
        return p.stdout

    def test_one_mod_switches_interface_and_rules_together_without_package(self):
        before = snapshot(self.package)
        self.assertEqual(self.call_tool("status"), b"False")
        self.call_tool("init")
        self.assertEqual(self.call_tool("status"), b"True")
        self.assertEqual(snapshot(self.active), self.descriptors)
        self.call_tool("on")
        enabled = snapshot(self.active)
        enabled.pop(".nbv-files.json")
        self.assertEqual(enabled, self.files)
        self.assertEqual(snapshot(self.package), before)
        self.package.rename(self.box / "offline")
        self.call_tool("off")
        self.call_tool("off")
        self.assertEqual(snapshot(self.active), self.descriptors)

    def test_no_rewrites_or_accumulation_across_upgrades(self):
        self.call_tool("init")
        for i in range(3):
            self.files[GUI] = bytes([i])
            self.publish()
            self.call_tool("on")
            self.assertEqual((self.active / GUI).read_bytes(), bytes([i]))
            stamp = (self.active / GUI).stat().st_mtime_ns
            self.call_tool("on")
            self.assertEqual((self.active / GUI).stat().st_mtime_ns, stamp)
        self.call_tool("off")
        self.assertEqual({f.name for f in self.home.iterdir()}, {"active", "managed-mods", "install.json"})

    def test_partial_copy_or_interruption_cannot_enable_half_the_package(self):
        self.call_tool("init")
        (self.package / "mod" / RULES).write_bytes(b"changed")
        self.assertEqual(self.call_tool("on", reject=True), b"mod-file-mismatch")
        self.assertEqual(snapshot(self.active), self.descriptors)
        self.assertFalse(list(self.home.glob("nbv-stage-*")))
        self.publish()
        self.call_tool("interrupt", reject=True)
        self.assertEqual(snapshot(self.active), self.descriptors)

    def test_do_not_adopt_existing_trees_or_nested_packages(self):
        self.call_tool("init", package=self.home, reject=True)
        self.call_tool("init", home=self.box / "profile/mod", reject=True)
        self.active.mkdir()
        (self.active / "user.txt").write_bytes(b"keep")
        self.call_tool("init", reject=True)
        self.assertEqual(snapshot(self.active), {"user.txt": b"keep"})
        self.call_tool("off", reject=True)
        self.assertEqual(self.call_tool("status"), b"False")

    def test_descriptor_is_checked_before_first_publication(self):
        (self.package / "mod" / UI / "descriptor.mod").write_bytes(b"wrong")
        self.assertEqual(self.call_tool("init", reject=True), b"mod-file-mismatch")
        self.assertEqual({f.name for f in self.home.iterdir()}, {"install.json"})

    def test_restore_descriptors_from_local_template_after_interruption(self):
        self.call_tool("init")
        self.call_tool("on")
        (self.home / "managed-mods/notes").write_bytes(b"keep")
        self.active.rename(self.home / "interrupted")
        self.package.rename(self.box / "offline")
        self.call_tool("off")
        self.assertEqual(snapshot(self.active), self.descriptors)
        self.assertEqual((self.home / "managed-mods/notes").read_bytes(), b"keep")
        self.assertEqual((self.home / "interrupted" / GUI).read_bytes(), self.files[GUI])

    def test_invalid_manifest_paths_and_forbidden_payloads(self):
        self.call_tool("init")
        for suffix in ("../escape", "data/./x", "foo:ads", r"foo\bar", "aux", "file./x",
                       "space /x", "INTERFACE/nbv", "payload.exe"):
            with self.subTest(suffix=suffix):
                name = UI + "/" + suffix + (".gui" if suffix != "payload.exe" else "")
                self.publish(**{"mod/" + name: "d"*64})
                self.assertEqual(self.call_tool("on", reject=True),
                                 b"invalid-mod-file" if suffix == "payload.exe" else b"invalid-mod-path")
                self.assertEqual(snapshot(self.active), self.descriptors)

    def test_reject_missing_overview_layout_without_removing_working_files(self):
        self.call_tool("init")
        self.call_tool("on")
        enabled = snapshot(self.active)
        for missing in (("topbar",), ("alerts",), ("topbar", "alerts")):
            with self.subTest(missing=missing):
                self.publish()
                manifest = json.loads(self.manifest.read_bytes())
                for name in missing:
                    del manifest["sha256"][f"mod/{UI}/interface/{name}.gui"]
                self.manifest.write_text(json.dumps(manifest), encoding="utf-8")
                self.assertEqual(self.call_tool("on", reject=True), b"incomplete-managed-mods")
                self.assertEqual(snapshot(self.active), enabled)

    def test_reject_legacy_split_missing_switch_and_extra_descriptors(self):
        self.call_tool("init")
        for key in ("mod/nbv-vanilla-achievements.mod", "mod/extra/descriptor.mod",
                    "mod/nbv-native/extra/descriptor.mod"):
            self.publish(**{key: "a"*64})
            self.call_tool("on", reject=True)
            self.assertEqual(snapshot(self.active), self.descriptors)
        del self.files[UI + "/common/scripted_triggers/nbv_achievements.txt"]
        self.publish()
        self.assertEqual(self.call_tool("on", reject=True), b"incomplete-managed-mods")

    def test_never_publish_a_vanilla_override_alongside_private_rules(self):
        self.call_tool("init")
        for name in ("achievements.txt", "Achievements.txt"):
            with self.subTest(name=name):
                key = UI + "/common/" + name
                self.files[key] = b"# empty override"
                self.publish()
                self.assertEqual(self.call_tool("on", reject=True), b"incomplete-managed-mods")
                self.assertEqual(snapshot(self.active), self.descriptors)
                del self.files[key]
        del self.files[RULES]
        self.publish()
        self.assertEqual(self.call_tool("on", reject=True), b"incomplete-managed-mods")
        self.assertEqual(snapshot(self.active), self.descriptors)

    def test_reject_junctions_in_source_or_destination(self):
        import _winapi
        self.call_tool("init")
        for directory in (self.package / "mod" / UI / "interface", self.active / UI, self.home):
            with self.subTest(directory=directory):
                real = directory.with_name("external")
                directory.rename(real)
                try:
                    _winapi.CreateJunction(str(real), str(directory))
                    before = snapshot(real)
                    self.call_tool("on", reject=True)
                    self.assertEqual(snapshot(real), before)
                finally:
                    if directory.is_junction():
                        directory.rmdir()
                    real.rename(directory)
        self.assertEqual(snapshot(self.active), self.descriptors)

    def test_corrupt_local_receipt_cannot_direct_cleanup(self):
        self.call_tool("init")
        self.call_tool("on")
        (self.active / ".nbv-files.json").write_bytes(b'{"../install.json":"fake"}')
        (self.active / "notes").write_bytes(b"user")
        self.call_tool("off")
        self.assertEqual(snapshot(self.active), self.descriptors)
        kept, = self.home.glob("nbv-preserved-*")
        self.assertEqual((kept / "notes").read_bytes(), b"user")

    def test_concurrent_edit_during_detach_is_preserved(self):
        self.call_tool("init")
        self.call_tool("on")
        self.call_tool("race")
        self.assertEqual(snapshot(self.active), self.descriptors)
        kept, = self.home.glob("nbv-preserved-*")
        self.assertEqual((kept / GUI).read_bytes(), b"topbaredit")


if __name__ == "__main__":
    unittest.main()
