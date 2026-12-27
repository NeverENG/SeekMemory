"""Loopback entry preserves the CLI and reports the incomplete extraction contract honestly."""

from __future__ import annotations

import json
import os
import stat
import subprocess
import sys
import tempfile
import time
import unittest
from contextlib import ExitStack, contextmanager
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import ProxyHandler, Request, build_opener
from unittest.mock import Mock, patch

from adapters.loopback import server
from adapters.loopback.runtime import MemoryService

ROOT = Path(__file__).resolve().parents[1]
TOKEN = "test-only-token"


def _request(base: str, path: str, *, method: str = "GET", body: object = None,
             authorized: bool = True) -> tuple[int, dict | None]:
    """Call one loopback route and return its status with the decoded JSON body."""
    headers = {"authorization": f"Bearer {TOKEN}"} if authorized else {}
    data = None
    if body is not None:
        headers["content-type"] = "application/json"
        data = json.dumps(body).encode()
    request = Request(base + path, data=data, method=method, headers=headers)
    opener = build_opener(ProxyHandler({}))
    try:
        response = opener.open(request, timeout=3)
    except HTTPError as exc:
        response = exc
    with response:
        raw = response.read()
        return response.status, json.loads(raw) if raw else None


class LoopbackServerContractTest(unittest.TestCase):
    def test_local_listeners_bind_without_hostname_resolution(self) -> None:
        from scripts.console_http import console

        with patch("socket.getfqdn", side_effect=TimeoutError("offline")) as lookup:
            with server.LocalHTTPServer(("127.0.0.1", 0), object) as gateway, \
                    console.ConsoleServer(0, Mock(), "a" * 32) as dashboard:
                for listener in (gateway, dashboard):
                    self.assertEqual(listener.server_name, "127.0.0.1")
                    self.assertEqual(listener.server_port, listener.socket.getsockname()[1])
                    self.assertGreater(listener.server_port, 0)
            with self.assertRaises(ValueError):
                server.LocalHTTPServer(("0.0.0.0", 0), object)
            lookup.assert_not_called()

    def test_transport_and_composition_belong_to_adapter(self) -> None:
        self.assertEqual(server.make_handler.__module__, "adapters.loopback.server")
        self.assertEqual(MemoryService.__module__, "adapters.loopback.runtime")

    def test_cli_endpoints_and_failure_boundary(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, ExitStack() as cleanup:
            data_dir = Path(tmp) / "data"
            process = subprocess.Popen(
                [sys.executable, "-B", "scripts/serve.py", "--data-dir", str(data_dir),
                 "--port", "0", "--token", "test-only-token", "--quiet"],
                cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
            )
            cleanup.callback(self._stop, process)
            runtime_file = data_dir / "runtime.json"
            for _ in range(100):
                if runtime_file.exists():
                    break
                if process.poll() is not None:
                    stdout, stderr = process.communicate()
                    self.fail(f"loopback exited early: {stdout}\n{stderr}")
                time.sleep(0.05)
            self.assertTrue(runtime_file.exists(), "loopback did not publish runtime metadata")
            runtime = json.loads(runtime_file.read_text(encoding="utf-8"))
            self.assertEqual(runtime["token"], "test-only-token")
            if os.name == "posix":
                self.assertEqual(stat.S_IMODE(runtime_file.stat().st_mode), 0o600)
                self.assertEqual(stat.S_IMODE(data_dir.stat().st_mode), 0o700)
            base = f"http://127.0.0.1:{runtime['port']}"
            opener = build_opener(ProxyHandler({}))

            def request(path: str, *, method: str = "GET", body: object = None,
                        authorized: bool = True) -> tuple[int, dict | None]:
                headers = {"authorization": "Bearer test-only-token"} if authorized else {}
                data = None
                if body is not None:
                    headers["content-type"] = "application/json"
                    data = json.dumps(body).encode()
                req = Request(base + path, data=data, method=method, headers=headers)
                try:
                    response = opener.open(req, timeout=3)
                except HTTPError as exc:
                    response = exc
                with response:
                    raw = response.read()
                    return response.status, json.loads(raw) if raw else None

            code, health = request("/healthz", authorized=False)
            self.assertEqual(code, 200)
            self.assertNotIn("db", health)
            self.assertEqual(request("/status", authorized=False)[0], 401)
            self.assertEqual(request("/runtime/events", method="POST", body={}, authorized=False)[0], 401)
            self.assertEqual(request("/runtime/context", method="POST", body={}, authorized=False)[0], 401)
            for route in ("/recall", "/runtime/context"):
                self.assertEqual(request(route, method="POST", body={
                    "subject_key": "loopback:default", "session_id": "conv",
                    "query": "fixture", "private": "false",
                }), (400, {"error": "invalid_private_flag"}))
                self.assertEqual(request(route, method="POST", body={
                    "subject_key": "other:owner", "query": "fixture", "private": "false",
                }), (403, {"error": "subject_mismatch"}))
                self.assertEqual(request(route, method="POST", body={
                    "subject_key": "loopback:default", "session_id": "conv",
                    "query": "fixture", "private": False,
                })[0], 200)
            self.assertEqual(request("/extract/plan")[0], 204)
            code, captured = request("/capture", method="POST", body={
                "subject_key": "loopback:default", "role": "user", "text": "hello",
                "msg_id": "m1", "at": "2026-10-31T00:00:00+08:00",
            })
            self.assertEqual(code, 200)
            self.assertTrue(captured["source_id"])
            self.assertEqual(request("/capture", method="POST", body={
                "subject_key": "other:owner", "text": "foreign",
            }), (403, {"error": "subject_mismatch"}))
            self.assertEqual(request("/recall", method="POST", body={
                "subject_key": "other:owner", "query": "hello",
            }), (403, {"error": "subject_mismatch"}))
            self.assertEqual(request("/persona?subject_key=other:owner"),
                             (403, {"error": "subject_mismatch"}))
            self.assertEqual(request("/extract/plan?subject_key=other:owner"),
                             (403, {"error": "subject_mismatch"}))
            code, plan = request("/extract/plan")
            self.assertEqual(code, 200)
            self.assertIn("hello", plan["chat_request"]["prompt"])
            self.assertEqual(request("/extract/commit", method="POST", body={
                "task_id": "unknown", "source_ids": plan["source_ids"],
                "chat_response": {"text": "[]"},
            })[0], 409)
            self.assertEqual(request("/extract/commit", method="POST", body={
                "task_id": plan["task_id"], "source_ids": ["forged"],
                "chat_response": {"text": "[]"},
            })[0], 409)
            code, committed = request("/extract/commit", method="POST", body={
                "task_id": plan["task_id"], "chat_response": {"text": "[]"},
            })
            self.assertEqual(code, 200)
            self.assertEqual(committed["skipped"], 1)
            self.assertEqual(request("/extract/plan")[0], 204)
            code, failure = request("/capture", method="POST", body=["sensitive"],
                                    authorized=True)
            self.assertEqual((code, failure), (400, {"error": "invalid_body"}))

    def test_listener_creation_failure_closes_worker(self) -> None:
        worker = Mock()
        worker.max_queue = 1
        with patch.object(server, "ServiceWorker", return_value=worker), patch.object(
            server, "LocalHTTPServer", side_effect=OSError("bind failed")
        ):
            with self.assertRaises(OSError):
                server.serve(Path("/unused"))
        worker.shutdown.assert_called_once()

    def test_metadata_publication_failure_closes_listener_and_worker(self) -> None:
        worker = Mock()
        worker.max_queue = 1
        listener = Mock()
        listener.server_address = ("127.0.0.1", 0)
        with patch.object(server, "ServiceWorker", return_value=worker), patch.object(
            server, "LocalHTTPServer", return_value=listener,
        ), patch.object(server, "_publish_runtime", side_effect=OSError("disk unavailable")):
            with self.assertRaises(OSError):
                server.serve(Path("/unused"))
        listener.server_close.assert_called_once()
        listener.serve_forever.assert_not_called()
        worker.shutdown.assert_called_once()

    @contextmanager
    def _running_server(self, config: dict | None = None):
        """Start the real CLI and yield (base_url, runtime.json path)."""
        with tempfile.TemporaryDirectory() as tmp, ExitStack() as cleanup:
            data_dir = Path(tmp) / "data"
            args = [sys.executable, "-B", "scripts/serve.py", "--data-dir", str(data_dir),
                    "--port", "0", "--token", TOKEN, "--quiet"]
            if config is not None:
                config_path = Path(tmp) / "config.json"
                config_path.write_text(json.dumps(config), encoding="utf-8")
                args += ["--config", str(config_path)]
            process = subprocess.Popen(args, cwd=ROOT, stdout=subprocess.PIPE,
                                       stderr=subprocess.PIPE, text=True)
            cleanup.callback(self._stop, process)
            runtime_file = data_dir / "runtime.json"
            for _ in range(100):
                if runtime_file.exists():
                    break
                if process.poll() is not None:
                    stdout, stderr = process.communicate()
                    self.fail(f"loopback exited early: {stdout}\n{stderr}")
                time.sleep(0.05)
            self.assertTrue(runtime_file.exists(), "loopback did not publish runtime metadata")
            runtime = json.loads(runtime_file.read_text(encoding="utf-8"))
            yield f"http://127.0.0.1:{runtime['port']}", runtime_file

    @staticmethod
    def _metadata_version() -> str:
        text = (ROOT / "metadata.yaml").read_text(encoding="utf-8")
        for line in text.splitlines():
            key, _, value = line.partition(":")
            if key.strip() == "version":
                return value.strip().strip("'\"")
        return ""

    def test_healthz_reports_effective_config_and_version(self) -> None:
        for config, enabled in ((None, False), ({"runtime_gate_enabled": True}, True)):
            with self.subTest(enabled=enabled), self._running_server(config) as (base, _file):
                code, health = _request(base, "/healthz", authorized=False)
                self.assertEqual(code, 200)
                self.assertIs(health["runtime_gate_enabled"], enabled)
                self.assertEqual(health["app_version"], self._metadata_version())
                self.assertEqual(health["version"], health["app_version"])
                self.assertGreater(health["pid"], 0)
                self.assertGreater(health["started_at"], 0)
                self.assertIs(health["ready"], True)
                self.assertEqual(health["host_contract"], 1)
                self.assertEqual(health["runtime_contract"], 1)

    def test_unknown_runtime_field_is_ignored_and_counted(self) -> None:
        with self._running_server() as (base, _file):
            code, receipt = _request(base, "/runtime/events", method="POST", body={
                "kind": "accept_user",
                "input": {"session_id": "s1", "text": "hello", "future_field": "x"},
            })
            self.assertEqual(code, 200)
            self.assertTrue(receipt["source_id"])
            _code, status = _request(base, "/status")
            self.assertEqual(status["runtime_ingress"]["ignored_fields"], {"future_field": 1})

    def test_malformed_delivery_is_a_client_error(self) -> None:
        with self._running_server() as (base, _file):
            self.assertEqual(_request(base, "/runtime/events", method="POST", body={
                "kind": "record_delivery", "session_id": "s", "run_id": "r",
                "response_chars": "abc",
            }), (400, {"error": "invalid_runtime_reply"}))

    def test_action_result_is_explicitly_unsupported(self) -> None:
        with self._running_server() as (base, _file):
            self.assertEqual(_request(base, "/runtime/events", method="POST", body={
                "kind": "action_result", "action_id": "a", "run_id": "r",
                "session_id": "s", "result": {"ok": True, "reason": ""},
            }), (501, {"error": "not_implemented"}))

    def test_remove_published_deletes_only_its_own_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "runtime.json"
            published = {"port": 1, "token": "a"}
            path.write_text(json.dumps({"port": 2, "token": "a"}), encoding="utf-8")
            server._remove_published(path, published)
            self.assertTrue(path.exists(), "another instance's metadata must survive")
            path.write_text(json.dumps(published), encoding="utf-8")
            server._remove_published(path, published)
            self.assertFalse(path.exists())
            server._remove_published(path, published)

    @unittest.skipUnless(os.name == "posix", "SIGTERM cleanup is POSIX-only")
    def test_runtime_file_removed_on_shutdown(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            data_dir = Path(tmp) / "data"
            process = subprocess.Popen(
                [sys.executable, "-B", "scripts/serve.py", "--data-dir", str(data_dir),
                 "--port", "0", "--token", TOKEN, "--quiet"],
                cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
            )
            runtime_file = data_dir / "runtime.json"
            for _ in range(100):
                if runtime_file.exists():
                    break
                time.sleep(0.05)
            self.assertTrue(runtime_file.exists())
            try:
                process.terminate()
                process.communicate(timeout=6)
            finally:
                if process.poll() is None:
                    process.kill()
                    process.communicate()
            self.assertFalse(runtime_file.exists(), "runtime.json outlived the kernel")

    @staticmethod
    def _stop(process: subprocess.Popen[str]) -> None:
        if process.poll() is None:
            process.terminate()
        try:
            process.communicate(timeout=4)
        except subprocess.TimeoutExpired:
            process.kill()
            process.communicate()


if __name__ == "__main__":
    unittest.main()
