"""In-memory regression tests for the discovery log checker."""
from hashlib import sha256
from pathlib import Path
import unittest
from unittest.mock import patch

from check_discovery import (check_order, compare, comparisons, path_comparisons, replay,
                             verify_completion, verify_reader)
from compare_band import _files, fixture_roots, pack_dirs
from probe_discovery import RANGE, SURVEY


def trial(order="ab", mixed=False, winner=None):
    roles = "normal hidden absent synced shared dyn off reg noise".split()
    packs = {p: {r: f"nbd_{p}_{r}" for r in roles} for p in "ab"}
    marker = "NBR_DONE_" + order * 16
    meta = dict(keys=packs, order=order, marker=marker,
                reader_sha256=sha256((RANGE + SURVEY).encode()).hexdigest())
    names = ["nbd_range_first", "non_fixture_key"]
    names += [packs[p][r] for p in "ab" for r in ("normal", "hidden", "absent")]
    names += [packs[winner or order[-1]]["shared"]]
    if mixed:
        meta["control_flag"] = "nbd_flag_control"
        names += ["nbd_with_flag", meta["control_flag"], packs["a"]["dyn"], packs["a"]["off"]]
    rows = ["NBD_PHASE base 0.15000", "NBD_PHASE owned 0.23000", "NBD_DYN owned unrelated 0",
            f"NBD_RANGE 40 {40 + len(names)} {len(names)}"]
    rows.extend(f"NBD_NAME {i} {name}" for i, name in enumerate(names, 40))
    rows.extend(["NBD_PHASE partial 0.19000", "NBD_PHASE clear 0.15000", marker, "NBD_CLICK valid 0.15000"])
    stamp = "[16:04:05][1936.01.01.12]: "
    return "\r\n".join(stamp * 2 + row for row in rows), meta


def system(order):
    rows = ["Active Mod Count: 4", *(f"Active Mod: Discovery {p}" for p in order),
            "Active Mod: fixture", "Active Mod: light"]
    return "\r\n".join("[16:03:21][no_game_date]: " + row for row in rows)


def report_for(order, listing, winner, mixed=False, swap=False):
    log, meta = trial(order, mixed, winner)
    if swap:
        meta["pack_dirs"] = {"a": "b", "b": "a"}
    report, _ = replay(log, meta)
    report.update(check_order(report, system(listing)))
    report["fixture_content"] = {"files": 1, "sha256": "mixed" if mixed else "default"}
    report.update(run=dict(marker=meta["marker"], version="1"), reader_sha256=meta["reader_sha256"])
    return report


class DiscoveryTest(unittest.TestCase):
    def test_interval_and_non_fixture_names(self):
        report, keys = replay(*trial())
        self.assertEqual(report["distinct"], 9)
        self.assertEqual(report["packs"]["a"]["absent"]["index"], 44)
        self.assertEqual(report["shared_winner"], "b")
        self.assertIsNone(report["packs"]["a"]["shared"]["index"])
        self.assertIsNone(report["packs"]["b"]["dyn"]["index"])
        self.assertEqual(keys[41], "non_fixture_key")
        self.assertNotIn("non_fixture_key", str(report))

    def test_refuse_broken_or_stale_rows(self):
        log, meta = trial()
        for old, new in [
            ("40 49 9", "40 50 9"), ("40 49 9", "40 49 8"),
            ("NBD_NAME 44", "NBD_NAME 43"), ("NBD_NAME 44", "lost"),
            ("non_fixture_key", "nbd_range_first"), ("non_fixture_key", "nbd_range_last"),
            ("non_fixture_key", ""), ("non_fixture_key", "nbd_b_synced"),
            ("nbd_b_shared", "no_shared_marker"), ("non_fixture_key", "nbd_a_shared"),
            ("nbd_a_absent", "other"), ("base 0.15000", "base 0.14000"),
            ("0.23000", "0.22000"), ("0.19000", "0.20000"), ("clear", "partial"),
            (meta["marker"], meta["marker"] + "\n" + meta["marker"]),
            (meta["marker"], "NBR_DONE_" + "b" * 32)
        ]:
            with self.subTest(old=old, new=new), self.assertRaises(ValueError):
                replay(log.replace(old, new), meta)

    def test_reader_independent_of_fixture_keys(self):
        _, meta = trial("ba", mixed=True)
        reader = "nbd_reader = {\n" + RANGE + SURVEY + "}\n"
        verify_reader(reader, meta)
        for name in ("nbd_flag_control", "nbd_b_synced", "NBD_A_ABSENT"):
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, "literal test key"):
                verify_reader(reader + name, meta)
        with self.assertRaisesRegex(ValueError, "reader mismatch"):
            verify_reader(reader.replace("400", "350"), meta)
        meta["reader_sha256"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "reader mismatch"):
            verify_reader(reader, meta)

    def test_mixed_flags_and_reversed_order(self):
        first = report_for("ab", "ab", "b")
        second = report_for("ba", "ba", "a", mixed=True)
        result = compare(first, second)
        self.assertTrue(result["requested_reversed"] and result["system_reversed"] and result["winner_changed"])
        self.assertFalse(result["warnings"])
        self.assertEqual(result["row_delta"], 4)
        self.assertEqual(result["roles_with_index_change"], ["a.shared", "a.dyn", "a.off", "b.shared"])
        self.assertEqual(second["controls"]["flag"]["index"], 50)
        with self.assertRaises(ValueError):
            compare(first, first)
        second["run"]["marker"] = first["run"]["marker"]
        with self.assertRaises(ValueError):
            compare(first, second)

    def test_requested_reversal_does_not_establish_precedence(self):
        first = report_for("ab", "ab", "b")
        second = report_for("ba", "ab", "b", mixed=True)
        self.assertEqual(second["requested_order"], "ba")
        self.assertEqual(second["system_order"], "ab")
        self.assertEqual(second["shared_winner"], "b")
        self.assertEqual(len(second["warnings"]), 2)
        result = compare(first, second)
        self.assertTrue(result["requested_reversed"])
        self.assertFalse(result["system_reversed"])
        self.assertFalse(result["winner_changed"])
        self.assertEqual(len(result["warnings"]), 2)
        independent = report_for("ab", "ab", "a")
        self.assertEqual(independent["shared_winner"], "a")
        self.assertEqual(len(independent["warnings"]), 2)
        for listing in ("a", "aa", "bc"):
            with self.subTest(listing=listing), self.assertRaises(ValueError):
                check_order(first, system(listing))

    def test_offline_override_only_for_observed_collision(self):
        def fake_files(folder, pattern):
            return [folder / "nbd_shared.txt", folder / "other.txt"]

        with patch.object(Path, "glob", autospec=True, side_effect=fake_files):
            for order in ("ab", "ba"):
                for winner in ("a", "b"):
                    roots = [(label, Path(label)) for label in order]
                    chosen, overrides = _files(roots, "ideas", shared=winner)
                    self.assertEqual(chosen["nbd_shared.txt"][0], winner)
                    self.assertEqual(chosen["other.txt"][0], order[-1])
                    self.assertIn(dict(file="nbd_shared.txt", previous=order.replace(winner, ""),
                                       winner=winner), overrides)

    def test_third_run_uses_display_names_and_original_baseline(self):
        first = report_for("ab", "ab", "b")
        second = report_for("ba", "ab", "b", mixed=True)
        third = report_for("ba", "ba", "a")
        third["run"]["marker"] = "NBR_DONE_" + "c" * 32
        third["pack_names"] = {"a": "Discovery 2 a", "b": "Discovery 1 b"}
        with self.assertRaises(ValueError):
            check_order(third, system("ba"))
        renamed = system("ba").replace("Discovery b", "Discovery 1 b").replace("Discovery a", "Discovery 2 a")
        third.update(check_order(third, renamed))
        runs = {"d1": first, "d2": second, "d4": third}
        result = comparisons(runs)
        self.assertEqual(set(result), {"d2", "d4"})
        self.assertTrue(result["d2"]["same_pack_names"])
        self.assertFalse(result["d2"]["winner_changed"])
        self.assertFalse(result["d4"]["same_pack_names"])
        self.assertTrue(result["d4"]["system_reversed"])
        self.assertTrue(result["d4"]["same_test_keys"])
        self.assertTrue(result["d4"]["winner_changed"])
        self.assertFalse(result["d4"]["same_indexed_names"])
        self.assertEqual(result["d4"]["row_delta"], 0)
        third["run"]["marker"] = second["run"]["marker"]
        with self.assertRaises(ValueError):
            comparisons(runs)

    def test_reversed_listing_with_unchanged_band(self):
        first = report_for("ab", "ab", "b")
        second = report_for("ba", "ba", "b")
        comparison = compare(first, second)
        self.assertTrue(comparison["same_indexed_names"])
        self.assertTrue(comparison["system_reversed"])
        self.assertFalse(comparison["winner_changed"])
        self.assertTrue(any("system.log" in warning for warning in comparison["warnings"]))

    def test_swapped_roots_map_back_to_logical_labels(self):
        run = Path("isolated")
        meta = dict(mods=["mod/light.mod", "mod/fixture.mod", "mod/a.mod", "mod/b.mod"],
                    pack_dirs={"a": "b", "b": "a"}, folder="light")
        roots = list(fixture_roots(run, meta))
        self.assertEqual(roots, [("light", Path("light")), ("fixture", run / "fixture"),
                                 ("b", run / "a"), ("a", run / "b")])
        for bad in ({"a": "a"}, {"a": "a", "b": "a"}, {"a": "../", "b": "b"}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                pack_dirs({"pack_dirs": bad})

    def test_swapped_paths_require_unchanged_scripts(self):
        before = report_for("ba", "ba", "b")
        after = report_for("ba", "ba", "a", swap=True)
        after["run"]["marker"] = "NBR_DONE_" + "d" * 32
        self.assertEqual(after["requested_mod_files"], ["mod/a.mod", "mod/b.mod"])
        self.assertEqual(after["shared_directory"], "b")
        runs = {"d4": before, "d5": after}
        changes = path_comparisons(runs)["d4 vs d5"]
        self.assertTrue(changes["pack_dirs_changed"])
        self.assertTrue(changes["same_winning_directory"])
        self.assertTrue(changes["winner_changed"])
        self.assertTrue(changes["same_except_shared_name"])
        self.assertFalse(changes["same_indexed_names"])
        after["fixture_content"]["sha256"] = "other"
        with self.assertRaisesRegex(ValueError, "fixture payload changed"):
            path_comparisons(runs)

    def test_marker_and_ui_completion(self):
        marker = trial()[1]["marker"]
        launch = dict(profile="isolated", version="1", tag="GER", pid=1, started="start",
                      process_start="start", original_hash="x", changed_hash="y", playset_hash="z",
                      ui_review=False, marker=marker)
        result = dict(launch, marker_seen=True, process_stopped=True, completed=True, failure=None,
                      launcher_restored=True, restored_before_exit=True, user_playset_unchanged=True,
                      dry_run=False, review_done=False)
        verify_completion(launch, result, marker)
        for field, value in [("marker_seen", False), ("pid", 2), ("process_stopped", False),
                             ("launcher_restored", False), ("dry_run", True), ("failure", "timeout")]:
            with self.subTest(field=field), self.assertRaises(ValueError):
                verify_completion(launch, {**result, field: value}, marker)
        for empty in (None, ""):
            launch.update(ui_review=True, marker=empty)
            result.update(ui_review=True, marker=empty, marker_seen=False, review_done=True)
            verify_completion(launch, result, marker)
            with self.assertRaises(ValueError):
                verify_completion(launch, dict(result, review_done=False), marker)


if __name__ == "__main__":
    unittest.main()
