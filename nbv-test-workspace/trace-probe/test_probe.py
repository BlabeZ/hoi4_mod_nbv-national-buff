"""Fixture-only checks for the isolated probe, without Steam or HOI4."""
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from check import check_log, check_status, check_filters, check_manual
from prepare import original_playset


class ProbeTests(unittest.TestCase):
    def test_manual_requires_cached_values_and_origins_to_change_together(self):
        log = """NBV_MANUAL open actual=.123 12.3% Trace law +12.3% END_MANUAL
NBV_MANUAL hold actual=.31 12.3% Trace law +12.3% END_MANUAL
NBV_MANUAL refresh actual=.31 31% Trace policy +31% END_MANUAL
NBV_MANUAL removed actual=0 31% Trace policy +31% END_MANUAL
NBV_MANUAL reopen actual=0 0% END_MANUAL"""
        failures = []
        self.assertEqual(len(check_manual(log, failures)), 5)
        self.assertFalse(failures)
        for broken in (log.replace('Trace law', 'Trace policy'), log.replace('12.3%', '31%'),
                       log.replace('policy +31%', 'policy +12.3%'), log + log):
            failures = []
            check_manual(broken, failures)
            self.assertTrue(failures)

    def test_filter_needs_actual_membership_and_correct_sources(self):
        log = ("NBV_FILTER offset visible=1 total=0 合计为零 0% Trace law +12.30% Trace policy -12.30% END_FILTER\n"
               "NBV_FILTER inactive visible=0 total=0 0% END_FILTER\n"
               "NBV_FILTER unknown visible=1 total=0.04 4% 暂未找到生效来源 END_FILTER")
        failures = []
        self.assertEqual(len(check_filters(log, failures)), 3)
        self.assertEqual(failures, [])
        for wrong in (log.replace("offset visible=1", "offset visible=0"), log.replace("暂未找到生效来源", ""),
                      log.replace("Trace policy", ""), log.replace("-12.30%", "+12.30%")):
            failures = []
            check_filters(wrong, failures)
            self.assertTrue(failures)

    def test_status_checks_require_scaling_and_visible_source(self):
        lines = []
        for driver, up, down in (("stability", .1, -.2), ("war_support", .3, -.5)):
            for phase, value, good, bad in (("initial", .75, up/2, 0), ("low", 0, 0, down),
                                            ("high", 1, up, 0)):
                lines.append(f"NBV_STATUS {driver} {phase} input={value} total={good+bad} "
                             f"good={good} bad={bad} 国家状态 · 测试 {(good+bad)*100}% END_STATUS")
        log = "\n".join(lines)
        issues = []
        self.assertEqual(len(check_status(log, issues)), 6)
        self.assertEqual(issues, [])
        for bad in (log.replace("bad=-0.5", "bad=0"), log.replace("国家状态", "未知")):
            problems = []
            check_status(bad, problems)
            self.assertTrue(problems)

    def test_probe_and_control_share_inputs_without_other_viewers(self):
        with TemporaryDirectory() as tmp:
            daily = Path(tmp).resolve()
            folder = daily / "mod"
            folder.mkdir()
            enabled = []
            for name in ("first", "viewer", "old", "local", "last"):
                root = folder / name
                root.mkdir()
                path = "mod/local" if name == "local" else root.as_posix()
                data = f'name="{name}"\npath="{path}"\n'
                if name == "viewer":
                    data += 'remote_file_id="3826858105"\n'
                elif name == "local":
                    marker = root / "common/scripted_guis/nbv_scripted_gui.txt"
                    marker.parent.mkdir(parents=True)
                    marker.write_text("viewer")
                elif name == "old":
                    (root / "nbv-trace-manifest.json").write_text("{}")
                (folder / (name + ".mod")).write_text(data, encoding="utf8")
                enabled.append("mod/" + name + ".mod")
            config = json.dumps(dict(enabled_mods=enabled, disabled_dlcs=["disabled"]))
            (daily / "dlc_load.json").write_text(config)
            disabled, kept = original_playset(daily, None)
            self.assertEqual(disabled, ["disabled"])
            self.assertEqual(list(kept), ["mod/first.mod", "mod/last.mod"])
            self.assertEqual((daily / "dlc_load.json").read_text(), config)

    def test_prepare_both_variants_on_empty_database(self):
        script = Path(__file__).with_name("prepare.py")
        with TemporaryDirectory() as tmp:
            game = Path(tmp).resolve() / "game"
            (game / "common").mkdir(parents=True)
            for baseline in (True, False):
                out = game.parent / ("control" if baseline else "patched")
                cmd = [sys.executable, "-B", str(script), "--out", str(out), "--game-root", str(game)]
                if baseline:
                    cmd.append("--baseline")
                result = subprocess.run(cmd, capture_output=True, timeout=60)
                self.assertEqual(result.returncode, 0, result.stderr)
                meta = json.loads((out / "prepared.json").read_text(encoding="utf8"))
                self.assertEqual(meta["baseline"], baseline)
                self.assertEqual(len(meta["sample_rows"]), 0 if baseline else 5)
                self.assertEqual(meta["enabled_mods"][-1],
                                 "mod/nbx_sample.mod" if baseline else "mod/nbv_trace_patch.mod")
                script_file = out / "sample/common/scripted_effects/nbx_experiment.txt"
                events = script_file.read_text(encoding="utf8")
                self.assertEqual(events.count("NBV_TRACE_VALUES "), 9)
                self.assertEqual(events.count("NBV_TRACE_LINE "), 0 if baseline else 45)
                self.assertEqual(events.count("NBV_TRACE_TIP "), 0 if baseline else 18)
                self.assertIn("NBV_TRACE_PROBE_DONE run=" + meta["run_id"], events)
                self.assertEqual(list((game / "common").iterdir()), [])

    def test_pending_compares_cached_not_future_value(self):
        data = [("base", 0, 50, 0), ("law", 0, 220, 123), ("minister", 0, 250, 123),
                ("both", 70, 320, 193), ("equal", 240, 320, 240), ("pending", 310, 320, 240),
                ("applied", 310, 390, 310), ("dismiss", 310, 360, 310), ("end", 310, 50, 0)]
        lines = [f"NBV_TRACE_VALUES {phase} input={i/1000} stability_factor={s/1000} "
                 f"nbx_prosperity={p/1000} END_VALUES" for phase, i, s, p in data]
        meta = {"run_id": "fixture", "baseline": True}
        log = "\n".join(lines + ["NBV_TRACE_PROBE_DONE run=fixture"])
        self.assertEqual(check_log(log, meta)["failures"], [])
        for invalid in [log.replace("pending input=0.31 stability_factor=0.32",
                                    "pending input=0.31 stability_factor=0.39"),
                        log.replace("fixture", "previousrun"), log + "\n" + lines[-1]]:
            self.assertTrue(check_log(invalid, meta)["failures"])
        self.assertTrue(check_log(log, dict(meta, baseline=False))["failures"])


if __name__ == "__main__":
    unittest.main()
