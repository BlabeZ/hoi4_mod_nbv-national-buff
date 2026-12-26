"""Exercise the packaged installer on a disposable regular file, never on its input."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import tempfile
from zipfile import ZipFile

from live_image import ORIGINAL, DERIVED, derive, assemble, require, sha256
from package_live import SETUP, build_installer, player_files


def verify_installer(archive, source, scratch):
    # Neither the package nor the game path is used as the installation destination.
    original = source.read_bytes()
    require(sha256(original).hexdigest() == ORIGINAL, "Unexpected input")
    component = assemble()
    derived = derive(original, component)
    with ZipFile(archive) as z:
        setup = z.read(SETUP)
        require(setup == build_installer(component), "Installer differs from local source build")
        expected = player_files(setup)
        require(sorted(z.namelist()) == sorted(expected), "Unexpected package files")
        for name, data in expected.items():
            require(z.read(name) == data, f"Package mismatch: {name}")

    checks = []
    with tempfile.TemporaryDirectory(dir=scratch, prefix="nbv-setup-check-") as tmp:
        folder = Path(tmp) / "含空格 test"
        folder.mkdir()
        installer = Path(tmp) / SETUP
        installer.write_bytes(setup)
        exe = folder / "hoi4.exe"
        backup = folder / "hoi4.exe.nbv-0.7.0.original"
        stage = folder / "hoi4.exe.nbv-0.7.0.tmp"

        def run(test, action, code, answer, target=exe):
            result = subprocess.run([str(installer), "--" + action, str(target)],
                                    capture_output=True, timeout=20, cwd=folder)
            output = (result.stdout + result.stderr).decode("ascii").strip()
            require((result.returncode, output) == (code, answer),
                    f"{test}: {result.returncode} {output}")
            checks.append(test)

        # Refuse a wrong build, stale backup, alias and pre-existing staging file.
        run("missing", "install", 3, "UNSUPPORTED_OR_BUSY")
        exe.write_bytes(b"not a game")
        run("wrong size", "install", 3, "UNSUPPORTED_OR_BUSY")
        require(exe.read_bytes() == b"not a game", "Unknown file was overwritten")
        exe.write_bytes(original)
        with exe.open("r+b") as f:
            f.write(b"XX")
        run("wrong hash", "install", 3, "UNSUPPORTED_OR_BUSY")
        require(exe.read_bytes()[:2] == b"XX", "Changed file was overwritten")
        exe.write_bytes(original)
        run("wrong name", "install", 2, "USAGE: NBV-Setup.exe --status|--install|--restore path\\hoi4.exe",
            folder / "other.exe")
        alias = folder / "other.exe"
        os.link(exe, alias)
        run("hard link", "install", 3, "UNSUPPORTED_OR_BUSY")
        alias.unlink()
        backup.write_bytes(b"other backup")
        run("backup conflict", "install", 4, "BACKUP_CONFLICT")
        require(backup.read_bytes() == b"other backup", "Existing backup changed")
        backup.unlink()
        stage.write_bytes(b"other work")
        run("stage conflict", "install", 5, "STAGE_FAILED")
        require(stage.read_bytes() == b"other work", "Existing stage changed")
        stage.unlink()
        require(exe.read_bytes() == original and not backup.exists(), "Failed install left changes")
        with exe.open("rb"):
            run("locked image", "install", 5, "INSTALL_FAILED")
        require(exe.read_bytes() == original and set(folder.iterdir()) == {exe}, "Failed rollback")
        run("initial", "status", 0, "ORIGINAL")
        run("install", "install", 0, "INSTALLED")
        require(exe.read_bytes() == derived and backup.read_bytes() == original,
                "Installed file differs from independent build or backup differs")
        run("installed", "status", 0, "INSTALLED")
        run("repeat installation", "install", 0, "INSTALLED")
        backup.unlink()
        run("missing backup", "restore", 4, "BACKUP_CONFLICT")
        backup.write_bytes(derived)
        run("wrong backup", "restore", 4, "BACKUP_CONFLICT")
        require(exe.read_bytes() == backup.read_bytes() == derived, "Bad backup was used")
        backup.write_bytes(original)
        with exe.open("r+b") as f:
            f.write(b"XX")
        run("external update", "restore", 3, "UNSUPPORTED_OR_BUSY")
        require(exe.read_bytes()[:2] == b"XX" and backup.read_bytes() == original,
                "Concurrent changes lost")
        exe.write_bytes(derived)
        with exe.open("rb"):
            run("locked restore", "restore", 5, "RESTORE_FAILED")
        require(exe.read_bytes() == derived and backup.read_bytes() == original,
                "Locked restore damaged a file")
        run("restore", "restore", 0, "RESTORED")
        run("repeat restore", "restore", 0, "ORIGINAL")
        require(exe.read_bytes() == original and set(folder.iterdir()) == {exe}, "Restore incomplete")
    require(sha256(source.read_bytes()).hexdigest() == ORIGINAL, "Read-only input changed")
    return {"checks": checks, "original": ORIGINAL, "installed": DERIVED,
            "restored_identical": True, "temporary_directory_removed": not Path(tmp).exists()}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("source", type=Path, help="read-only path to the supported hoi4.exe")
    parser.add_argument("scratch", type=Path, help="existing isolated workspace")
    args = parser.parse_args()
    print(json.dumps(verify_installer(args.archive, args.source, args.scratch), indent=2))
