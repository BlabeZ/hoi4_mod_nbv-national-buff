"""Independent fixtures for the Soviet sources probe. No game process or profile."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import soviet_probe as sov


# Phase, presence bits, input, totals for civil construction / efficiency cap /
# consumer goods / efficiency growth. Unrelated sources contribute a nonzero
# baseline to every metric.
STATES = (
    ("initial", "1000", 50, (80, 250, 20, -120)),
    ("pending", "1000", 120, (80, 250, 20, -120)),
    ("applied", "1000", 120, (150, 250, 20, -120)),
    ("removed", "0000", 120, (30, 200, -80, 30)),
    ("restored", "1000", 120, (150, 250, 20, -120)),
    ("hired", "1100", 50, (130, 250, 20, -120)),
    ("experts", "1010", 50, (130, 350, 20, -120)),
    ("civil", "1001", 50, (180, 350, -130, -120)),
    ("dismissed", "1000", 50, (80, 250, 20, -120)),
)


def fixture(legacy=False, fixed=False):
    amounts = {"0_104": 50, "0_101": 50, "0_95": 100, "0_100": -150, "1_104": 50, "2_104": 50,
               "2_101": 100, "3_104": 100, "3_101": 100, "3_95": -150}
    if legacy:
        amounts = {k: v for k, v in amounts.items() if k.startswith("0_")}
    meta = dict(marker="NBX_SOV_DONE synthetic", workshop=legacy, standalone=fixed, rows=dict.fromkeys(amounts))
    lines = []
    for phase, flags, driver, totals in STATES:
        lines.append(f"NBX_SOV_FLAGS {phase} {flags} {driver / 1000:.5f} END_FLAGS")
        parts = {}
        for slot, amount in amounts.items():
            if slot == "0_104" and (phase in ("applied", "restored") or ((legacy or fixed) and phase == "pending")):
                amount = 120
            active = flags[int(slot[0])] == "1"
            label = "五年计划" if slot.startswith("0_") else "国家建筑设计局"
            text = f"\n{label} §G{amount / 10:+.2f}%§!" if active else ""
            if fixed and active and slot.startswith("0_"):
                text += "（变量值，结算前可能不同）"
            parts[slot] = text
            snapshot = f"{amount / 1000:.5f}" if active else "0.00000"
            raw = "none" if legacy or fixed else snapshot
            lines.append(f"NBX_SOV_SOURCE {phase} {slot} {raw} {snapshot} {text} END_SOURCE")
        for ident, n in zip((104, 101, 95, 100), totals):
            value = f"{n / 1000:.5f}"
            detail = "".join(line for slot, line in parts.items() if slot.endswith(f"_{ident}"))
            lines.append(f"NBX_SOV_TABLE {phase} {ident} {value} {value} 合计 {n / 10:+.2f}% {detail} END_TABLE")
    return "\n".join(lines + [meta["marker"]]), meta


def fake_report():
    rows = [dict(source_id=source, key=sov.METRICS[ident], source_type="dynamic" if i == 0 else "idea",
                 mirror=f"nbv_trace_{num:020x}", snapshot=f"nbvt_values^{num}", function=f"NBVTSource{num}")
            for num, ((i, ident), source) in enumerate(sov.SLOTS.items(), 1)]
    return dict(inputs=dict(mods=[]), rows=rows)


class SovietTests(unittest.TestCase):
    def test_rebuilt_standalone_discloses_input_lag_and_does_not_change_totals(self):
        log, meta = fixture(fixed=True)
        fixed = sov.check_log(log, meta)
        self.assertFalse(fixed["native_failures"])
        self.assertFalse(fixed["display_gaps"])
        lag, = fixed["labelled_unsettled_inputs"]
        self.assertEqual((lag["phase"], lag["applied"], lag["input"]), ("pending", "0.05", "0.12"))
        self.assertFalse(sov.compare(fixed, sov.check_log(*fixture(legacy=True)))["mismatches"])
        for bad in (log.replace("（变量值，结算前可能不同）", ""), log.replace("国家建筑设计局", "国家建筑设计局" + sov.NOTICE),
                    log.replace("+12.00%", "+13.00%")):
            self.assertTrue(sov.check_log(bad, meta)["display_gaps"])

    def test_standalone_manifest_rejects_activations_using_the_shared_label(self):
        with TemporaryDirectory() as temp:
            path = Path(temp) / "source-display-manifest.json"
            records = fake_report()["rows"]
            for index, row in enumerate(records, 1):
                ident, = (n for n, key in sov.METRICS.items() if key == row["key"])
                row.update(index=index, metric_id=ident, profile="vanilla",
                           snapshot_variable=f"nbv_snapshot_source_values^{index}",
                           snapshot_function=f"NBVSnapshotSource{index}",
                           activation_script="has_idea = " + row["source_id"])
            path.write_text(json.dumps(dict(records=records), indent=2))
            self.assertEqual(len(sov.standalone_bindings(path)), 10)
            records[-1]["activation_script"] = "has_idea = " + sov.FIRMS[0]
            path.write_text(json.dumps(dict(records=records), indent=2))
            with self.assertRaises(ValueError):
                sov.standalone_bindings(path)

    def test_current_matches_and_workshop_gaps_are_separate_from_engine_errors(self):
        current, legacy = (sov.check_log(*fixture(old)) for old in (False, True))
        self.assertEqual(current["native_failures"], [])
        self.assertEqual(current["display_gaps"], [])
        self.assertEqual((current["tables"], current["sources"]), (36, 90))
        self.assertEqual(legacy["native_failures"], [])
        self.assertEqual((legacy["tables"], legacy["sources"]), (36, 36))
        self.assertEqual({g[0] for g in legacy["display_gaps"]}, {"pending", "hired", "experts", "civil"})
        self.assertEqual(sov.compare(current, legacy)["mismatches"], [])
        legacy["observed"][2]["tables"]["104"]["raw"] = "0.03000"
        self.assertEqual(len(sov.compare(current, legacy)["mismatches"]), 1)
        with self.assertRaises(ValueError):
            sov.compare(legacy, current)

    def test_controlled_failures(self):
        log, meta = fixture()
        for src, changed in (("initial 1000", "initial 1100"), ("removed 0000", "removed 1000"),
                             ("applied 104 0.15000", "applied 104 0.08000"),
                             ("NBX_SOV_DONE synthetic", "NBX_SOV_DONE other"),
                             ("NBX_SOV_TABLE experts 101", "IGNORED"), ("NBX_SOV_SOURCE civil 3_104", "BAD")):
            with self.subTest(src=src):
                self.assertTrue(sov.check_log(log.replace(src, changed), meta)["native_failures"])
        for src, changed in (("hired 1_104 0.05000", "hired 1_104 0.00000"),
                             ("civil 3_95 -0.15000 -0.15000", "civil 3_95 -0.15000 0.00000"),
                             ("五年计划", "nbv_trace_unknown"), ("国家建筑设计局", "国家建筑设计局 国家建筑设计局"),
                             ("initial 104 0.08000 0.08000", "initial 104 0.08000 0.06000")):
            with self.subTest(src=src):
                result = sov.check_log(log.replace(src, changed), meta)
                self.assertEqual(result["native_failures"], [])
                self.assertTrue(result["display_gaps"])

    def test_binding_safety_and_real_workshop_assignment_shape(self):
        for mode in ("duplicate", "unsafe", "nonvanilla"):
            report = fake_report()
            if mode == "duplicate":
                report["rows"].append(report["rows"][0])
            elif mode == "unsafe":
                report["rows"][0]["snapshot"] = "bad }"
            else:
                report["inputs"]["mods"] = ["other"]
            with self.assertRaises(ValueError):
                sov.bindings(report)
        script = "\n".join(f"limit = {{ has_dynamic_modifier = {sov.PLAN} always = yes }}\n"
                           f" set_variable = {{ nbv_snapshot_source_values^{i} = ROOT.SOV_fyp_{key} }}"
                           for i, key in sov.METRICS.items())
        self.assertEqual(sov.workshop_bindings(script)["0_104"]["function"], "NBVSnapshotSource104")
        with self.assertRaises(ValueError):
            sov.workshop_bindings(script + "\n has_idea = SOV_gosproyektstroy_1")

    def test_isolated_generator_never_rewrites_material(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            viewer = root / "patch"
            viewer.mkdir()
            (viewer / "descriptor.mod").write_text('name="test"\n')
            manifest = viewer / "nbv-trace-manifest.json"
            data = json.dumps(fake_report()).encode()
            manifest.write_bytes(data)
            out = root / "probe"
            info = sov.prepare(out, viewer)
            self.assertEqual(info["tag"], "SOV")
            script = (out / "addon/events/nbx_sov.txt").read_text()
            self.assertEqual(script.count("nbv_refresh = yes"), 9)
            self.assertEqual(script.count("force_update_dynamic_modifier = yes"), 8)
            self.assertEqual(script.count("swap_ideas ="), 2)
            self.assertIn(info["marker"], script)
            self.assertEqual(manifest.read_bytes(), data)
            with self.assertRaises(FileExistsError):
                sov.prepare(out, viewer)
        for path in ("../soviet-other", "existing", "soviet-next/profile"):
            with self.assertRaises(ValueError):
                sov.run_path(path)


if __name__ == "__main__":
    unittest.main()
