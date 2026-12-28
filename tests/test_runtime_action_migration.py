"""Compatibility checks for the action extension to runtime_episodes."""

from __future__ import annotations

import os
import sqlite3
import sys
import tempfile
import unittest

sys_path = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if sys_path not in sys.path:
    sys.path.insert(0, sys_path)

from store import open_store


class RuntimeActionMigrationTest(unittest.TestCase):
    def test_session_run_upgrade_preserves_existing_rows_and_scopes_replay(self) -> None:
        with tempfile.TemporaryDirectory() as root:
            path = os.path.join(root, "memory.db")
            db = open_store(path)
            try:
                conn = db.database.conn
                conn.execute("DROP INDEX idx_runtime_episodes_run")
                conn.execute(
                    "CREATE UNIQUE INDEX idx_runtime_episodes_run ON runtime_episodes(run_id) "
                    "WHERE run_id <> '' AND action_id IS NULL"
                )
                db.runtime_episodes.append({"id": "old", "session_id": "first", "run_id": "local"})
                old = db.runtime_episodes.list("first")
            finally:
                db.close()

            for cycle in range(2):
                db = open_store(path)
                try:
                    episodes = db.runtime_episodes
                    episodes.append({"id": f"dup-{cycle}", "session_id": "first", "run_id": "local"})
                    episodes.append({"id": f"new-{cycle}", "session_id": "second", "run_id": "local"})
                    self.assertEqual(episodes.list("first"), old)
                    self.assertEqual([r["id"] for r in episodes.list("second")], ["new-0"])
                finally:
                    db.close()

    def test_failed_reindex_keeps_previous_index_and_history(self) -> None:
        with tempfile.TemporaryDirectory() as root:
            path = os.path.join(root, "memory.db")
            db = open_store(path)
            try:
                conn = db.database.conn
                conn.execute("DROP INDEX idx_runtime_episodes_run")
                conn.execute("CREATE INDEX idx_runtime_episodes_run ON runtime_episodes(run_id)")
                # Simulate a damaged legacy database. Never delete duplicates to force migration.
                for i in range(2):
                    db.runtime_episodes.append({"id": f"old-{i}", "session_id": "s", "run_id": "r"})
            finally:
                db.close()
            with self.assertRaises(sqlite3.IntegrityError):
                open_store(path)
            conn = sqlite3.connect(path)
            try:
                self.assertEqual(conn.execute("SELECT COUNT(*) FROM runtime_episodes").fetchone()[0], 2)
                self.assertEqual([r[2] for r in conn.execute("PRAGMA index_info(idx_runtime_episodes_run)")],
                                 ["run_id"])
            finally:
                conn.close()

    def test_legacy_episode_rows_survive_action_metadata_migration(self) -> None:
        path = os.path.join(tempfile.mkdtemp(prefix="seekmem_migration_"), "memory.db")
        connection = sqlite3.connect(path)
        connection.execute(
            "CREATE TABLE runtime_episodes ("
            "id TEXT PRIMARY KEY, at TEXT NOT NULL, session_id TEXT NOT NULL, "
            "decision TEXT NOT NULL DEFAULT '', reason TEXT NOT NULL DEFAULT '', "
            "action TEXT NOT NULL DEFAULT '', delivered INTEGER NOT NULL DEFAULT 0, "
            "response_chars INTEGER NOT NULL DEFAULT 0, tool_calls TEXT NOT NULL DEFAULT '[]', "
            "outcome TEXT NOT NULL DEFAULT '', error TEXT NOT NULL DEFAULT '', "
            "user_source_id TEXT NOT NULL DEFAULT '', assistant_source_id TEXT NOT NULL DEFAULT '', "
            "run_id TEXT NOT NULL DEFAULT '')"
        )
        connection.execute(
            "INSERT INTO runtime_episodes(id, at, session_id, decision, reason, "
            "action, delivered, outcome, run_id) "
            "VALUES('old-episode', '2026-10-01T00:00:00+00:00', 's1', "
            "'reply', 'mention', 'reply', 1, 'ok', 'run-old')"
        )
        connection.commit()
        connection.close()

        db = open_store(path)
        try:
            columns = {
                row[1] for row in db.database.conn.execute(
                    "PRAGMA table_info(runtime_episodes)"
                )
            }
            self.assertTrue({"action_id", "action_kind", "action_status", "attempt"} <= columns)
            row = db.runtime_episodes.list("s1")[0]
            self.assertEqual(row["id"], "old-episode")
            self.assertEqual(row["run_id"], "run-old")
            self.assertIsNone(row["action_id"])
            self.assertEqual(row["action_status"], "")
            self.assertEqual(row["attempt"], 1)
            indexes = {
                item["name"] for item in db.database.conn.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'index'"
                )
            }
            self.assertIn("idx_runtime_episodes_action_terminal", indexes)
            triggers = {
                item["name"] for item in db.database.conn.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'trigger'"
                )
            }
            self.assertIn("trg_runtime_action_no_attempt_after_terminal", triggers)
        finally:
            db.close()


if __name__ == "__main__":
    unittest.main()
