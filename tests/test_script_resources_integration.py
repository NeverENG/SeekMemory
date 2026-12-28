"""Check offline script cleanup and preserved output after failed publication.

验证离线脚本清理及发布失败后原产物保留。
"""

from __future__ import annotations

from contextlib import closing, redirect_stderr, redirect_stdout
import io
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import bootstrap_persona, snapshot_db
from store import open_store


class ScriptResourcesTest(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)

    def test_failed_snapshot_preserves_previous_file_and_same_path_is_rejected(self):
        source, output = self.root / "source.db", self.root / "backup.db"
        with closing(sqlite3.connect(source)) as conn, conn:
            conn.execute("CREATE TABLE evidence (value TEXT)")
            conn.execute("INSERT INTO evidence VALUES ('kept')")
        snapshot_db.snapshot(str(source), str(output))
        previous = output.read_bytes()
        with self.assertRaises(FileExistsError):
            snapshot_db.snapshot(str(source), str(output))
        fresh = self.root / "another.db"
        with patch.object(snapshot_db.os, "link", side_effect=OSError("publish failed")):
            with self.assertRaises(OSError):
                snapshot_db.snapshot(str(source), str(fresh))
        self.assertFalse(fresh.exists())
        self.assertEqual(output.read_bytes(), previous)
        self.assertEqual(list(self.root.glob(".*.tmp")), [])
        with self.assertRaises(ValueError):
            snapshot_db.snapshot(str(source), str(source))
        with closing(sqlite3.connect(output)) as conn:
            self.assertEqual(conn.execute("SELECT value FROM evidence").fetchone()[0], "kept")

    def test_orphaned_journals_are_not_replayed_or_deleted(self):
        source = self.root / "source.db"
        sqlite3.connect(source).close()
        for suffix in ("-wal", "-shm", "-journal"):
            output = self.root / ("snapshot" + suffix + ".db")
            journal = Path(str(output) + suffix)
            journal.write_bytes(b"orphan")
            with self.assertRaises(FileExistsError):
                snapshot_db.snapshot(str(source), str(output))
            self.assertFalse(output.exists())
            self.assertEqual(journal.read_bytes(), b"orphan")

    def test_crashed_destination_is_untouched_and_fresh_snapshot_contains_source_wal(self):
        source, stale, fresh = (self.root / name for name in ("source.db", "old.db", "fresh.db"))
        subprocess.run([sys.executable, "-c", """
import os, sqlite3, sys
db = sqlite3.connect(sys.argv[1])
db.execute("PRAGMA journal_mode=WAL")
db.execute("CREATE TABLE evidence(value)")
db.execute("INSERT INTO evidence VALUES ('stale')")
db.commit()
os._exit(0)
""", str(stale)], timeout=15, check=True)
        old = {p: p.read_bytes() for p in self.root.glob("old.db*")}
        self.assertIn(Path(str(stale) + "-wal"), old)
        with closing(sqlite3.connect(source)) as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("CREATE TABLE evidence(value)")
            db.execute("INSERT INTO evidence VALUES ('fresh')")
            db.commit()
            with self.assertRaises(FileExistsError):
                snapshot_db.snapshot(str(source), str(stale))
            snapshot_db.snapshot(str(source), str(fresh))
        self.assertEqual(old, {p: p.read_bytes() for p in self.root.glob("old.db*")})
        with closing(sqlite3.connect(fresh)) as db:
            self.assertEqual(db.execute("SELECT value FROM evidence").fetchall(), [("fresh",)])
            self.assertEqual(db.execute("PRAGMA integrity_check").fetchall(), [("ok",)])

    def test_verification_failure_or_late_journal_blocks_publication(self):
        source = self.root / "source.db"
        output = self.root / "fresh.db"
        sqlite3.connect(source).close()
        with patch.object(snapshot_db, "verify_snapshot", side_effect=sqlite3.DatabaseError):
            with self.assertRaises(sqlite3.DatabaseError):
                snapshot_db.snapshot(str(source), str(output))
        self.assertFalse(output.exists())
        journal = Path(str(output) + "-wal")
        with patch.object(snapshot_db, "verify_snapshot", side_effect=lambda db: journal.write_bytes(b"late")):
            with self.assertRaises(FileExistsError):
                snapshot_db.snapshot(str(source), str(output))
        self.assertFalse(output.exists())
        self.assertEqual(journal.read_bytes(), b"late")
        self.assertEqual(list(self.root.glob(".*.tmp")), [])

    def test_destination_open_failure_closes_snapshot_source_connection(self):
        source, output = self.root / "source.db", self.root / "backup.db"
        sqlite3.connect(source).close()
        connect = sqlite3.connect
        opened = []

        def fail_second(*args, **kwargs):
            if opened:
                raise OSError("destination unavailable")
            conn = connect(*args, **kwargs)
            opened.append(conn)
            return conn

        with patch.object(snapshot_db.sqlite3, "connect", side_effect=fail_second):
            with self.assertRaises(OSError):
                snapshot_db.snapshot(str(source), str(output))
        with self.assertRaises(sqlite3.ProgrammingError):
            opened[0].execute("SELECT 1")
        self.assertFalse(output.exists())

    def test_persona_script_closes_store_after_success_and_failure(self):
        seed = self.root / "persona.json"
        seed.write_text(json.dumps({"id": "fixture"}), encoding="utf-8")
        for failed in (False, True):
            db = open_store(":memory:")
            with patch.object(bootstrap_persona, "Store", return_value=db), patch.object(
                bootstrap_persona.ManagementService, "bootstrap_persona",
                side_effect=ValueError("invalid") if failed else None, return_value={"id": "fixture"},
            ), redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                status = bootstrap_persona.main(["--db", "unused", "--file", str(seed)])
            self.assertEqual(status, int(failed))
            with self.assertRaises(sqlite3.ProgrammingError):
                db.conn.execute("SELECT 1")


if __name__ == "__main__":
    unittest.main()
