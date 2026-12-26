"""Capture 360 complete GER day intervals from a fresh, isolated 1936 campaign.

Keep the game paused until READY. Only new NBV_CLOCK_DAY lines are sampled.
The sole output file is a new timing.csv next to the isolated profile.
"""
import argparse
import csv
import ctypes as ct
import json
import os
from pathlib import Path, PureWindowsPath
import re
import stat
import sys
import time

from bench_game import FIELDS, MONTHS, summarize

DATES = tuple(f"1936.{m:02d}.{d:02d}.24" for m, size in enumerate(MONTHS, 1)
              for d in range(1, size + 1))[:361]
LINE = re.compile(rb"\[((?:[01]\d|2[0-3]):[0-5]\d:[0-5]\d)\]\[(1936\.\d\d\.\d\d\.24)\]:"
                  rb"\s*NBV_CLOCK_DAY\s*")
DWORD = ct.c_uint32


class MemoryCounters(ct.Structure):
    # PROCESS_MEMORY_COUNTERS_EX. Peak and quota fields precede PrivateUsage.
    _fields_ = [("cb", DWORD), ("faults", DWORD), ("peak", ct.c_size_t), ("ws", ct.c_size_t),
                ("quota_and_pagefile", ct.c_size_t * 6), ("private", ct.c_size_t)]


class Game:
    """Use one process handle for its lifetime. No VM access or write permissions."""
    def __init__(self, pid):
        if not 0 < pid < 2**32:
            raise ValueError("Invalid PID")
        api = ct.WinDLL("kernel32", use_last_error=True)
        handle = ct.c_void_p
        pointer = ct.POINTER

        def bind(name, result, *args):
            fn = getattr(api, name)
            fn.argtypes, fn.restype = args, result
            return fn

        acquire = bind("OpenProcess", handle, DWORD, ct.c_int, DWORD)
        self.close = bind("CloseHandle", ct.c_int, handle)
        self.wait = bind("WaitForSingleObject", DWORD, handle, DWORD)
        self.times = bind("GetProcessTimes", ct.c_int, handle, *([pointer(ct.c_uint64)] * 4))
        self.memory = bind("K32GetProcessMemoryInfo", ct.c_int, handle, pointer(MemoryCounters), DWORD)
        image = bind("QueryFullProcessImageNameW", ct.c_int, handle, DWORD, ct.c_wchar_p, pointer(DWORD))
        # SYNCHRONIZE | PROCESS_QUERY_LIMITED_INFORMATION
        self.handle = acquire(0x100000 | 0x1000, 0, pid)
        if not self.handle:
            raise ct.WinError(ct.get_last_error())
        try:
            path = ct.create_unicode_buffer(32768)
            length = DWORD(len(path))
            if not image(self.handle, 0, path, ct.byref(length)):
                raise ct.WinError(ct.get_last_error())
            if PureWindowsPath(path.value).name.casefold() != "hoi4.exe":
                raise ValueError("PID does not identify hoi4.exe")
            self.alive(0)
        except BaseException:
            self.close(self.handle)
            raise

    def alive(self, milliseconds):
        result = self.wait(self.handle, milliseconds)
        if result == 0:
            raise ValueError("Game exited before capture finished")
        if result != 0x102:  # WAIT_TIMEOUT
            raise ct.WinError(ct.get_last_error())

    def counters(self):
        times = [ct.c_uint64() for _ in range(4)]
        info = MemoryCounters(cb=ct.sizeof(MemoryCounters))
        if not self.times(self.handle, *map(ct.byref, times)) or not self.memory(
                self.handle, ct.byref(info), info.cb):
            raise ct.WinError(ct.get_last_error())
        return (times[2].value + times[3].value) / 10_000_000, info.private, info.ws


def destination(log):
    if (not log.is_absolute() or ".." in log.parts or log.parts[-3:] != ("profile", "logs", "game.log")
            or not re.fullmatch(r"NBV-check-[0-9a-f]{32}", log.parents[2].name)):
        raise ValueError("Expected an absolute NBV-check-<uuid>/profile/logs/game.log path")
    for path in (*reversed(log.parents), log):
        status = path.lstat()
        if stat.S_ISLNK(status.st_mode) or getattr(status, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise ValueError("Refusing redirected test path")
    if not stat.S_ISREG(status.st_mode) or status.st_nlink != 1:
        raise ValueError("Expected an unlinked regular game.log")
    return log.parents[2] / "timing.csv"


def check_campaign(log, pid):
    """Reject a stale run or an already advancing game before allocating the CSV."""
    profile = log.parents[1]
    box = profile.parent
    run = json.loads((box / "run1.json").read_bytes())
    plan = json.loads((box / "expected.json").read_bytes())
    if (run["pid"] != pid or (box / "run2.json").exists()
            or plan["kind"] not in ("retail", "stats") or "nbv-time" not in plan["files"]):
        raise ValueError("Expected the timing playset and its first game process")
    config = (profile / "settings.txt").read_text("utf-8-sig")
    for setting, value in (("autosave", "NEVER"), ("autosave_tocloud", "no"),
                           ("pause_on_popups", "no")):
        matches = re.findall(rf'(?im)^\s*{setting}\s*=\s*"?(\w+)"?\s*$', config)
        if len(matches) != 1 or matches[0].casefold() != value.casefold():
            raise ValueError(f"Check {setting} before timing")
    if any(profile.rglob("*.hoi4")):
        raise ValueError("Unexpected saved game during benchmark")
    if b"NBV_CLOCK_DAY" in log.read_bytes():
        raise ValueError("The benchmark must start before the first daily tick")


def monitor(log, output, game, *, timeout=1800):
    log.seek(0, os.SEEK_END)
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(FIELDS)
    output.flush()
    start = time.perf_counter()
    print("READY", flush=True)
    pending, n, batched = b"", 0, 0
    while n < len(DATES):
        game.alive(20)
        if time.perf_counter() - start > timeout:
            raise ValueError(f"Timed out after {n} samples")
        chunk = log.read(65536)
        if not chunk:
            continue
        *lines, pending = (pending + chunk).split(b"\n")
        if len(pending) > 2**20:
            raise ValueError("Unterminated game.log line")
        prior = n
        for line in lines:
            if b"NBV_CLOCK_DAY" not in line:
                continue
            match = LINE.fullmatch(line)
            if not match or match[2].decode("ascii") != DATES[n]:
                raise ValueError(f"Missing, duplicate or malformed day. Expected {DATES[n]}")
            elapsed = time.perf_counter() - start
            writer.writerow((time.time_ns() // 1_000_000, elapsed, match[1].decode("ascii"),
                             DATES[n], *game.counters()))
            output.flush()
            n += 1
            if n == len(DATES):
                break
        if n > prior + 1:
            batched += n - prior - 1
    return batched


def capture(log, pid):
    path = destination(log)
    game = Game(pid)
    try:
        # Fail before READY (or creating the one-shot CSV) if counters are unavailable.
        game.counters()
        with log.open("rb", buffering=0) as source, path.open("x", encoding="ascii", newline="") as output:
            batched = monitor(source, output, game)
    finally:
        game.close(game.handle)
    if batched:
        print(f"Review {batched} coalesced log samples. Day gap estimates are affected.", file=sys.stderr)
    return dict(summarize(path.read_bytes(), os.cpu_count(), 360), coalesced=batched)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("log", type=Path)
    parser.add_argument("pid", type=int)
    args = parser.parse_args()
    try:
        destination(args.log)
        check_campaign(args.log, args.pid)
        print(json.dumps(capture(args.log, args.pid)))
    except (KeyError, OSError, ValueError) as exc:
        parser.error(str(exc))
