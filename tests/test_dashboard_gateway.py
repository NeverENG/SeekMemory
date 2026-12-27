"""Exercise the real console and gateway against one temporary owner."""
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import webbrowser
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler
from unittest.mock import patch

from adapters.local_http import LocalHTTPServer
from adapters.loopback.runtime import APP_VERSION
from scripts.gateway_dashboard import DashboardUnavailable, launch_url, open_browser


class DashboardGatewayTest(unittest.TestCase):
    def test_browser_failure_shows_terminal_recovery_without_ticket(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            folder = Path(d)
            with self.assertRaises(FileNotFoundError):
                open_browser(folder)
            for failure in (None, OSError("PRIVATE_SENTINEL"), webbrowser.Error("PRIVATE_SENTINEL")):
                with (
                    self.subTest(error=type(failure).__name__),
                    patch("scripts.gateway_dashboard.launch_url", return_value="#launch=PRIVATE_SENTINEL"),
                    patch("webbrowser.open", return_value=False, side_effect=failure),
                    patch("sys.stdout", new_callable=io.StringIO) as output,
                ):
                    open_browser(folder)
                    for flag in ("--status", "--watch", "--panel", "--data-dir"):
                        self.assertIn(flag, output.getvalue())
                    self.assertNotIn("PRIVATE_SENTINEL", output.getvalue())
            with (
                patch("scripts.gateway_dashboard.launch_url", return_value="fixture"),
                patch("webbrowser.open", side_effect=KeyboardInterrupt),
                self.assertRaises(KeyboardInterrupt),
            ):
                open_browser(folder)

    def test_unrelated_listener_receives_no_credentials_or_launch_ticket(self) -> None:
        anonymous = []

        class OtherService(BaseHTTPRequestHandler):
            def do_GET(self):
                anonymous.append(self.path == "/api/activity" and not self.headers.get("Authorization"))
                self.send_response(302)
                self.send_header("Location", "/other")
                self.end_headers()

            def log_message(self, *_args):
                pass

        with tempfile.TemporaryDirectory() as folder, LocalHTTPServer(("127.0.0.1", 0), OtherService) as server:
            root = Path(folder)
            (root / "runtime.json").write_text("{}")
            (root / ".dashboard.json").write_text(json.dumps({"port": server.server_port, "token": "a" * 43}))
            worker = threading.Thread(target=server.serve_forever, daemon=True)
            worker.start()
            try:
                with patch("webbrowser.open") as browser, self.assertRaises(DashboardUnavailable):
                    open_browser(root, before_launch=lambda: self.fail("must not start setup"))
                browser.assert_not_called()
                self.assertEqual(anonymous, [True])
            finally:
                server.shutdown()
                worker.join(timeout=3)

    def test_shared_worker_and_one_use_login(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            child = subprocess.Popen([sys.executable, "-IBS", "scripts/start_gateway.py", "--data-dir", d], env={**os.environ, "DSH_HOME": d},
                                     stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
            try:
                for _ in range(200):
                    if (root / ".dashboard.json").exists():
                        break
                    if child.poll() is not None:
                        self.fail(child.stdout.read().decode())
                    time.sleep(.05)
                meta = json.loads((root / ".dashboard.json").read_text())
                gw = json.loads((root / "runtime.json").read_text())
                base, ticket = launch_url(root).split("#launch=")
                if os.name == "posix":
                    self.assertEqual((root / ".dashboard.json").stat().st_mode & 0o077, 0)

                def call(path, token="", body=None, endpoint=meta, origin=base.rstrip("/"), code=200):
                    conn = HTTPConnection("127.0.0.1", endpoint["port"], timeout=5)
                    try:
                        conn.request("GET" if body is None else "POST", path,
                                     None if body is None else json.dumps(body), {
                                         "Authorization": "Bearer " + token, "Origin": origin,
                                         "X-SeekMemory-Platform": "dsh", "Content-Type": "application/json"})
                        response = conn.getresponse()
                        self.assertEqual(response.status, code, path)
                        return json.loads(response.read())
                    finally:
                        conn.close()

                call("/api/manage/status", gw["token"], code=401)
                call("/api/launch", ticket, {}, origin="http://example.org", code=403)
                call("/api/launch", "invalid", {}, code=401)
                with patch("scripts.gateway_dashboard.time.time", return_value=time.time() - 60):
                    expired = launch_url(root).split("#launch=")[1]
                call("/api/launch", expired, {}, code=401)
                token = call("/api/launch", ticket, {})["token"]
                call("/api/launch", ticket, {}, code=401)
                self.assertNotEqual(token, gw["token"])
                call("/api/activity", code=401)
                self.assertEqual(call("/api/activity", token)["dshSetup"], "none")
                profile = root / "profiles/private-sentinel"
                profile.mkdir(parents=True)
                (profile / "package.json").touch()
                idle = call("/api/activity", token)
                self.assertEqual(idle["appVersion"], APP_VERSION)
                self.assertEqual(idle["dshSetup"], "single")
                self.assertNotIn("private-sentinel", str(idle))
                self.assertTrue(call("/api/manage/status", token)["ready"])
                call("/persona", gw["token"], {"text": "demo"}, gw)
                persona = call("/api/manage/status", token)["persona"]
                self.assertEqual(persona["text"], "demo")
                call("/capture", gw["token"], {"text": "synthetic"}, gw)
                activity = call("/api/activity", token)
                self.assertNotIn("dshSetup", activity)
                self.assertEqual(activity["pending"], 1)
                self.assertEqual(activity["dsh"]["captures"], 1)
                self.assertNotIn("synthetic", str(activity))
            finally:
                child.terminate()
                output, _ = child.communicate(timeout=10)
            self.assertNotIn(token.encode(), output)
            if os.name == "posix":
                self.assertFalse((root / ".dashboard.json").exists())
                self.assertFalse((root / "runtime.json").exists())
