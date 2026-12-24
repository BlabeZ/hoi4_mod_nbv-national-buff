"""Offline tests, independent of the installed game and ignored run directories."""
from decimal import Decimal
import gzip
from hashlib import sha256
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check


MARKER = "NBR_DONE_" + "c" * 32
IDS = [str(r["id"]) for r in json.loads(check.read(check.LAYOUT))["records"]]


def sample_log():
    lines = []
    for s, delta in zip(check.STAGES, (0, 17, 17, 17, 24, 24, 48, 0, -2, -2, -2)):
        live = (Decimal(20) + delta) / 100
        saved = live if s != "stale" else "0.2"
        upper = s in ("range", "hired", "fired")
        name, factor, stability = ("Upper", "-3.00%", "0.02") if upper else ("Middle", "+11.00%", "0.16")
        lines += [
            f"NBR_SAMPLE {s} live={live} saved={saved} stability={stability} "
            f"advisors={int(s == 'hired')} techs={2 if s in ('hired', 'fired') else 1}",
            f"NBR_DESC {s} \x11YProbe static\x11!, which grants\nPolitical Power Gain: \x11G+17%\x11!.\n END_DESC",
            f"NBR_BOP {s} {name} Modifiers:\nStability: {factor}\n END_RANGE  END_BOP",
        ]
        if s in ("stale", "static", "both", "lag", "settled"):
            lines.append("NBR_IDEA " + s)
        if s in ("dynamic", "both", "lag", "settled"):
            lines.append("NBR_DYNAMIC " + s)
        lines.extend(f"NBR_ARRAY {s} {key}=0" for key in check.GUESSES)
        lines.append(f"NBR_ARRAY {s} modifier@political_power_factor={live}")
        lines.append(f"NBR_INDEX {s} zero={live} one={live}")
        if s == "hired":
            lines += ["NBR_HEAD Leader", "NBR_ADVISOR Minister", "NBR_CHARACTER Minister",
                      "NBR_TECH 0 sample | sample", "NBR_TECH 1 basic_machine_tools | Basic Machine Tools",
                      "NBR_FORMAT fixed \x13prod_eff_cap Production Efficiency Cap: +10.00%\n END_FORMAT"]
    lines.extend(f"NBR_PAGE {i}" for i in range(1, 7))
    values = {"3": "0.18", "5": "0.02"}
    lines.extend(f"NBR_ROW {key} {values.get(key, 0)} {values.get(key, 0)}" for key in IDS)
    lines.append(MARKER)
    prefix = "[01:23:45][1936.01.01.12]: " * 2
    return "\n".join(prefix + x for x in lines).replace("\n", "\r\n")


class CheckTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.log = sample_log()

    def test_replay_recorded_run(self):
        evidence = check.BASE / "evidence"
        report = json.loads(check.read(evidence / "checks.json"))
        raw = gzip.decompress((evidence / "game.log.gz").read_bytes())
        self.assertEqual(sha256(raw).hexdigest(), report["game_log_sha256"])
        log = raw.decode("utf-8-sig").replace("\r\n", "\n")
        failures = []
        actual = check.check_log(log, report["run"]["marker"], IDS, failures)
        check.check_cache(check.PREFIX.sub("", log), failures)
        self.assertEqual(failures, [])
        self.assertEqual(json.loads(json.dumps(actual, default=str)), {k: report[k] for k in actual})

    def test_valid(self):
        errors = []
        report = check.check_log(self.log, MARKER, IDS, errors)
        self.assertEqual(errors, [])
        self.assertEqual(report["rows"], 528)
        self.assertEqual(report["nonzero_rows"], 2)
        self.assertEqual(report["array_checks"], 165)
        self.assertEqual(report["index_pairs"], 11)
        self.assertEqual(report["untranslated_tech_keys"], ["sample"])

    def test_reject_corrupt_observations(self):
        for original, changed in (
            (MARKER, MARKER + "0"),
            (MARKER, MARKER + "\r\n" + MARKER),
            ("NBR_ROW 3 0.18 0.18", "NBR_ROW 3 0.18 0"),
            ("NBR_ROW 3 ", "NBR_ROW 4 "),
            ("NBR_PAGE 6", "NBR_PAGE 4"),
            ("stale live=0.37 saved=0.2", "stale live=0.37 saved=0.37"),
            ("lag live=0.44", "lag live=0.68"),
            ("NBR_DYNAMIC dynamic", "NBR_IDEA dynamic"),
            ("NBR_ARRAY static ideas=0", "NBR_ARRAY static ideas=1"),
            ("NBR_ARRAY dynamic ideas=0", "NBR_ARRAY dynamic country_ideas=0"),
            ("modifier@political_power_factor=0.37", "modifier@political_power_factor=1"),
            ("NBR_INDEX static zero=0.37", "NBR_INDEX static zero=0"),
            ("Stability: -3.00%", "Stability: +11.00%"),
            (" END_DESC", ""),
            ("NBR_CHARACTER Minister", "NBR_CHARACTER Other"),
            ("advisors=1 techs=2", "advisors=0 techs=2"),
            ("NBR_TECH 1 ", "NBR_TECH 0 "),
            ("basic_machine_tools", "other_tech"),
        ):
            with self.subTest(original=original):
                self.assertIn(original, self.log)
                errors = []
                check.check_log(self.log.replace(original, changed, 1), MARKER, IDS, errors)
                self.assertTrue(errors)

    def test_cache_matches_snapshot_before_and_after(self):
        raw = check.PREFIX.sub("", self.log.replace("\r\n", "\n")) + """
NBR_CACHE before advisors=0 techs=1
NBR_CACHE hired advisors=1 techs=2
NBR_CACHE advisor Minister
NBR_CACHE tech sample | sample
NBR_CACHE tech basic_machine_tools | Basic Machine Tools
NBR_META start basic_machine_tools
tech_effect|basic_machine_tools
NBR_META end
NBR_CACHE fired advisors=0 techs=2
"""
        failures = []
        check.check_cache(raw, failures)
        self.assertEqual(failures, [])
        for key in ("CACHE before", "CACHE advisor", "CACHE tech", "META start", "CACHE fired"):
            failures = []
            check.check_cache(raw.replace(key, "missing", 1), failures)
            self.assertTrue(failures)

    def test_unknown_error_is_not_exempted(self):
        failures = []
        errors = check.check_errors("[01:23:45][no_game_date]: incorrect checksum for DLC\n"
                                    "Invalid token for idea_desc", "Unknown localization error", failures)
        self.assertEqual(errors["unrelated"], ["incorrect checksum for DLC"])
        self.assertEqual(len(errors["probe_or_unclassified"]), 2)
        self.assertTrue(failures)

    def test_run_identity_and_restore(self):
        root = Path("runs/probe-test")
        layout = check.read(check.LAYOUT)
        pairs = [(r["id"], r["key"]) for r in json.loads(layout)["records"]]
        effects = "\n".join(f"set_variable = {{ nbv_snapshot_total_{i} = ROOT.modifier@{k} }}"
                            for i, k in pairs)
        event = "\n".join(f'log = "NBR_ROW {i} [?nbv_snapshot_total_{i}|5] [?ROOT.modifier@{k}|5]"'
                          for i, k in pairs) + f'\nlog = "{MARKER}"'
        backup = b'{"gameDataPath":"%USER_DOCUMENTS%/Paradox Interactive/Hearts of Iron IV"}'
        profile = str(root / "profile")
        prepared = dict(marker=MARKER, profile=profile, folder="build", guesses=True,
                        effects_sha256=sha256(effects.encode()).hexdigest())
        launch = dict(profile=profile, marker=MARKER, tag="GER", version="1.20.2.0", pid=42,
                      original_hash=sha256(backup).hexdigest(), changed_hash="b" * 64,
                      playset_hash="c" * 64, started="start", process_start="process")
        result = dict(launch, marker_seen=True, process_stopped=True, launcher_restored=True,
                      user_playset_unchanged=True, restored_before_exit=True, completed=True,
                      dry_run=False, failure=None, finished="end")
        files = {"prepared.json": json.dumps(prepared), "launch.json": json.dumps(launch),
                 "nbr.txt": event, "nbv_effects.txt": effects, check.LAYOUT.name: layout}
        with patch.object(check, "read", side_effect=lambda path: files[path.name]), \
                patch.object(Path, "read_bytes", autospec=True,
                             side_effect=lambda path: backup if path.name.endswith(".json") else effects.encode()):
            for change in ({}, {"pid": 43}, {"marker": MARKER + "0"}, {"launcher_restored": False},
                           {"user_playset_unchanged": False}, {"process_stopped": False}, {"dry_run": True}):
                with self.subTest(change=change):
                    files["result.json"] = json.dumps({**result, **change})
                    failures = []
                    _, ids = check.check_run(root, failures)
                    self.assertEqual(ids, IDS)
                    self.assertEqual(bool(failures), bool(change))


if __name__ == "__main__":
    unittest.main()
