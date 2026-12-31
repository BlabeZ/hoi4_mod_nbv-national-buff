"""Exercise the updater, Steam relay and standalone recovery on inert, disposable fixtures.

Run serially with lab.py: both use NBVLabChild as a simulated launcher.
"""
import json
import os
from pathlib import Path
import stat
import subprocess
import tempfile
import time
import unittest

if __package__:
    from . import lab
    from .test_steam_options import config
else:
    import lab
    from test_steam_options import config


RETAIL = b"not executable - original fixture"
INSTALLED = b"not executable - managed fixture"
NEW_RETAIL = b"not executable - updated fixture"


def snapshot(path):
    return path.read_bytes(), path.stat().st_mtime_ns


@unittest.skipUnless(os.name == "nt" and lab.CSC.is_file(), "Windows .NET Framework required")
class WindowsBuild(unittest.TestCase):
    def test_independent_candidate_no_game_or_update_tools(self):
        with tempfile.TemporaryDirectory(dir=lab.HERE) as folder:
            profile = Path(folder).resolve()
            home = profile / "NBV"
            home.mkdir()
            packet = lab.build_guard.packet_for(dict(format=5, app=394360, edition="single-player-ae",
                game=lab.target.VERSION, build=lab.target.BUILD, revision=lab.target.REVISION,
                input=lab.target.RETAIL, sequence=1))
            lab.build_guard.candidate(home, packet)
            record = dict(game=str(profile / "steamapps/common/Hearts of Iron IV"),
                          config=str(profile / "userdata/123/config/localconfig.vdf"),
                          download=str(profile / "update.nbv"))
            (home / "install.json").write_text(json.dumps(record,separators=(",",":")), "utf-8")
            for name in ("Entry.exe", "NBVUpdate.exe"):
                (home / name).unlink()
            for action, paused in [("--pause", True), ("--resume", False)]:
                subprocess.run([home / "NBVRecovery.exe", action], cwd=profile,
                               capture_output=True, check=True, timeout=10)
                self.assertEqual((home / "paused").exists(), paused)


@unittest.skipUnless(os.name == "nt" and lab.CSC.is_file(), "Windows .NET Framework required")
class Rescue(unittest.TestCase):
    def setUp(self):
        plan = lab.pack("stats", 1, RETAIL, INSTALLED, [(0, INSTALLED)])
        originals = {lab.target.BUILD: RETAIL, lab.target.BUILD + 1: NEW_RETAIL}
        self.root, (self.packet,) = self.enterContext(lab.isolated(
            "stats", [plan], RETAIL, originals=originals))
        self.game = self.root / "game"
        self.local = self.root / "local"
        self.exe = self.game / "hoi4.exe"
        self.record = self.game / "recorder.json"
        self.feed = self.root / "workshop/update.nbv"
        self.entry = self.local / "Entry.exe"
        self.worker = self.local / "NBVUpdate.exe"
        self.tool = self.local / "NBVRecovery.exe"
        self.active = self.local / "last-good.nbv"
        self.backup = self.local / (lab.digest(RETAIL) + ".original")
        self.paused = self.local / "paused"
        self.config = self.root / "userdata/123/config/localconfig.vdf"
        self.remaining = '-debug "中文 路径" -new'
        self.config.write_bytes(config(f'-debug "{self.entry}" %command% "中文 路径" -new'))
        # The selected set has no NBV interface. None of these programs may
        # add it to the playset, modify a save, or remove unrelated files.
        protected = {
            self.root / "profile/dlc_load.json": b'{"enabled_mods":["mod/other.mod"],"disabled_dlcs":[]}',
            self.root / "profile/mod/other.mod": b"another mod",
            self.root / "profile/save games/ordinary.hoi4": b"save",
            self.local / "NBVUpdate.exe.old": b"not ours",
            self.game / "user-file": b"keep",
        }
        for path, data in protected.items():
            path.parent.mkdir(exist_ok=True)
            path.write_bytes(data)
            self.addCleanup(self.assert_preserved, path, snapshot(path))

    def assert_preserved(self, path, before):
        self.assertEqual(snapshot(path), before, path.name)

    def maintenance(self, action, expected, *, reject=False):
        proc = subprocess.run([self.tool, action], cwd=self.root, capture_output=True, timeout=10)
        self.assertEqual(proc.returncode, 2 if reject else 0, (action, proc.stdout, proc.stderr))
        if expected:
            self.assertEqual((proc.stdout + proc.stderr).strip(), expected.encode("ascii"))
        self.assertFalse(self.record.exists(), action)

    def install(self):
        lab.run(self.root, "updated", args=["--repair-only"], result=lab.digest(INSTALLED))
        self.assertEqual(self.backup.read_bytes(), RETAIL)
        self.assertEqual(self.active.read_bytes(), self.packet)

    def continue_original(self, source=RETAIL):
        before = snapshot(self.exe)
        elapsed = lab.run(self.root, "continued-original", choice="continue", result=lab.digest(source))
        self.assert_preserved(self.exe, before)
        return elapsed

    def test_missing_incomplete_and_invalid_packages_allow_exit_or_play(self):
        self.feed.unlink()
        for packet in (None, b"", self.packet[:80], self.packet[:-1] + b"!"):
            with self.subTest(length=None if packet is None else len(packet)):
                if packet is not None:
                    self.feed.write_bytes(packet)
                before = snapshot(self.exe)
                lab.run(self.root, "cancelled", choice="exit", result=lab.digest(RETAIL))
                self.continue_original()
                self.assert_preserved(self.exe, before)
                self.assertFalse(self.backup.exists() or self.active.exists() or self.paused.exists())

    def test_read_only_update_lock_allows_verified_original(self):
        guard = self.local / "guard.lock"
        guard.touch()
        guard.chmod(stat.S_IREAD)
        try:
            self.continue_original()
            self.assertFalse(self.backup.exists() or self.active.exists())
        finally:
            guard.chmod(stat.S_IWRITE)

    def test_worker_missing_replaced_crashed_or_hung(self):
        for event in ("simulate-crash", "simulate-hang"):
            with self.subTest(event=event):
                flag = self.local / event
                flag.touch()
                try:
                    # LAB's hung worker sleeps 12 seconds without a watchdog.
                    self.assertLess(self.continue_original(), 9000)
                finally:
                    flag.unlink()
        self.worker.unlink()
        self.continue_original()
        self.worker.write_bytes(b"replacement")
        self.continue_original()
        self.assertEqual(self.worker.read_bytes(), b"replacement")
        self.assertFalse(self.active.exists())

    def test_bad_pause_marker_or_receipt_does_not_block_or_patch_original(self):
        for path, data in ((self.paused, b"\x00"), (self.active, b"corrupt")):
            with self.subTest(file=path.name):
                path.write_bytes(data)
                self.continue_original()
                self.assertEqual(path.read_bytes(), data)
                self.assertFalse(self.backup.exists())
                path.unlink()

    def test_pause_is_separate_from_restore_and_resume(self):
        self.install()
        before = snapshot(self.exe)
        for _ in range(2):
            self.maintenance("--pause", "paused")
        self.feed.unlink()
        lab.run(self.root, "paused-installed", result=lab.digest(INSTALLED))
        lab.run(self.root, "auto-disabled", args=["--repair-only"], reject=True)
        self.assert_preserved(self.exe, before)
        self.maintenance("--restore", "restored")
        self.maintenance("--restore", "already-original")
        self.feed.write_bytes(self.packet)
        lab.run(self.root, "paused-original", result=lab.digest(RETAIL))
        for _ in range(2):
            self.maintenance("--resume", "resumed")
        lab.run(self.root, "updated", result=lab.digest(INSTALLED))

    def test_restore_and_continue_requires_consent_then_stays_paused(self):
        self.install()
        self.feed.unlink()
        before = snapshot(self.exe)
        lab.run(self.root, "cancelled", choice="exit", result=lab.digest(INSTALLED))
        self.assert_preserved(self.exe, before)
        self.assertFalse(self.paused.exists())
        lab.run(self.root, "continued-original", choice="restore", result=lab.digest(RETAIL))
        self.feed.write_bytes(self.packet)
        lab.run(self.root, "paused-original", result=lab.digest(RETAIL))

    def test_commit_failure_rolls_back_then_forwards_once(self):
        self.install()
        self.exe.write_bytes(RETAIL)  # Steam restored the official input.
        before = snapshot(self.active)
        with self.active.open("rb"):  # Refuse the receipt commit after the EXE swap.
            lab.run(self.root, "continued-original", choice="continue", result=lab.digest(RETAIL))
        self.assert_preserved(self.active, before)
        for path in (self.game / "nbv.prior", self.game / "nbv.pending", self.local / "receipt.pending"):
            self.assertFalse(path.exists(), path)
        self.assertFalse(list(self.root.rglob("nbv-*.prior")))

    def test_receipt_change_during_replace_preserves_writer_and_rolls_back_exe(self):
        self.install()
        self.exe.write_bytes(RETAIL)
        race = self.local / "simulate-receipt-change"
        race.write_bytes(b"receipt written by another process")
        before = snapshot(race)
        lab.run(self.root, "commit-failed-rolled-back", args=["--repair-only"],
                reject=True, rolled_back=True)
        self.assert_preserved(self.active, before)
        self.assertEqual(self.exe.read_bytes(), RETAIL)
        self.assertFalse(list(self.root.rglob("nbv-*.prior")))
        self.assertFalse((self.local / "receipt.pending").exists())
        self.continue_original()

    def test_interrupted_capture_preserves_displaced_file(self):
        for folder in (self.local, self.game):
            with self.subTest(folder=folder.name):
                path = folder / ("nbv-" + "a"*32 + ".prior")
                path.write_bytes(b"interrupted replace")
                before = snapshot(path)
                lab.run(self.root, "recovery-needed", args=["--repair-only"], reject=True)
                if folder == self.local:
                    self.continue_original()
                else:
                    lab.run(self.root, "recovery-needed", choice="continue", reject=True)
                self.assert_preserved(path, before)
                path.unlink()

    def test_pending_steam_update_blocks_writes_but_not_verified_retail(self):
        self.install()
        manifest = self.root / "appmanifest_394360.acf"
        manifest.write_text(manifest.read_text().replace('"TargetBuildID" "0"',
                            f'"TargetBuildID" "{lab.target.BUILD + 1}"'))
        # Never restore a backup onto a build in transition or run the old mod.
        before = snapshot(self.exe)
        lab.run(self.root, "wrong-or-pending-build", args=["--repair-only"], reject=True)
        lab.run(self.root, "wrong-or-pending-build", choice="continue", reject=True)
        self.assert_preserved(self.exe, before)
        self.exe.write_bytes(RETAIL)
        self.continue_original()
        self.assertEqual(self.active.read_bytes(), self.packet)
        self.assertEqual(self.backup.read_bytes(), RETAIL)
        manifest.write_text(manifest.read_text().replace('"appid" "394360"', '"appid" "1"'))
        lab.run(self.root, "wrong-or-pending-build", choice="continue", reject=True)

    def test_new_build_never_gets_previous_backup(self):
        self.install()
        manifest = self.root / "appmanifest_394360.acf"
        build = lab.target.BUILD
        manifest.write_text(manifest.read_text().replace(str(build), str(build + 1)))
        old = snapshot(self.exe)
        self.maintenance("--restore", "wrong-or-pending-build", reject=True)
        self.assert_preserved(self.exe, old)
        self.maintenance("--resume", "resumed")
        self.exe.write_bytes(NEW_RETAIL)
        self.continue_original(NEW_RETAIL)
        updated = snapshot(self.exe)
        self.maintenance("--restore", "already-original")
        lab.run(self.root, "paused-original", result=lab.digest(NEW_RETAIL))
        self.assert_preserved(self.exe, updated)
        self.assertEqual(self.backup.read_bytes(), RETAIL)

    def test_bad_backup_and_unrelated_image_are_never_installed(self):
        self.install()
        self.feed.unlink()
        before = snapshot(self.exe)
        self.backup.write_bytes(b"bad backup")
        lab.run(self.root, "backup-mismatch", choice="restore", reject=True)
        self.assertTrue(self.paused.exists())
        self.backup.unlink()
        self.maintenance("--restore", "backup-missing", reject=True)
        self.assert_preserved(self.exe, before)
        self.backup.write_bytes(RETAIL)
        self.exe.write_bytes(b"foreign file")
        self.maintenance("--resume", "resumed")
        lab.run(self.root, "unverified-program", choice="continue", reject=True)
        self.maintenance("--restore", "not-managed", reject=True)
        self.assertEqual(self.exe.read_bytes(), b"foreign file")

    def test_interrupted_staging_keeps_evidence_and_allows_only_verified_retail(self):
        files = [self.game / "nbv.pending", self.local / "receipt.pending"]
        for path in files:
            path.write_bytes(b"pre-swap debris")
        self.continue_original()
        self.maintenance("--restore", "recovery-needed", reject=True)
        self.maintenance("--pause", "paused")
        lab.run(self.root, "paused-original", result=lab.digest(RETAIL))
        self.exe.write_bytes(b"foreign program")
        lab.run(self.root, "paused-file-mismatch", choice="continue", reject=True)
        for path in files:
            self.assertEqual(path.read_bytes(), b"pre-swap debris")

    def test_unfinished_swap_and_changed_launcher_block_forwarding(self):
        prior = self.game / "nbv.prior"
        prior.write_bytes(b"pending recovery")
        lab.run(self.root, "recovery-needed", choice="continue", reject=True)
        self.maintenance("--restore", "recovery-needed", reject=True)
        self.assertEqual(prior.read_bytes(), b"pending recovery")
        prior.unlink()
        (self.game / "dowser.exe").write_bytes(b"foreign launcher")
        lab.run(self.root, "untrusted-launcher", choice="continue", reject=True)
        self.assertEqual(self.exe.read_bytes(), RETAIL)

    def test_detach_without_entry_worker_or_feed_even_while_locked(self):
        self.install()
        for path in (self.entry, self.worker, self.feed, self.game / "dowser.exe"):
            path.unlink()
        with (self.local / "guard.lock").open("rb"):
            self.maintenance("--restore", None, reject=True)
            self.maintenance("--detach", "detached")
            self.assertEqual(self.config.read_bytes(), config(self.remaining))
            self.assertEqual(self.exe.read_bytes(), INSTALLED)
        self.maintenance("--restore", "restored")
        self.assertEqual(self.exe.read_bytes(), RETAIL)

    def test_uninstall_detaches_first_and_removes_only_owned_tools(self):
        self.install()
        self.feed.unlink()
        running = self.root / "steam.running"
        running.touch()
        before = snapshot(self.config)
        self.maintenance("--uninstall", "steam-running", reject=True)
        self.assert_preserved(self.config, before)
        self.assertEqual(self.exe.read_bytes(), INSTALLED)
        running.unlink()
        for _ in range(2):
            self.maintenance("--uninstall", "uninstalled")
            self.assertEqual(self.config.read_bytes(), config(self.remaining))
            self.assertEqual(self.exe.read_bytes(), RETAIL)
            self.assertFalse(self.entry.exists() or self.worker.exists())
            self.assertTrue(self.tool.exists() and self.paused.exists())
            self.assertEqual(self.backup.read_bytes(), RETAIL)

    def test_uninstall_preserves_changed_tool_after_detach(self):
        self.install()
        self.worker.write_bytes(b"another install")
        self.maintenance("--uninstall", "changed-tool", reject=True)
        self.assertEqual(self.config.read_bytes(), config(self.remaining))
        self.assertEqual(self.worker.read_bytes(), b"another install")
        self.assertTrue(self.tool.exists() and self.backup.exists())

    def test_second_click_cannot_open_a_second_launcher(self):
        self.feed.unlink()
        hold = self.game / "hold-recorder"
        hold.touch()
        command = [self.entry, self.game / "dowser.exe", *lab.ARGS]
        try:
            env = dict(os.environ, NBV_FIXTURE_CHOICE="continue")
            first = subprocess.run(command, env=env, cwd=self.root, timeout=5,
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            self.assertEqual(first.returncode, 0)
            end = time.monotonic() + 3
            while not self.record.exists() and time.monotonic() < end:
                time.sleep(0.025)
            original = snapshot(self.record)
            self.assertEqual(json.loads(original[0])["digest"], lab.digest(RETAIL))
            second = subprocess.run(command, env=env, cwd=self.root, capture_output=True, timeout=4)
            self.assertEqual((second.returncode, second.stderr.strip()), (2, b"busy"))
            self.assert_preserved(self.record, original)
        finally:
            hold.unlink()
            # lab.isolated waits on the recorded PID before removing this fixture.


if __name__ == "__main__":
    unittest.main()
