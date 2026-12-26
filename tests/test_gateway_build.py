"""Dashboard startup preflight with disposable sources and a fake pnpm boundary."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from scripts import gateway_manager as manager


def bundle(folder, name):
    (folder / "assets").mkdir(parents=True, exist_ok=True)
    for item in (f"assets/{name}.js", "assets/base.css", "LICENSES.md", "ASSET-LICENSES.txt"):
        (folder / item).write_text("asset")
    (folder / "index.html").write_text(
        f'<script src="./assets/{name}.js"></script><link href="./assets/base.css">')


class DashboardBuild(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.ui = self.root / "dashboard"
        self.output = self.root / "pages/memory"
        (self.ui / "src").mkdir(parents=True)
        (self.ui / "package.json").write_text("{}")
        vite = self.ui / "node_modules/.bin/vite"
        vite.parent.mkdir(parents=True)
        vite.touch()
        bundle(self.output, "old")
        root = patch.object(manager, "ROOT", self.root)
        root.start()
        self.addCleanup(root.stop)
        self.commands = []

    def build(self, args, **kwargs):
        self.commands.append(args[1])
        if "--outDir" in args:
            bundle(Path(args[-1]), "new")

    def stale(self):
        os.utime(self.output / "index.html", (1, 1))
        os.utime(self.ui / "package.json", (1, 1))

    def test_fresh_and_prebuilt_installations_need_no_package_manager(self):
        with patch.object(subprocess, "run", side_effect=AssertionError):
            manager.ensure_dashboard()
            self.ui.rename(self.root / "elsewhere")
            manager.ensure_dashboard()

    def test_source_changes_publish_once_and_keep_old_chunks(self):
        self.stale()
        with patch.object(subprocess, "run", self.build):
            manager.ensure_dashboard()
            manager.ensure_dashboard()
        self.assertEqual(self.commands, ["build"])
        self.assertTrue((self.output / "assets/old.js").exists())
        self.assertIn("new.js", (self.output / "index.html").read_text())

    def test_dependency_change_installs_before_build(self):
        self.stale()
        (self.ui / "pnpm-lock.yaml").touch()
        with patch.object(subprocess, "run", self.build):
            manager.ensure_dashboard()
        self.assertEqual(self.commands, ["install", "build"])

    def test_missing_entry_chunk_is_repaired(self):
        (self.output / "assets/old.js").unlink()
        with patch.object(subprocess, "run", self.build):
            manager.ensure_dashboard()
        self.assertTrue((self.output / "assets/new.js").exists())
        self.assertEqual(self.commands, ["build"])

    def test_incomplete_prebuilt_without_sources_stops_before_install(self):
        self.ui.rename(self.root / "elsewhere")
        (self.output / "LICENSES.md").unlink()
        with patch.object(subprocess, "run", side_effect=AssertionError), self.assertRaises(SystemExit):
            manager.ensure_dashboard()

    def test_failed_compiler_leaves_existing_page_available(self):
        self.stale()
        error = subprocess.CalledProcessError(1, ["pnpm", "build"])
        with patch.object(subprocess, "run", side_effect=error), self.assertRaises(SystemExit):
            manager.ensure_dashboard()
        self.assertIn("old.js", (self.output / "index.html").read_text())
        self.assertTrue((self.output / "assets/old.js").is_file())

    def test_incomplete_build_preserves_existing_page(self):
        self.stale()
        with patch.object(subprocess, "run"), self.assertRaises(SystemExit):
            manager.ensure_dashboard()
        self.assertIn("old.js", (self.output / "index.html").read_text())
