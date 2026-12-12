"""Installer regressions: isolated profiles only; never touch a real playset."""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest

INSTALLER = Path(__file__).resolve().parents[1] / "install-local.ps1"
SUFFIX = "（本地开发版）"


def field(text, name):
    matches = re.findall(r'^\s*' + re.escape(name) + r'\s*=\s*"([^"\r\n]*)"\s*$', text, re.M)
    assert len(matches) <= 1
    return matches[0] if matches else None


def hashes(root):
    return {str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in root.rglob("*") if p.is_file()}


@unittest.skipUnless(os.name == "nt", "Windows PowerShell installer")
class InstallerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="nbv-installer-")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.source = self.root / "source"
        self.profile = self.root / "profile"
        self.target = self.profile / "mod/nbv-national-buff"
        self.registration = self.profile / "mod/nbv_national_buff.mod"
        self.source.mkdir()
        self.registration.parent.mkdir(parents=True)
        shutil.copyfile(INSTALLER, self.source / INSTALLER.name)
        for section in ("common", "interface", "gfx", "localisation"):
            (self.source / section).mkdir()
            (self.source / section / "sample.txt").write_text("original", encoding="utf-8")
        self.descriptor = self.source / "descriptor.mod"
        self.descriptor.write_text('name="Workshop Name"\nversion="1"\nremote_file_id="123"\n', encoding="utf-8")

    def install(self, error=None, *extra):
        before = hashes(self.profile)
        result = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
                                 str(self.source / INSTALLER.name), "-UserDirectory", str(self.profile), *extra],
                                capture_output=True, timeout=30)
        output = (result.stdout + result.stderr).decode("utf-8", errors="replace")
        if error:
            self.assertNotEqual(result.returncode, 0, output)
            self.assertIn(error, output)
            self.assertEqual(before, hashes(self.profile))
        else:
            self.assertEqual(result.returncode, 0, output)

    def assert_local(self, name, registration=None, target=None):
        for path in (registration or self.registration, (target or self.target) / "descriptor.mod"):
            text = path.read_text(encoding="utf-8")
            self.assertEqual(field(text, "name"), name + SUFFIX)
            self.assertIsNone(field(text, "remote_file_id"))

    def test_workshop_identity_is_not_copied_or_modified(self):
        workshop = self.root / "workshop"
        workshop.mkdir()
        (workshop / "descriptor.mod").write_bytes(self.descriptor.read_bytes())
        other = self.profile / "mod/ugc_123.mod"
        other.write_text(self.descriptor.read_text() + f'path="{workshop.as_posix()}"\n', encoding="utf-8")
        before_source, before_workshop, before_other = hashes(self.source), hashes(workshop), other.read_bytes()
        self.install()
        self.assert_local("Workshop Name")
        self.assertEqual(before_source, hashes(self.source))
        self.assertEqual(before_workshop, hashes(workshop))
        self.assertEqual(before_other, other.read_bytes())
        self.descriptor.write_text(self.descriptor.read_text().replace('"123"', '"456"'), encoding="utf-8")
        self.install()
        self.assert_local("Workshop Name")

    def test_legacy_migration_renamed_update_and_custom_name(self):
        (self.source / "cover.png").write_bytes(b"cover")
        self.registration.write_text('name="Custom"\nremote_file_id="789"\npicture="cover.png"\n'
                                     + f'path="{self.source.as_posix()}"\n', encoding="utf-8")
        self.install()
        self.assert_local("Custom")
        renamed = self.target.parent / "Renamed"
        renamed_registration = self.registration.parent / "Renamed.mod"
        self.target.rename(renamed)
        self.registration.rename(renamed_registration)
        text = renamed_registration.read_text(encoding="utf-8").replace(self.target.as_posix(), renamed.as_posix())
        text = text.replace("Custom" + SUFFIX, "Renamed") + 'remote_file_id="123"\n'
        renamed_registration.write_text(text, encoding="utf-8")
        (self.source / "common/sample.txt").unlink()
        (self.source / "common/new.txt").write_text("new")
        (renamed / "user.txt").write_text("keep")
        (self.source / "cover.png").unlink()
        self.install()
        self.assert_local("Renamed", renamed_registration, renamed)
        self.assertFalse((renamed / "common/sample.txt").exists())
        self.assertEqual((renamed / "common/new.txt").read_text(), "new")
        self.assertEqual((renamed / "user.txt").read_text(), "keep")
        self.assertEqual((renamed / "cover.png").read_bytes(), b"cover")
        self.install(None, "-DisplayName", "Named")
        self.install()
        self.assert_local("Named", renamed_registration, renamed)
        self.assertEqual(len(list(self.registration.parent.glob("*.mod"))), 1)

    def test_unmanaged_registration_is_untouched(self):
        self.registration.write_text('name="Other"\n' + f'path="{self.root.as_posix()}"\n')
        self.install("A different descriptor")

    def test_optional_playset_manifest_is_managed(self):
        relative = "tools/data/playset-source-manifest.json"
        source, installed = self.source / relative, self.target / relative
        self.install()
        self.assertFalse(installed.exists())
        source.parent.mkdir(parents=True)
        source.write_text('{"kind":"playset_source_candidate"}\n', encoding="utf-8")
        self.install()
        self.assertEqual(source.read_bytes(), installed.read_bytes())
        marker = json.loads((self.target / ".nbv-install.json").read_text(encoding="utf-8"))
        self.assertIn(relative, marker["files"])
        source.unlink()
        self.install()
        self.assertFalse(installed.exists())

    def test_unmanaged_target_is_untouched(self):
        self.target.mkdir()
        (self.target / "user.txt").write_text("keep")
        self.install("not managed by this installer")

    def test_manifest_escape_is_rejected(self):
        self.install()
        marker = self.target / ".nbv-install.json"
        data = json.loads(marker.read_text())
        data["files"].append("../../outside.txt")
        marker.write_text(json.dumps(data))
        (self.profile / "outside.txt").write_text("keep")
        self.install("Unsafe path in installation manifest")

    def test_duplicate_managed_install_is_rejected(self):
        self.install()
        other = self.target.parent / "duplicate"
        shutil.copytree(self.target, other)
        (other.parent / "duplicate.mod").write_text(
            self.registration.read_text(encoding="utf-8").replace(self.target.as_posix(), other.as_posix()), encoding="utf-8")
        self.install("Multiple NBV installations")

    def test_linked_target_is_rejected(self):
        self.install()
        outside = self.root / "outside"
        outside.mkdir()
        (outside / "sample.txt").write_text("keep")
        (self.target / "common").rename(self.target / "common-original")
        quote = lambda p: "'" + str(p).replace("'", "''") + "'"
        result = subprocess.run(["powershell", "-NoProfile", "-Command", "New-Item -ItemType Junction -Path "
                                 + quote(self.target / "common") + " -Target " + quote(outside)], capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.install("Linked files or subdirectories")
        self.assertEqual((outside / "sample.txt").read_text(), "keep")


if __name__ == "__main__":
    unittest.main()
