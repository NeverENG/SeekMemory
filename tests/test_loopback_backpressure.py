"""Loopback gateway admission: bounded queue, probe isolation and counters.

These tests use the real HTTP handler with a fake worker, so they prove the
transport contract (429/503, probe reachability, request ids) without opening a
database. The worker's own queue and lifecycle are covered below with a fake
service factory.
"""

from __future__ import annotations

import json
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

from adapters.loopback import server
from adapters.loopback.metrics import GatewayMetrics
from adapters.loopback.worker import ServiceWorker, WorkItem

TOKEN = "test-token"
_DEFAULT = object()


class FakeWorker:
    """Accepts every job and completes it immediately unless told otherwise."""

    def __init__(self, *, accept: bool = True, status=_DEFAULT) -> None:
        self.accept = accept
        self.max_queue = 2
        self._status = {"phase": "idle"} if status is _DEFAULT else status
        self.submitted: list[WorkItem] = []

    def submit(self, item: WorkItem) -> bool:
        if not self.accept:
            return False
        self.submitted.append(item)
        item.result = (200, {"ok": True})
        item.done.set()
        return True

    def depth(self) -> int:
        return 0

    def status_snapshot(self) -> dict | None:
        return None if self._status is None else dict(self._status)

    def fingerprint(self) -> str:
        return "0123456789ab"


class HangingWorker(FakeWorker):
    """Accepts the job but never completes it, so the handler must time out."""

    def submit(self, item: WorkItem) -> bool:
        self.submitted.append(item)
        return True


class GatewayAdmissionTest(unittest.TestCase):
    def _serve(self, worker) -> str:
        metrics = GatewayMetrics()
        health = {
            "ok": True, "version": "test", "app_version": "test", "ready": True,
            "started_at": 0, "host_contract": 1, "runtime_contract": 1,
            "runtime_gate_enabled": False,
        }
        handler = server.make_handler(worker, TOKEN, health=health, metrics=metrics,
                                      quiet=True)
        httpd = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        self.addCleanup(httpd.server_close)
        self.addCleanup(httpd.shutdown)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        return f"http://127.0.0.1:{httpd.server_address[1]}"

    def _request(self, base: str, path: str, *, method: str = "GET",
                 body: object = None, headers: dict | None = None):
        data = None
        request_headers = {"authorization": f"Bearer {TOKEN}"}
        if body is not None:
            request_headers["content-type"] = "application/json"
            data = json.dumps(body).encode()
        request_headers.update(headers or {})
        request = urllib.request.Request(base + path, data=data, method=method,
                                         headers=request_headers)
        try:
            with urllib.request.urlopen(request, timeout=5) as response:
                raw = response.read()
                headers = {key.lower(): value for key, value in response.headers.items()}
                return response.status, json.loads(raw) if raw else None, headers
        except urllib.error.HTTPError as exc:
            raw = exc.read()
            headers = {key.lower(): value for key, value in exc.headers.items()}
            return exc.code, json.loads(raw) if raw else None, headers

    def test_full_queue_returns_429_with_retry_after(self) -> None:
        base = self._serve(FakeWorker(accept=False))
        status, payload, headers = self._request(
            base, "/capture", method="POST", body={"text": "hello"})
        self.assertEqual((status, payload), (429, {"error": "queue_full"}))
        self.assertEqual(headers.get("retry-after"), "1")

    def test_probes_stay_available_when_the_queue_is_full(self) -> None:
        base = self._serve(FakeWorker(accept=False))
        status, health, _headers = self._request(base, "/healthz")
        self.assertEqual(status, 200)
        self.assertEqual(health["queue"], {"depth": 0, "max": 2})
        self.assertEqual(health["metrics"]["rejected"], 0)

    def test_request_id_is_echoed_and_bad_values_are_replaced(self) -> None:
        base = self._serve(FakeWorker())
        _status, _payload, headers = self._request(
            base, "/healthz", headers={"x-request-id": "abc-123"})
        self.assertEqual(headers.get("x-request-id"), "abc-123")
        _status, _payload, headers = self._request(
            base, "/healthz", headers={"x-request-id": "bad id!"})
        self.assertNotEqual(headers.get("x-request-id"), "bad id!")
        self.assertTrue(headers.get("x-request-id"))

    def test_metrics_count_requests_and_statuses(self) -> None:
        base = self._serve(FakeWorker())
        self._request(base, "/capture", method="POST", body={"text": "one"})
        self._request(base, "/capture", method="POST", body={"text": "two"})
        _status, health, _headers = self._request(base, "/healthz")
        self.assertGreaterEqual(health["metrics"]["requests"], 2)
        self.assertGreaterEqual(health["metrics"]["by_status"].get("200", 0), 2)

    def test_job_timeout_returns_503(self) -> None:
        base = self._serve(HangingWorker())
        with patch.object(server, "JOB_TIMEOUT_SECONDS", 0.2):
            status, payload, headers = self._request(
                base, "/capture", method="POST", body={"text": "slow"})
        self.assertEqual((status, payload), (503, {"error": "job_timeout"}))
        self.assertEqual(headers.get("retry-after"), "1")

    def test_status_serves_the_last_snapshot(self) -> None:
        base = self._serve(FakeWorker(status={"phase": "idle", "ledger_valid": True}))
        status, payload, _headers = self._request(base, "/status")
        self.assertEqual(status, 200)
        self.assertEqual(payload["phase"], "idle")
        self.assertTrue(payload["ledger_valid"])

    def test_status_reports_starting_without_a_snapshot(self) -> None:
        base = self._serve(FakeWorker(status=None))
        self.assertEqual(self._request(base, "/status")[:2],
                         (503, {"error": "starting"}))


class FakeStore:
    def __init__(self) -> None:
        self.closed = False

    def close(self) -> None:
        self.closed = True


class FakeService:
    def __init__(self) -> None:
        self.calls: list[dict] = []
        self.store = FakeStore()

    def status(self) -> tuple[int, dict]:
        return 200, {"phase": "idle"}

    def capture(self, body: dict) -> tuple[int, dict]:
        self.calls.append(body)
        return 200, {"source_id": "s1"}


class ServiceWorkerTest(unittest.TestCase):
    def test_worker_serializes_jobs_and_closes_the_store(self) -> None:
        service = FakeService()
        worker = ServiceWorker(Path("."), {}, quiet=True, max_queue=2,
                               factory=lambda *a, **k: service)
        worker.start()
        try:
            item = WorkItem(route="capture", body={"text": "x"})
            self.assertTrue(worker.submit(item))
            self.assertTrue(item.done.wait(3))
            self.assertEqual(item.result, (200, {"source_id": "s1"}))
            self.assertEqual(service.calls, [{"text": "x"}])
            self.assertEqual(worker.status_snapshot(), {"phase": "idle"})
        finally:
            worker.shutdown()
        self.assertTrue(service.store.closed)

    def test_worker_rejects_an_overfull_queue(self) -> None:
        worker = ServiceWorker(Path("."), {}, quiet=True, max_queue=1,
                               factory=lambda *a, **k: FakeService())
        self.assertTrue(worker.submit(WorkItem(route="capture", body={})))
        self.assertFalse(worker.submit(WorkItem(route="capture", body={})))

    def test_worker_surfaces_startup_failure(self) -> None:
        def factory(*_args, **_kwargs):
            raise RuntimeError("boom")

        worker = ServiceWorker(Path("."), {}, quiet=True, factory=factory)
        with self.assertRaises(RuntimeError):
            worker.start()
        worker.shutdown()


if __name__ == "__main__":
    unittest.main()
