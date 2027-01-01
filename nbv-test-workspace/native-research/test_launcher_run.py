"""Synthetic Paradox playsets and game logs. No client or installed data needed."""
from contextlib import redirect_stdout, redirect_stderr
from hashlib import sha256
from io import StringIO
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import build_achievement as ae
import build_current as base
import build_integrated as integrated
import build_topbar
from check_launcher_run import check_logs, check_playset, check_stage, main
import release_target as target
from test_topbar_layout import _fixture, assert_overview_row


class LauncherRun(unittest.TestCase):
    def setUp(self):
        self.profile = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="nbv-run-test-"))).resolve()
        self.order = ["rules", "stats"]
        self.mods = ["原版成就", "统计面板"]
        self.paths = [f"mod/{item}.mod" for item in self.order]
        self.playset = self.profile / "dlc_load.json"
        self.playset.write_text(json.dumps(dict(enabled_mods=self.paths, disabled_dlcs=[])), "utf8")
        for item, name in zip(self.order, self.mods):
            folder = self.profile / "mod" / item
            folder.mkdir(parents=True)
            fields = f'name="{name}"\nversion="0.8.0"\nsupported_version="{target.VERSION}"\n'
            (folder / "descriptor.mod").write_text(fields, "utf8")
            folder.with_suffix(".mod").write_text(fields + f'path = "{folder.as_posix()}"\n', "utf-8-sig")

    def test_launcher_absolute_paths_and_order(self):
        self.assertEqual(check_playset(self.profile, self.order), self.mods)
        self.assertRaisesRegex(ValueError, "order", check_playset, self.profile, self.order[::-1])
        self.playset.write_text(json.dumps(dict(enabled_mods=self.paths, disabled_dlcs=["dlc001"])), "utf8")
        self.assertRaisesRegex(ValueError, "exclusions", check_playset, self.profile, self.order)

    def test_wrong_registration_folder(self):
        file = self.profile / self.paths[0]
        file.write_text(file.read_text("utf-8-sig").replace('/rules"', '/stats"'), "utf8")
        self.assertRaisesRegex(ValueError, "Wrong source", check_playset, self.profile, self.order)

    def write_logs(self):
        self.names = {key: f"Pack {key}" for key in target.APPIDS}
        self.system = self.profile / "system.log"
        self.errors = self.profile / "error.log"
        self.text = (f"Version: Operation Postern v{target.VERSION}.{target.REVISION[:4]} (local)\n"
                     "Active DLC Count: 44\n" + "".join(f"Active DLC: {v}\n" for v in self.names.values())
                     + "Active Mod Count: 2\n" + "".join(f"Active Mod: {v}\n" for v in self.mods))
        self.system.write_text(self.text, "utf8")
        self.errors.write_text("", "utf8")
        self.args = (self.profile, 1_700_000_000_000_000_000, self.names, self.mods)

    def test_only_fresh_complete_pair(self):
        self.write_logs()
        self.assertEqual(check_logs(*self.args), 44)
        for path in (self.system, self.errors):
            with self.subTest(path=path.name):
                os.utime(path, (1_600_000_000, 1_600_000_000))
                self.assertRaisesRegex(ValueError, "stale", check_logs, *self.args)
                path.unlink()
                self.assertRaisesRegex(ValueError, "Missing", check_logs, *self.args)
                self.write_logs()

    def test_partial_activation_and_errors(self):
        self.write_logs()
        partial = self.text.replace("Count: 44", "Count: 43").replace("Active DLC: Pack dlc001\n", "")
        self.system.write_text(partial, "utf8")
        self.assertRaisesRegex(ValueError, "activation.*43/44.*missing.*Pack dlc001", check_logs, *self.args)
        self.system.write_text(self.text, "utf8")
        self.errors.write_text("incorrect checksum for DLC\n", "utf8")
        self.assertRaisesRegex(ValueError, "verification warning.*44/44", check_logs, *self.args)

    def test_duplicate_does_not_count_as_a_missing_package(self):
        self.write_logs()
        self.system.write_text(self.text.replace("Pack dlc001", "Pack dlc002"), "utf8")
        self.errors.write_text("incorrect checksum for DLC\n", "utf8")
        self.assertRaisesRegex(ValueError, "43/44.*missing.*dlc001.*duplicate.*dlc002", check_logs, *self.args)

    def test_optional_battleships_not_counted_as_independent(self):
        self.write_logs()
        self.names["dlc004"] = target.BATTLESHIPS
        self.system.write_text(self.text.replace("Count: 44", "Count: 45") +
                               f"Active DLC: {target.BATTLESHIPS}\n", "utf8")
        self.assertEqual(check_logs(*self.args), 45)
        self.errors.write_text("incorrect checksum for DLC\n", "utf8")
        self.assertRaisesRegex(ValueError, "verification warning.*44/44", check_logs, *self.args)

    def test_wrong_playset_precedes_coverage_message(self):
        self.write_logs()
        self.errors.write_text("incorrect checksum for DLC\n", "utf8")
        self.assertRaisesRegex(ValueError, "Wrong active mods", check_logs, *self.args[:3], self.mods[::-1])

    def test_wrong_active_mods(self):
        self.write_logs()
        for text in (self.text.replace("统计面板", "other"), self.text.replace("Mod Count: 2", "Mod Count: 3")):
            self.system.write_text(text, "utf8")
            self.assertRaisesRegex(ValueError, "active mods", check_logs, *self.args)
        self.system.write_text(self.text, "utf8")
        self.assertRaisesRegex(ValueError, "active mods", check_logs, *self.args[:3], self.mods[::-1])


class LauncherUI(unittest.TestCase):
    """Exercise real layout generation, descriptors and DLC inventory with synthetic game inputs."""

    @classmethod
    def setUpClass(cls):
        # Reuse only the unmodified source bytes. The UI builder edits its own dictionary.
        rows, files = base.make_payload()
        cls.enterClassContext(patch.object(base, "make_payload", side_effect=lambda: (rows, files.copy())))

    @staticmethod
    def put(path, data):
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_bytes(data)

    def stage(self, edition="stats", *, topbar=True, split=True):
        tmp = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="nbv-ui-run-"))).resolve()
        self.enterContext(patch.object(base, "OUTPUT", tmp / "no-intermediate-packages"))
        self.root = tmp / "stage"
        self.game, self.profile = self.root / "game", self.root / "profile"
        self.data = tmp / "source" if split else self.game
        self.args = dict(game_source=self.data if split else None)
        self.exe = self.game / "hoi4.exe"
        self.put(self.exe, edition.encode())
        self.enterContext(patch.object(integrated if edition == "ae" else base, "PROGRAM", target.digest(self.exe)))
        self.put(self.game / "launcher-settings.json",
                 json.dumps(dict(rawVersion=target.VERSION, gameDataPath=str(self.profile))).encode())
        if split:
            self.put(self.data / "launcher-settings.json", json.dumps(dict(rawVersion=target.VERSION)).encode())
        self.put(self.data / "hoi4_rev.txt", target.REVISION.encode())
        bar, alerts = _fixture()
        self.put(self.data / "interface/topbar.gui", bar)
        self.put(self.data / "interface/alerts.gui", alerts)
        stock = {name: target.digest(self.data / name) for name in integrated.STOCK_GUI}
        self.enterContext(patch.object(integrated, "STOCK_GUI", stock))
        for name in target.battleship_files():
            self.put(self.data / name, b"base")
        self.enterContext(patch.object(target, "BATTLESHIPS_DIGEST", target.battleship_digest(self.data)))
        for name in target.INTEGRATED:
            self.put(self.data / "integrated_dlc" / name / "asset", b"base")
        self.names = {k: f"Pack {k}" for k in target.APPIDS}
        for key, app in target.APPIDS.items():
            self.put(self.data / f"dlc/{key}/asset", b"pack")
            self.put(self.data / f"dlc/{key}/{key}.dlc",
                     f'name="{self.names[key]}"\nsteam_id="{app}"\npath="dlc/{key}"\n'.encode())
        self.order = [base.MOD]
        player = build_topbar.plan(self.data, "base", None) if topbar else base.player_files()
        if edition == "ae":
            self.put(self.data / ae.RULE_PATH, b"original")
            self.enterContext(patch.object(ae, "ORIGINAL_RULES", sha256(b"original").hexdigest()))
            self.enterContext(patch.object(ae, "RULES", sha256(b"rules").hexdigest()))
            self.enterContext(patch.object(integrated, "verified_rules", return_value=b"rules"))
            self.enterContext(patch.object(integrated.gate, "guard", return_value=b"guarded"))
            self.enterContext(patch.object(integrated.runtime, "RULE_BYTES", len(b"guarded")))
            integrated.merge(player, b"rules")
        for name, content in player.items():
            if name.startswith("mod/"):
                self.put(self.profile / name, content)
        self.playset = self.profile / "dlc_load.json"
        self.put(self.playset, json.dumps({"enabled_mods": [f"mod/{item}.mod" for item in self.order],
                                           "disabled_dlcs": []}).encode())
        self.mod = self.profile / "mod" / base.MOD
        self.mods = check_playset(self.profile, self.order)

    def test_original_stats_no_longer_matches_delivery(self):
        self.stage(topbar=False, split=False)
        with self.assertRaisesRegex(ValueError, "Changed files"):
            check_stage(self.root, "stats")

    def test_merged_ae_keeps_statistics_between_music_and_army(self):
        self.stage("ae", split=False)
        # Check what the game loads after merge, falling back to the stock
        # control positions if an overlay was stripped during packaging.
        files = {}
        for name in (build_topbar.GUI, build_topbar.UI, "interface/topbar.gui", "interface/alerts.gui"):
            path = self.mod / name
            files[name] = (path if path.is_file() else self.game / name).read_bytes()
        assert_overview_row(self, files)

    def test_full_topbar_default_requires_exact_file_set(self):
        self.stage(split=False)
        self.assertEqual(check_stage(self.root, "stats"), (self.names, self.mods))
        self.assertEqual(check_stage(self.root, "stats", topbar=True), (self.names, self.mods))
        for name in ("new_file", "gfx/interface/nbv/overview.dds", "interface/topbar.gui"):
            with self.subTest(name=name):
                path = self.mod / name
                old = path.read_bytes() if path.exists() else None
                path.write_bytes(b"unexpected")
                with self.assertRaisesRegex(ValueError, "Changed files"):
                    check_stage(self.root, "stats")
                if old is None:
                    path.unlink()
                else:
                    path.write_bytes(old)
        (self.mod / "interface/alerts.gui").unlink()
        with self.assertRaisesRegex(ValueError, "Changed files"):
            check_stage(self.root, "stats")

    def test_default_cli_verifies_both_integrated_layouts_after_launcher_expands_paths(self):
        for edition in ("stats", "ae"):
            with self.subTest(edition=edition):
                self.stage(edition, split=False)
                self.assertFalse(base.OUTPUT.exists())
                files = (integrated.plan(self.data, rule_source=self.profile)[0] if edition == "ae"
                         else build_topbar.plan(self.data, "base", None))
                for name, data in files.items():
                    if name.startswith("mod/"):
                        self.assertEqual((self.profile / name).read_bytes(), data)
                for item in self.order:
                    folder = self.profile / "mod" / item
                    desc = (folder / "descriptor.mod").read_text("utf-8-sig")
                    folder.with_suffix(".mod").write_text(desc + f'path="{folder.as_posix()}"\n', "utf-8-sig")
                with redirect_stdout(StringIO()) as out:
                    main([str(self.root), edition])
                self.assertIn("--since-ns ", out.getvalue())
                self.assertFalse(base.OUTPUT.exists())

    def test_retail_does_not_require_a_mod_or_topbar(self):
        self.stage(split=False)
        for item in ("interface/topbar.gui", "interface/alerts.gui"):
            (self.game / item).unlink()
        self.exe.write_bytes(b"original game")
        self.playset.write_text('{"enabled_mods":[],"disabled_dlcs":[]}', "utf8")
        with patch.object(target, "RETAIL", target.digest(self.exe)):
            self.assertEqual(check_stage(self.root, "retail"), (self.names, []))
            with self.assertRaisesRegex(ValueError, "requires stats or ae"):
                check_stage(self.root, "retail", topbar=True)

    def test_split_stage_rejects_wrong_program_version_source_and_dlc(self):
        self.stage()

        def check():
            return check_stage(self.root, "stats", **self.args)

        self.assertEqual(check(), (self.names, self.mods))
        for path, bad, message in (
            (self.exe, b"wrong", "Wrong program"),
            (self.game / "launcher-settings.json", b'{"rawVersion":"bad"}', "Wrong version"),
            (self.data / "launcher-settings.json", b'{"rawVersion":"bad"}', "release mismatch"),
            (self.data / "hoi4_rev.txt", b"wrong", "Wrong version"),
            (self.data / "interface/topbar.gui", b"unexpected", "Unexpected input"),
            (self.data / "interface/alerts.gui", b"unexpected", "Unexpected input"),
            (self.data / "dlc/dlc054/asset", b"", "Empty payload"),
            (self.playset, self.playset.read_bytes().replace(b"[]", b'["dlc054"]'), "exclusions"),
        ):
            with self.subTest(path=path):
                old = path.read_bytes()
                path.write_bytes(bad)
                with self.assertRaisesRegex(ValueError, message):
                    check()
                path.write_bytes(old)
        with self.assertRaisesRegex(ValueError, "requires stats or ae"):
            check_stage(self.root, "retail", **self.args)
        with self.assertRaisesRegex(ValueError, "Invalid external game source"):
            check_stage(self.root, "stats", topbar=True, game_source=self.profile)
        self.put(self.game / "dlc/rogue", b"bad")
        with self.assertRaisesRegex(ValueError, "requires only"):
            check()

    def test_split_ae_preserves_order_and_both_rules_checks(self):
        self.stage("ae")

        def check():
            return check_stage(self.root, "ae", **self.args)

        self.assertEqual(check(), (self.names, self.mods))
        data = json.loads(self.playset.read_bytes())
        data["enabled_mods"].insert(0, f"mod/{ae.RULE_MOD}.mod")
        for path, bad, message in (
            (self.playset, json.dumps(data).encode(), "order"),
            (self.data / ae.RULE_PATH, b"rules", "base rules"),
            (self.profile / integrated.RULE_FILE, b"wrong", "Changed files"),
            (self.mod / integrated.gate.TRIGGER_PATH, b"changed", "Changed files"),
            (self.mod / "descriptor.mod", b"wrong", "Wrong .* name"),
        ):
            with self.subTest(path=path):
                old = path.read_bytes()
                path.write_bytes(bad)
                with self.assertRaisesRegex(ValueError, message):
                    check()
                path.write_bytes(old)

    def test_topbar_cli_keeps_pre_and_post_launch_checks(self):
        self.stage()
        argv = [str(self.root), "stats", "--game-source", str(self.data)]
        logs = self.profile / "logs"
        with redirect_stdout(StringIO()) as before, patch("time.time_ns", return_value=1_700_000_000_000_000_000):
            main(argv)
        since = before.getvalue().splitlines()[-1].split()
        self.assertEqual(since, ["--since-ns", "1700000000000000000"])
        system = (f"Version: Operation Postern v{target.VERSION}.{target.REVISION[:4]} (local)\n"
                  f"Active Mod Count: 1\nActive Mod: {self.mods[0]}\nActive DLC Count: 44\n"
                  + "".join(f"Active DLC: {v}\n" for v in self.names.values()))
        self.put(logs / "system.log", system.encode())
        self.put(logs / "error.log", b"")
        with redirect_stdout(StringIO()) as after:
            main(argv + since)
        self.assertIn("44 active DLC", after.getvalue())
        (logs / "error.log").write_bytes(b"incorrect checksum for DLC\n")
        for args, message in ((argv, "prior game logs"), (argv + since, "warning, loaded 44/44")):
            with redirect_stderr(StringIO()) as errors, self.assertRaises(SystemExit):
                main(args)
            self.assertIn(message, errors.getvalue())
