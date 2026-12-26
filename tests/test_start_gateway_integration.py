"""Exercise the source checkout launcher with an isolated home and real HTTP."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from http.client import HTTPConnection

CLI = Path(__file__).resolve().parents[1] / "scripts/start_gateway.py"


class GatewayLauncherTest(unittest.TestCase):
    def test_default_discovery_authentication_duplicate_and_cleanup(self):
        with tempfile.TemporaryDirectory() as folder:
            env = dict(os.environ, HOME=folder, USERPROFILE=folder)
            runtime = Path(folder) / ".seekmemory/kernel/runtime.json"
            args = [sys.executable, "-IBS", str(CLI)]
            child = subprocess.Popen(args, env=env, cwd=folder, stdout=subprocess.PIPE,
                                     stderr=subprocess.STDOUT, text=True)
            try:
                deadline = time.monotonic() + 10
                while not runtime.exists():
                    if child.poll() is not None:
                        self.fail(child.stdout.read())
                    self.assertLess(time.monotonic(), deadline)
                    time.sleep(0.03)
                data = json.loads(runtime.read_text())
                for token, expected in (("invalid", 401), (data["token"], 200)):
                    conn = HTTPConnection("127.0.0.1", data["port"], timeout=3)
                    try:
                        conn.request("GET", "/status", headers={"Authorization": f"Bearer {token}"})
                        self.assertEqual(conn.getresponse().status, expected)
                    finally:
                        conn.close()
                duplicate = subprocess.run(args, cwd=folder, env=env, timeout=5,
                                           capture_output=True, text=True)
                self.assertNotEqual(duplicate.returncode, 0)
                self.assertEqual(json.loads(runtime.read_text()), data)
            finally:
                child.terminate()
                output, _ = child.communicate(timeout=8)
            self.assertNotIn(data["token"], output)
            self.assertTrue((runtime.parent / "memory.db").exists())
            if os.name == "posix":
                self.assertFalse(runtime.exists())
