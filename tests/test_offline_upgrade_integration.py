"""Observe the offline CLI in temporary program trees, including interrupted directory switches."""
from __future__ import annotations

from contextlib import redirect_stdout
from io import StringIO
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from benchmarks.offline_upgrade import prepare
from platform_support import symlink_or_skip
from scripts.offline_upgrade import main


class OfflineUpgrade(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.external = self.root / "memory.db"
        self.external.write_bytes(b"private-fixture")
        self.fixture = prepare(self.root)
        self.program = self.fixture.program
        self.marker = self.program / "metadata.yaml"
        self.args = [str(self.fixture.archive), *self.fixture.host, "--confirm-stopped"]
        self.rollback = ["--rollback", "--confirm-stopped"]

    def call(self, expected, *args):
        stdout = StringIO()
        argv = ["offline_upgrade.py", "--installed", str(self.program), *args]
        with redirect_stdout(stdout), patch.object(sys, "argv", argv):
            result = main()
        text = stdout.getvalue()
        self.assertEqual(result, expected, text)
        self.assertNotIn("private-fixture", text)
        self.assertEqual(self.external.read_bytes(), b"private-fixture")
        return text

    def test_migrations_require_separate_confirmation_for_upgrade_and_program_rollback(self):
        for gateway in (False, True):
            with self.subTest(gateway=gateway):
                fixture = prepare(self.root / str(gateway), gateway, changes={
                    "store/migrations.py": "raise RuntimeError('must not execute')",
                })
                self.program = fixture.program
                path = self.program / "store/migrations.py"
                path.write_text("old", encoding="utf-8")
                args = [str(fixture.archive), *fixture.host, "--confirm-stopped"]
                self.assertIn("审计", self.call(3, *args))
                self.assertEqual(path.read_text(), "old")
                if not gateway:
                    self.call(3, str(fixture.archive), "--astrbot-version", "4.24.1",
                              "--confirm-stopped", "--confirm-migration")
                    self.assertEqual(path.read_text(), "old")
                self.call(0, *args, "--confirm-migration")
                self.assertIn("不会恢复数据库", self.call(3, *self.rollback))
                self.assertIn("RuntimeError", path.read_text())
                self.call(0, *self.rollback, "--confirm-migration")
                self.assertEqual(path.read_text(), "old")

    def test_missing_program_after_migration_still_requires_review(self):
        fixture = prepare(self.root / "migrated", changes={"store/migrations.py": "new"})
        self.program = fixture.program
        migration = self.program / "store/migrations.py"
        migration.write_text("old")
        self.call(0, str(fixture.archive), *fixture.host, "--confirm-stopped", "--confirm-migration")
        self.program.rename(self.root / "moved")
        self.assertIn("--confirm-migration", self.call(3, *self.rollback))
        self.call(0, "--rollback", "--confirm-migration")
        self.assertFalse(self.program.exists())
        self.call(0, *self.rollback, "--confirm-migration")
        self.assertEqual(migration.read_text(), "old")
        self.assertEqual((self.root / "moved/store/migrations.py").read_text(), "new")

    def test_failure_restores_program_and_retry_succeeds(self):
        # Patch the port the CLI uses. Some pathlib versions cache os.rename.
        rename = Path.rename

        def interrupted(source, target):
            if Path(target) == self.program and Path(source).name == "program":
                raise PermissionError("private-fixture")
            return rename(source, target)

        with patch.object(Path, "rename", interrupted):
            self.assertIn("已自动恢复", self.call(1, *self.args))
        self.assertEqual(self.marker.read_bytes(), self.fixture.original)
        self.call(0, *self.args)
        self.assertEqual(self.marker.read_bytes(), self.fixture.new)
        self.call(0, *self.rollback)
        self.assertEqual(self.marker.read_bytes(), self.fixture.original)

    def test_restore_when_both_activation_and_immediate_recovery_fail(self):
        rename = Path.rename

        def interrupted(source, target):
            if Path(target) == self.program:
                raise PermissionError("private-fixture")
            return rename(source, target)

        with patch.object(Path, "rename", interrupted):
            self.assertIn("--rollback", self.call(1, *self.args))
        self.assertFalse(self.program.exists())
        self.assertIn("--confirm-migration", self.call(3, "--rollback"))
        self.call(3, *self.rollback)
        self.assertFalse(self.program.exists())
        self.call(0, *self.rollback, "--confirm-migration")
        self.assertEqual(self.marker.read_bytes(), self.fixture.original)

    def test_rollback_failure_leaves_current_program_and_backup_reusable(self):
        self.call(0, *self.args)
        rename = Path.rename

        def interrupted(source, target):
            if Path(source).name == "previous":
                raise OSError("private-fixture")
            return rename(source, target)

        with patch.object(Path, "rename", interrupted):
            self.assertIn("已自动恢复", self.call(1, *self.rollback))
        self.assertEqual(self.marker.read_bytes(), self.fixture.new)
        self.call(0, *self.rollback)
        self.assertEqual(self.marker.read_bytes(), self.fixture.original)

    def test_unreviewed_packages_and_mixed_installation_leave_no_working_files(self):
        before = set(self.root.iterdir())
        self.call(1, str(self.fixture.archive), "--confirm-stopped")
        self.call(3, str(self.fixture.archive), "--astrbot-version", "4.24.1", "--confirm-stopped")
        config = self.program / "config.json"
        config.write_bytes(b"private-fixture")
        self.call(1, *self.args)
        self.assertEqual(config.read_bytes(), b"private-fixture")
        self.assertEqual(self.marker.read_bytes(), self.fixture.original)
        self.assertEqual(set(self.root.iterdir()), before)

    def test_tampered_program_backup_blocks_rollback(self):
        self.call(0, *self.args)
        backup = next(self.root.glob(".*.seekmemory-upgrades/*/previous/metadata.yaml"))
        backup.write_bytes(b"private-fixture")
        self.assertIn("备份与记录不符", self.call(1, *self.rollback))
        self.assertEqual(self.marker.read_bytes(), self.fixture.new)
        self.assertEqual(backup.read_bytes(), b"private-fixture")

    def test_bytecode_from_running_each_version_is_not_treated_as_user_data(self):
        cache = self.program / "app/__pycache__"
        cache.mkdir()
        old = cache / "old.cpython-311.pyc"
        old.write_bytes(b"cache")
        self.call(0, *self.args)
        self.assertFalse(old.exists())
        cache.mkdir()
        (cache / "new.cpython-311.pyc").write_bytes(b"new cache")
        retained = next(self.root.glob(".*.seekmemory-upgrades/*/previous/app/__pycache__/*.pyc"))
        retained.write_bytes(b"changed")
        self.assertIn("备份与记录不符", self.call(1, *self.rollback))
        retained.write_bytes(b"cache")
        self.assertIn("1.0.0-rc.9", self.call(0, *self.rollback))
        self.assertEqual(old.read_bytes(), b"cache")

    def test_program_link_is_not_followed(self):
        link = self.program / "services/other.py"
        symlink_or_skip(self, link, self.external)
        self.assertIn("链接", self.call(1, *self.args))
        self.assertTrue(link.is_symlink())
        self.assertEqual(self.marker.read_bytes(), self.fixture.original)

    def test_hard_link_is_not_replaced(self):
        os.link(self.external, self.program / "app/local.py")
        self.assertIn("硬链接", self.call(1, *self.args))
        self.assertEqual(self.marker.read_bytes(), self.fixture.original)
