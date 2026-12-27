"""Test user-service operations and profile ownership in a temporary home."""
import os
from pathlib import Path
import plistlib
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from scripts import gateway_manager as manager


class GatewayManagement(unittest.TestCase):
    def setUp(self):
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        self.home = Path(home.name).resolve()
        env = patch.dict(os.environ, HOME=str(self.home), USERPROFILE=str(self.home),
                         DSH_HOME=str(self.home / ".dsh"), XDG_CONFIG_HOME=str(self.home / ".config"))
        env.start()
        self.addCleanup(env.stop)
        self.folder = self.home / 'memory $A %u "local"'

    @patch("scripts.gateway_manager.subprocess.run")
    def test_systemd_manages_only_own_unit(self, run):
        with patch.object(sys, "platform", "linux"):
            unit = manager.service_file()
            manager.service(self.folder, True)
            self.assertIn('%%u', unit.read_text())
            self.assertIn('$$A', unit.read_text())
            self.assertIn('enable', run.call_args_list[-1].args[0])
            with self.assertRaises(SystemExit):
                manager.service(self.home, False)
            manager.service(self.folder, False)
            self.assertFalse(unit.exists())
            unit.write_text("unrelated service")
            with self.assertRaises(SystemExit):
                manager.service(self.folder, True)
            self.assertEqual(unit.read_text(), "unrelated service")

    @patch("scripts.gateway_manager.subprocess.run")
    def test_launch_agent(self, run):
        with patch.object(sys, "platform", "darwin"):
            unit = manager.service_file()
            manager.service(self.folder, True)
            job = plistlib.loads(unit.read_bytes())
            self.assertTrue(job["RunAtLoad"])
            self.assertEqual(job["ProgramArguments"][-1], str(self.folder))
            self.assertIn("bootstrap", run.call_args.args[0])
            manager.service(self.folder, False)
            self.assertFalse(unit.exists())

    @patch("builtins.input", return_value="3")
    def test_menu_uses_only_available_profile(self, prompt):
        folder = self.home / ".dsh/profiles/web"
        folder.mkdir(parents=True)
        (folder / "package.json").write_text("{}")
        self.assertEqual(manager.menu(), ["--connect-dsh", "web", "--enable-autostart"])
        prompt.assert_called_once()

    def test_optional_node_version_probe_is_bounded(self):
        with patch.object(manager.subprocess, "run", side_effect=subprocess.TimeoutExpired("node", 2)) as run:
            self.assertFalse(manager.node_for_dsh())
            run.assert_called_once_with(["node", "--version"], capture_output=True, timeout=2, check=True)

    def test_status_recovers_if_node_disappears_after_version_check(self):
        with patch.object(manager, "node_for_dsh", return_value=True), \
             patch.object(manager.subprocess, "run", side_effect=PermissionError), \
             patch("scripts.gateway_doctor.gateway_status", return_value=1) as fallback:
            self.assertEqual(manager.status(self.folder, False), 1)
            fallback.assert_called_once_with(self.folder)

    def test_setup_hint_is_bounded_and_does_not_read_profile_contents(self):
        self.assertEqual(manager.dsh_setup(), "none")
        home = manager.profile_root() / "private-example"
        home.mkdir(parents=True)
        (home / "package.json").write_text("not JSON")
        self.assertEqual(manager.dsh_setup(), "single")
        link = home / "node_modules/dsh-seekmemory"
        link.parent.mkdir()
        link.mkdir()
        self.assertEqual(manager.dsh_setup(), "unknown")
        link.rmdir()
        if os.name == "posix":
            link.symlink_to(self.home / "missing")
            self.assertEqual(manager.dsh_setup(), "unknown")
            link.unlink()
            link.symlink_to(manager.DSH)
            self.assertEqual(manager.dsh_setup(), "linked")
        other = home.with_name("other")
        other.mkdir()
        (other / "package.json").touch()
        self.assertEqual(manager.dsh_setup(), "multiple")
        with patch("scripts.gateway_manager.os.scandir", side_effect=PermissionError):
            self.assertEqual(manager.dsh_setup(), "unknown")

    def test_dashboard_stops_scanning_large_profile_roots(self):
        root = manager.profile_root()
        root.mkdir(parents=True)
        for index in range(65):
            (root / str(index)).touch()
        self.assertEqual(manager.dsh_setup(), "unknown")

    def test_discovery_does_not_guess(self):
        for name in ("web", "desktop", ".hidden"):
            folder = self.home / ".dsh/profiles" / name
            folder.mkdir(parents=True)
            (folder / "package.json").write_text("{}")
        self.assertEqual(manager.profiles(), ["desktop", "web"])
        with self.assertRaises(SystemExit):
            manager.select_profile("")
        self.assertEqual(manager.select_profile("web"), "web")
