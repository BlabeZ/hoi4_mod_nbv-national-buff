"""Isolated fixture only. No launcher, process calls, or installed game data."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import lab_session as lab


class Control(TestCase):
    def test_campaign_requires_matching_log_and_release(self):
        plan = {"kind": "chinese"}
        report = dict(plan, ui=lab.topbar.RELEASE, game_hash="fresh", session=True)
        outcome = {"release": lab.topbar.RELEASE, "hash": "fresh", "marker": "private",
                   "sample": {"large": True}, "registry": {"rows": 528}}
        with patch("audit_campaign.inspect", return_value=outcome) as inspect:
            self.assertEqual(lab.campaign_evidence(Path("box"), plan, report),
                             {"verified": {"registry": {"rows": 528}}})
            inspect.assert_called_once_with(Path("box/profile"), "simp_chinese", topbar_source=lab.GAME)
            for key in ("hash", "release"):
                inspect.return_value = {**outcome, key: "stale"}
                with self.assertRaisesRegex(ValueError, "Campaign changed"):
                    lab.campaign_evidence(Path("box"), plan, report)

    def test_campaign_skips_menu_and_control(self):
        for kind, session in (("kr", False), ("cw-control", True), ("eaw-control", True)):
            self.assertEqual(lab.campaign_evidence(None, {"kind": kind}, {"session": session}), {})

    def test_overhaul_uses_session_marker_and_ordered_keys(self):
        with TemporaryDirectory() as tmp:
            box = Path(tmp).resolve()
            log = box / "profile/logs/game.log"
            lab.write(log, "scan")
            plan = {"kind": "kr", "marker": "this-run"}
            report = dict(kind="kr", session=True, ui=lab.topbar.RELEASE, game_hash=lab.digest(log))
            with patch.object(lab.base, "make_payload", return_value=([{"key": "z"}, {"key": "a"}], {})), \
                 patch.object(lab.probe_overhaul, "inspect", return_value=({"rows": 12}, {})) as inspect:
                self.assertEqual(lab.campaign_evidence(box, plan, report), {"catalogue": {"rows": 12}})
                inspect.assert_called_once_with("scan", "this-run", ["z", "a"])
                log.write_bytes(b"changed")
                with self.assertRaisesRegex(ValueError, "Campaign log changed"):
                    lab.campaign_evidence(box, plan, report)

    def test_profiles(self):
        self.assertEqual(lab.CASES["cw-control"], ("retail", "english", lab.CASES["cw"][2]))
        self.assertEqual(lab.CASES["eaw-control"], ("retail", "english", lab.CASES["eaw"][2]))
        for case, (edition, _, _) in lab.CASES.items():
            if edition == "retail":
                self.assertIsNone(lab.layout_for(case))
            elif case in {"kr", "tno", "cw"}:
                self.assertEqual(lab.layout_for(case), case)
            else:
                self.assertEqual(lab.layout_for(case), "base")

    def test_workshop_title_uses_registration_and_descriptor(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            item = "2243912940"
            folder = root / item
            reg = root / f"ugc_{item}.mod"
            name = "The New Order: Last Days of Europe(CN.Ver)"
            descriptor = f'name="{name}"\nremote_file_id="{item}"\n'
            lab.write(folder / "descriptor.mod", descriptor)
            lab.write(reg, descriptor + f'path="{folder.as_posix()}"\n')
            with patch.object(lab, "WORKSHOP", root):
                self.assertEqual(lab.workshop_name(reg, folder, reg), name)
                for title in ("中文", name):
                    self.assertEqual(lab.display_name("mod/" + reg.name, title, "中文", folder, reg), name)
                with self.assertRaisesRegex(ValueError, "Unexpected Workshop title"):
                    lab.display_name("mod/" + reg.name, "unrelated", "中文", folder, reg)
                with self.assertRaisesRegex(ValueError, "Unexpected local title"):
                    lab.display_name("mod/nbv-native.mod", name, "中文", folder, reg)
                reg.write_text(descriptor + 'path="elsewhere"\n', "utf8")
                with self.assertRaisesRegex(ValueError, "location"):
                    lab.workshop_name(reg, folder, reg)
                reg.write_text(descriptor.replace(item, "1"), "utf8")
                with self.assertRaisesRegex(ValueError, "Workshop ID"):
                    lab.workshop_name(reg, folder, reg)


class SteamCounters(TestCase):
    old = (b'"AppState"\r\n{\r\n\t"LastPlayed"\t\t"1798206841"\r\n'
           b'\t"buildid" "27391996"\r\n\t"BytesToStage" "60389152"\r\n'
           b'\t"UpdateResult" "0"\r\n}\r\n')
    changed = old.replace(b'60389152', b'0').replace(b'"0"\r\n}', b'"6"\r\n}')
    now = changed.replace(b'1798206841', b'1798257797')

    def test_restore_only_time_and_preserve_steam_jobs(self):
        goal, changes, start, end = lab.manifest_restore(self.old, self.now)
        self.assertEqual((goal, changes), (self.changed, ["UpdateResult", "BytesToStage"]))
        self.assertEqual(self.now[start:end], b'1798257797')
        self.assertEqual(lab.manifest_restore(self.old, self.changed)[:2], (goal, changes))
        self.assertEqual(lab.manifest_restore(self.old, self.old)[:2], (self.old, []))

    def test_refuse_new_build_duplicate_missing_unknown_or_nonnumeric_values(self):
        for other in (self.now.replace(b'27391996', b'27391997'), self.now + b'"LastPlayed" "1"\n',
                      self.now.replace(b'"BytesToStage"', b'"other"'), self.now.replace(b'"6"', b'"x"'),
                      self.now.replace(b'"LastPlayed"', b'"Time"'), self.now + b'"UpdateResult" "6"\n'):
            with self.assertRaises(ValueError):
                lab.manifest_restore(self.old, other)

    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.acf = self.root / "steamapps" / "manifest.acf"
        self.acf.parent.mkdir()
        self.acf.write_bytes(self.now)
        self.steam_log = self.root / "logs/gameprocess_log.txt"
        self.stamp = 1798257797
        stamp = lab.datetime.fromtimestamp(self.stamp).strftime("[%Y-%m-%d %H:%M:%S]")
        lab.write(self.steam_log, f"{stamp} AppID 394360 no longer tracking PID 2680, exit code 0\n")
        self.enterContext(patch.object(lab, "ACF", self.acf))
        self.enterContext(patch.object(lab, "APPS", self.acf.parent))
        self.active = self.enterContext(patch.object(lab, "active", return_value={}))

    def restore(self, pids=(2680,), start=-10, end=10):
        return lab.restore_time(self.old, pids, started=self.stamp + start, ended=self.stamp + end)

    def test_write_only_when_last_pid_and_time_window_match_and_game_exited(self):
        for pids, start, end in [([268], -10, 10), ([2680, 567], -10, 10),
                                 ([2680], 1, 5), ([2680], -5, -1)]:
            with self.assertRaisesRegex(lab.KeepSteamTime, "playtime"):
                self.restore(pids, start, end)
        self.active.return_value = {77: "hoi4.exe"}
        with self.assertRaisesRegex(ValueError, "restarted"):
            self.restore()
        self.assertEqual(self.acf.read_bytes(), self.now)
        self.active.return_value = {}
        self.assertEqual(self.restore([77, 2680])[0], self.changed)
        self.assertEqual(self.acf.read_bytes(), self.changed)

    def test_reject_concurrent_writers_links_and_restart_while_locking(self):
        with self.acf.open("r+b"), self.assertRaises(lab.KeepSteamTime):
            self.restore()
        with lab.manifest_writer(), self.assertRaises(OSError):
            self.acf.open("r+b").close()
        self.active.side_effect = [{}, {88: "hoi4.exe"}]
        with self.assertRaisesRegex(ValueError, "restarted"):
            self.restore()
        self.active.side_effect = None
        (self.root / "linked").hardlink_to(self.acf)
        with self.assertRaisesRegex(lab.KeepSteamTime, "linked"):
            self.restore()
        self.assertEqual(self.acf.read_bytes(), self.now)

    def session(self):
        s = object.__new__(lab.Session)
        s.homes = lambda: None
        s.held = s.roots = s.launcher = s.states = []
        s.daily = s.keep = s.box = self.root
        s.acf = s.expected_acf = self.old
        s.key = s.reg = "test"
        s.steam_note = None
        s.started, s.ended = self.stamp - 10, self.stamp + 10
        s.baseline = {str(self.acf): lab.hashlib.sha256(self.old).hexdigest()}
        s.pids = [2680]
        log = s.box / "profile/logs/system.log"
        lab.write(log, "Stopped by the main-menu check")
        lab.os.utime(log, (self.stamp, self.stamp))
        self.enterContext(patch.object(lab, "daily_files",
                                       side_effect=lambda _: {str(self.acf): lab.digest(self.acf)}))
        self.enterContext(patch.object(lab, "preflight", return_value=(None, None, s.reg)))
        self.enterContext(patch.object(lab, "emit"))
        return s

    def test_menu_only_and_late_download_counters(self):
        s = self.session()
        s.restore()
        self.assertEqual(self.acf.read_bytes(), self.changed)
        self.acf.write_bytes(self.changed.replace(b'"0"', b'"50"').replace(b'"6"', b'"0"'))
        s.check()
        self.assertEqual(s.steam_changes, ["BytesToStage"])
        self.acf.write_bytes(self.now)
        with self.assertRaisesRegex(ValueError, "playtime"):
            s.check()

    def test_counter_changes_during_snapshot_do_not_hide_other_file_changes(self):
        s = self.session()
        s.restore()

        def move_counter(_):
            prior = lab.digest(self.acf)
            self.acf.write_bytes(self.old)
            return {str(self.acf): prior}

        with patch.object(lab, "daily_files", side_effect=move_counter):
            s.check()
        self.assertFalse(s.manifest_changed)
        self.assertEqual(s.steam_changes, [])
        s.baseline["different-file"] = "old"
        with self.assertRaisesRegex(ValueError, "Daily file difference"):
            s.check()

    def test_game_path_and_creation_time_before_claiming_pid(self):
        with patch.object(lab.ctypes, "WinDLL") as dll, patch.object(lab, "GAME", self.root):
            k = dll.return_value
            k.OpenProcess.return_value = 99

            def fake_times(handle, created, *unused):
                created._obj.value = (self.stamp + 11644473600) * 10000000
                return True

            def fake_name(handle, flags, buffer, size):
                buffer.value = str(name)
                return True

            k.QueryFullProcessImageNameW.side_effect = fake_name
            k.GetProcessTimes.side_effect = fake_times
            name = self.root / "elsewhere" / "hoi4.exe"
            self.assertIsNone(lab.game_created(55))
            name = self.root / "hoi4.exe"
            self.assertEqual(lab.game_created(55), self.stamp)
            k.OpenProcess.assert_called_with(0x1000, False, 55)
            self.assertEqual(k.CloseHandle.call_count, 2)

    def test_unrecognized_steam_log_is_reported_and_does_not_block_other_checks(self):
        s = self.session()
        self.steam_log.write_text("unknown format", encoding="utf8")
        s.restore()
        self.assertIn("playtime", s.steam_note)
        self.assertEqual(self.acf.read_bytes(), self.now)
        self.assertTrue((s.keep / "restored").exists())
        self.acf.write_bytes(self.now.replace(b"27391996", b"27391997"))
        with self.assertRaisesRegex(ValueError, "manifest"):
            s.check()

    def test_foreign_process_never_counted(self):
        s = self.session()
        s.kind, s.pids = "retail", []
        self.active.side_effect = [{31: "hoi4.exe", 47: "hoi4.exe"}, {}, {}]
        with patch.object(lab, "game_created", side_effect=[None, self.stamp]), \
                patch.object(lab.time, "time", side_effect=[self.stamp - 5, self.stamp + 5]), \
                patch.object(lab.time, "sleep"), patch.object(lab.time, "monotonic", side_effect=[1, 2, 2, 10]):
            s.watch()
        self.assertEqual(s.pids, [47])
        self.assertIsNotNone(s.steam_note)
        self.active.side_effect = None
        s.restore()
        self.assertEqual(self.acf.read_bytes(), self.now)


class Logs(TestCase):
    def setUp(self):
        temp = self.enterContext(TemporaryDirectory())
        self.box = Path(temp).resolve()
        game = self.box / "game"
        self.logs = self.box / "profile/logs"
        self.system = self.logs / "system.log"
        self.error = self.logs / "error.log"
        info = lab.target
        lab.write(game / "hoi4_rev.txt", info.REVISION)
        lab.write(game / "hoi4.exe", "inert test string")
        lab.save(game / "launcher-settings.json", {
            "gameDataPath": str(self.box / "profile"), "rawVersion": info.VERSION})
        prog = lab.digest(game / "hoi4.exe")
        self.plan = dict(release=lab.integrated.RELEASE, kind="cw-control",
                         layout=None, ui=None, program=prog)
        lab.save(self.box / "expected.json", self.plan)
        self.names = {key: "Title " + key for key in info.APPIDS}
        self.names["dlc004"] = info.BATTLESHIPS
        self.enterContext(patch.object(lab, "GAME", game))
        self.enterContext(patch.dict(lab.PROGRAM, retail=prog))
        self.enterContext(patch.object(info, "inventory", return_value=self.names))
        self.enterContext(patch.object(lab, "validate_playset", return_value=["CW"]))
        self.text = (f"Version: Operation Postern v{info.VERSION}.{info.REVISION[:4]} (test)\n"
                     "Active Mod Count: 1\nActive Mod: CW\nActive DLC Count: 44\n"
                     + "".join(f"Active DLC: {self.names[k]}\n" for k in info.APPIDS))
        lab.write(self.system, self.text)
        lab.write(self.logs / "game.log", "singleplayer\n")
        lab.write(self.error, "[00:00:00][no_game_date]: incorrect checksum for DLC\n"
                              "[00:00:01][1922.01.01.01]: Undefined GUI_TYPE: cw_superevents_stations_entry\n")

    def result(self):
        return lab.verify_box(self.box, logs=self.logs, since=1)

    def test_eaw_warning_comparison_drops_timestamps_and_keeps_repeats(self):
        self.error.write_text("[10:00:01][1007.01.01.12]: No font with name  \n"
                              "[10:00:02][1007.01.01.12]: No font with name \n"
                              "[10:00:02][1007.01.01.12]: Undefined GUI_TYPE: _stations_entry\n"
                              "[10:00:03][no_game_date]: unrelated\n", "utf8")
        self.assertEqual(self.result()["eaw_warnings"], {})
        self.plan["kind"] = "eaw-control"
        (self.box / "expected.json").write_text(json.dumps(self.plan), "utf8")
        self.assertEqual(self.result()["eaw_warnings"],
                         {"No font with name": 2, "Undefined GUI_TYPE: _stations_entry": 1})

    def test_warn_only_after_exact_check_and_count_integrated_row_separately(self):
        report = self.result()
        self.assertIn("44/44", report["warning"])
        self.assertEqual(report["cw_station_errors"], ["Undefined GUI_TYPE: cw_superevents_stations_entry"])
        self.assertFalse(report["listed_dlc004"])
        with self.assertRaisesRegex(ValueError, "Old logs"):
            lab.verify_box(self.box, logs=self.logs, since=10**24)
        self.system.write_text(self.text.replace("DLC Count: 44", "DLC Count: 45")
                               + f"Active DLC: {lab.target.BATTLESHIPS}\n", "utf8")
        for e in ("incorrect checksum for DLC", ""):
            self.error.write_text(e, "utf8")
            extra = self.result()
            self.assertTrue(extra["listed_dlc004"])
            self.assertEqual(extra["dlc"], 44)
            self.assertEqual(bool(extra["warning"]), bool(e))

    def test_warning_does_not_excuse_bad_inventory_or_other_mods(self):
        titles = list(self.names.values())
        for change in (self.text.replace(titles[1], titles[0]),
                       self.text.replace(titles[0], lab.target.BATTLESHIPS),
                       self.text.replace(titles[0], "unrelated")):
            self.system.write_text(change, "utf8")
            with self.assertRaisesRegex(ValueError, "DLC activation differs"):
                self.result()
        self.system.write_text(self.text.replace("Active Mod: CW", "Active Mod: Other"), "utf8")
        with self.assertRaisesRegex(ValueError, "Unexpected active mods"):
            self.result()
