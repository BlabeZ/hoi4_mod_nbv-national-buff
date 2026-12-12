"""Launcher reconciliation fixtures. No installed game or launcher is accessed."""
from contextlib import closing
import copy
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import trace_launcher as launcher


class LauncherTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.user = Path(temp.name).resolve() / "测试 #1 %2f"
        (self.user / "mod").mkdir(parents=True)
        self.db = self.user / "launcher-v2.sqlite"
        self.export = dict(enabled_mods=["mod/a.mod", "mod/b.mod"], disabled_dlcs=[], extra=42)
        for name in ("a", "b", "c"):
            (self.user / f"mod/{name}.mod").write_text(f'name="{name}"', encoding="utf-8")
        self.sql("""
            CREATE TABLE playsets (id, isActive, isRemoved, hasNotApprovedChanges, offDisk, loadOrder);
            CREATE TABLE playsets_mods (playsetId, modId, enabled, position);
            CREATE TABLE mods (id, gameRegistryId, status);
            CREATE TABLE playsets_dlcs (playsetId, dlcId, enabled);
            INSERT INTO playsets VALUES ('one',1,0,0,0,'custom'), ('two',0,0,0,0,'custom');
            INSERT INTO mods VALUES ('m1','mod/a.mod','ready_to_play'),
                ('m2','mod/b.mod','ready_to_play'), ('m3','mod/c.mod','ready_to_play'),
                ('gone','mod/uninstalled.mod','unsubscribed');
            INSERT INTO playsets_mods VALUES ('one','m2',1,7), ('one','m1',1,0),
                ('one','gone',0,1), ('two','m3',1,3);
        """)

    def sql(self, sql):
        with closing(sqlite3.connect(self.db)) as conn:
            conn.executescript(sql)
            conn.commit()

    def resolve(self, state, config=None):
        if config is None:
            config = self.export
        original = copy.deepcopy(config)
        before = {p.name: (p.read_bytes(), p.stat().st_mtime_ns)
                  for p in self.user.glob("launcher-v2.sqlite*")}
        result, actual = launcher.current_playset(self.user, config)
        self.assertEqual(config, original)
        self.assertEqual(before, {p.name: (p.read_bytes(), p.stat().st_mtime_ns)
                                  for p in self.user.glob("launcher-v2.sqlite*")})
        self.assertEqual(actual, state)
        if state != "launcher":
            self.assertIs(result, config)
        else:
            self.assertIsNot(result, config)
            self.assertEqual(result["extra"], 42)
        return result

    def test_missing_database_does_not_create_one(self):
        self.db.unlink()
        self.resolve("export")
        self.assertFalse(self.db.exists())

    def test_order_current_and_enabled_subset(self):
        self.resolve("matched")
        self.sql("UPDATE playsets_mods SET position=8 WHERE modId='m1';")
        self.assertEqual(self.resolve("launcher")["enabled_mods"], ["mod/b.mod", "mod/a.mod"])
        self.sql("UPDATE playsets_mods SET enabled=0 WHERE modId='m2';")
        self.assertEqual(self.resolve("launcher")["enabled_mods"], ["mod/a.mod"])
        self.sql("UPDATE playsets SET isActive=1-isActive;")
        self.assertEqual(self.resolve("launcher")["enabled_mods"], ["mod/c.mod"])

    def test_empty_approved_playset_and_empty_export(self):
        self.assertEqual(self.resolve("launcher", dict(self.export, enabled_mods=[])), self.export)
        self.sql("DELETE FROM playsets_mods WHERE playsetId='one';")
        self.assertEqual(self.resolve("launcher")["enabled_mods"], [])
        self.resolve("matched", dict(self.export, enabled_mods=[]))

    def test_unapproved_or_ambiguous_playsets(self):
        for field in ("isRemoved=1", "hasNotApprovedChanges=1", "offDisk=1", "loadOrder='alphabetical'",
                      "isActive=0", "hasNotApprovedChanges=NULL"):
            with self.subTest(field=field):
                self.sql(f"UPDATE playsets SET {field} WHERE id='one';")
                self.resolve("fallback")
                self.sql("UPDATE playsets SET isActive=1, isRemoved=0, hasNotApprovedChanges=0, "
                         "offDisk=0, loadOrder='custom' WHERE id='one';")
        self.sql("UPDATE playsets SET isActive=1;")
        self.resolve("fallback")

    def test_missing_unready_ambiguous_or_unsafe_mod(self):
        for field in ("enabled=NULL", "enabled=2", "position=NULL", "position=-1", "position=0",
                      "position=0.1", "position='7'"):
            with self.subTest(field=field):
                self.sql(f"UPDATE playsets_mods SET {field} WHERE modId='m2';")
                self.resolve("fallback")
                self.sql("UPDATE playsets_mods SET enabled=1,position=7 WHERE modId='m2';")
        for path in ("mod/missing.mod", "mod/a.mod", "../other.mod", "mod/sub/c.mod",
                     "mod/../c.mod", r"D:\mod\c.mod", "mod/c.txt", "mod/b.mod:unsafe.mod"):
            with self.subTest(path=path):
                with closing(sqlite3.connect(self.db)) as conn:
                    conn.execute("UPDATE mods SET gameRegistryId=? WHERE id='m2'", (path,))
                    conn.commit()
                self.resolve("fallback")
        self.sql(r"UPDATE mods SET gameRegistryId='mod\b.mod' WHERE id='m2';")
        self.resolve("matched")
        self.sql("UPDATE mods SET status='downloading' WHERE id='m2';")
        self.resolve("fallback")
        self.sql("DELETE FROM mods WHERE id='m2';")
        self.resolve("fallback")

    def test_invalid_export_cannot_be_replaced_by_launcher(self):
        for invalid in [{}, [], dict(enabled_mods="mod/a.mod"), dict(enabled_mods=["mod/../a.mod"]),
                        dict(enabled_mods=["mod/a.mod", "mod/A.mod"]), dict(enabled_mods=[None]),
                        dict(enabled_mods=[], disabled_dlcs=[None]), dict(enabled_mods=[], disabled_dlcs={})]:
            with self.subTest(invalid=invalid):
                self.resolve("fallback", invalid)

    def test_exact_disabled_dlc_set_required(self):
        self.sql("INSERT INTO playsets_dlcs VALUES ('two','ignored',0),('one','A',1),('one','B',0);")
        self.resolve("fallback")
        self.resolve("matched", dict(self.export, disabled_dlcs=["B"]))
        self.resolve("fallback", dict(self.export, disabled_dlcs=["A"]))
        self.sql("INSERT INTO playsets_dlcs VALUES ('one','B',1);")
        self.resolve("fallback", dict(self.export, disabled_dlcs=["B"]))

    def test_journal_permissions_and_mid_read_change(self):
        for suffix in ("-wal", "-journal", "-shm"):
            sidecar = self.db.with_name(self.db.name + suffix)
            sidecar.touch()
            with patch.object(launcher.sqlite3, "connect", side_effect=AssertionError("must not open")):
                self.resolve("fallback")
            sidecar.unlink()
        with patch.object(launcher.sqlite3, "connect", side_effect=PermissionError("locked")):
            self.resolve("fallback")
        with patch.object(launcher, "_fingerprint", side_effect=[(1, b"abc"), (1, b"xyz")]):
            self.resolve("fallback")

    def test_missing_schema_views_and_invalid_database(self):
        self.sql("ALTER TABLE mods RENAME TO real_mods;")
        self.resolve("fallback")
        self.sql("CREATE VIEW mods AS SELECT * FROM real_mods;")
        self.resolve("fallback")
        self.db.write_bytes(b"invalid sqlite")
        self.resolve("fallback")

    def test_active_id_is_data_not_sql(self):
        self.sql("""UPDATE playsets SET id='a'' OR 1=1 --' WHERE id='one';
                    UPDATE playsets_mods SET playsetId='a'' OR 1=1 --' WHERE playsetId='one';""")
        self.resolve("matched")


if __name__ == "__main__":
    unittest.main()
