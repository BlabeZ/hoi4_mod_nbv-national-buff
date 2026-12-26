"""Synthetic streams and fake Win32 calls only. Never attach to a real process."""
import csv
import io
from pathlib import Path
from tempfile import TemporaryDirectory
import stat
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, patch

import capture_days as day


def line(n):
    return f"[13:05:04][{day.DATES[n]}]: NBV_CLOCK_DAY \r\n".encode()


class Monitor(unittest.TestCase):
    def replay(self, chunks, timeout=1800):
        # Old lines before capture must never count as a measurement.
        stream = io.BytesIO(line(17))
        self.csv = io.StringIO()
        game = MagicMock()
        clock = 0
        chunks = iter(chunks)

        def tick(ms):
            nonlocal clock
            self.assertEqual(ms, 20)
            clock += 1
            data = next(chunks, None)
            if data is None:
                raise ValueError("Game exited")
            pos = stream.tell()
            stream.seek(0, 2)
            stream.write(data)
            stream.seek(pos)

        game.alive.side_effect = tick
        game.counters.side_effect = lambda: (2*clock, 3*2**20, 2*2**20)
        with patch.object(day.time, "perf_counter", lambda: clock), patch("builtins.print") as printed:
            batched = day.monitor(stream, self.csv, game, timeout=timeout)
            printed.assert_called_once_with("READY", flush=True)
        return batched

    def test_full_campaign_crosses_february_and_excludes_stale_lines(self):
        chunks = [b"other log\n" + line(0)[:-5], line(0)[-5:]] + [line(i) for i in range(1, 361)]
        self.assertEqual(self.replay(chunks), 0)
        data = self.csv.getvalue()
        full = day.summarize(data.encode(), 8, 360)["full"][1]
        self.assertEqual((full["secs"], full["cpu"], full["private"], full["ws"]), (360, 25, 3, 2))
        self.assertEqual(full["last"], "1936.12.27.24")
        self.assertEqual(list(csv.DictReader(io.StringIO(data)))[0]["clock"], "13:05:04")

    def test_bad_dates_exit_and_timeout(self):
        for data in (line(0), line(2), line(1).replace(b".24]", b".23]"), b"NBV_CLOCK_DAY\n"):
            with self.assertRaisesRegex(ValueError, "1936.01.02.24"):
                self.replay([line(0), data])
            self.assertEqual(len(self.csv.getvalue().splitlines()), 2)
        with self.assertRaisesRegex(ValueError, "exited"):
            self.replay([line(0)])
        with self.assertRaisesRegex(ValueError, "Timed out"):
            self.replay([b"", b"", b""], timeout=2)

    def test_batching_is_reported(self):
        self.assertEqual(self.replay([line(0)+line(1)] + [line(i) for i in range(2, 361)]), 1)


class Isolation(unittest.TestCase):
    def test_require_first_fresh_timing_campaign_without_saves(self):
        with TemporaryDirectory() as temp:
            box = Path(temp)
            profile = box / "profile"
            log = profile / "logs/game.log"
            log.parent.mkdir(parents=True)
            log.write_bytes(b"singleplayer\n")
            (box / "run1.json").write_text('{"pid":123}', "utf8")
            (box / "expected.json").write_text('{"kind":"stats","files":{"nbv-time":{}}}', "utf8")
            config = profile / "settings.txt"
            options = 'autosave="NEVER"\nautosave_tocloud=no\npause_on_popups=no\n'
            config.write_text(options, "utf8")
            day.check_campaign(log, 123)
            with self.assertRaisesRegex(ValueError, "timing playset"):
                day.check_campaign(log, 124)
            for invalid in (options + "autosave=YEARLY", options.replace("NEVER", "MONTHLY"),
                            options.replace("no", "yes")):
                config.write_text(invalid, "utf8")
                with self.assertRaisesRegex(ValueError, "Check"):
                    day.check_campaign(log, 123)
            config.write_text(options, "utf8")
            log.write_bytes(line(0))
            with self.assertRaisesRegex(ValueError, "daily tick"):
                day.check_campaign(log, 123)
            log.write_bytes(b"")
            (profile / "unexpected.hoi4").touch()
            with self.assertRaisesRegex(ValueError, "saved game"):
                day.check_campaign(log, 123)

    def test_only_private_log_with_no_links(self):
        root = Path(Path.cwd().anchor) / ("NBV-check-" + "a"*32)
        log = root / "profile/logs/game.log"
        info = SimpleNamespace(st_mode=stat.S_IFREG, st_nlink=1, st_file_attributes=0)
        with patch.object(Path, "lstat", return_value=info):
            self.assertEqual(day.destination(log), root/"timing.csv")
            for other in (Path("profile/logs/game.log"), root/"logs/game.log", log.with_name("system.log"),
                          root.parent/"daily/profile/logs/game.log", root/"../profile/logs/game.log"):
                self.assertRaises(ValueError, day.destination, other)
            info.st_nlink = 2
            self.assertRaises(ValueError, day.destination, log)
            info.st_nlink = 1
            info.st_file_attributes = stat.FILE_ATTRIBUTE_REPARSE_POINT
            self.assertRaises(ValueError, day.destination, log)

    def test_cannot_overwrite_and_closes_handle(self):
        source, target = MagicMock(), MagicMock()
        target.open.side_effect = FileExistsError
        with patch.object(day, "destination", return_value=target), patch.object(day, "Game") as game:
            self.assertRaises(FileExistsError, day.capture, source, 1)
            source.open.assert_called_once_with("rb", buffering=0)
            target.open.assert_called_once_with("x", encoding="ascii", newline="")
            game.return_value.close.assert_called_once_with(game.return_value.handle)
            game.return_value.counters.side_effect = PermissionError
            self.assertRaises(PermissionError, day.capture, source, 2)
            self.assertEqual(target.open.call_count, 1)

    def test_windows_identity_counters_and_exit(self):
        api = MagicMock()
        api.OpenProcess.return_value = 87
        api.WaitForSingleObject.return_value = 0x102
        name = "other.exe"

        def image(handle, flags, path, length):
            path.value = name
            return 1

        def times(handle, start, end, kernel, user):
            kernel._obj.value = 20000000
            user._obj.value = 5000000
            return 1

        def memory(handle, data, size):
            self.assertEqual(data._obj.cb, size)
            data._obj.private = 8192
            data._obj.ws = 4096
            return 1

        api.QueryFullProcessImageNameW.side_effect = image
        api.GetProcessTimes.side_effect = times
        api.K32GetProcessMemoryInfo.side_effect = memory
        with patch.object(day.ct, "WinDLL", return_value=api, create=True):
            self.assertRaises(ValueError, day.Game, -1)
            self.assertRaises(ValueError, day.Game, 123)
            api.CloseHandle.assert_called_once_with(87)
            name = r"C:\isolated\Hoi4.exe"
            game = day.Game(123)
            api.OpenProcess.assert_called_with(0x101000, 0, 123)
            self.assertEqual(game.counters(), (2.5, 8192, 4096))
            api.WaitForSingleObject.return_value = 0
            self.assertRaisesRegex(ValueError, "exited", game.alive, 20)
            api.WaitForSingleObject.assert_called_with(87, 20)


if __name__ == "__main__":
    unittest.main()
