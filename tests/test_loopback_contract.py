"""Loopback contract: advertised versions, capabilities, routes and subject id."""

from __future__ import annotations

import hashlib
import json
import re
import tempfile
import threading
import unittest
import urllib.request
from contextlib import contextmanager
from http.server import ThreadingHTTPServer
from pathlib import Path

from adapters.loopback import contract, server
from adapters.loopback.metrics import GatewayMetrics
from adapters.loopback.runtime import MemoryService

ROOT = Path(__file__).resolve().parents[1]
TOKEN = "test-token"


class FakeWorker:
    max_queue = 1

    def submit(self, item) -> bool:  # noqa: ANN001 - test double
        item.result = (200, {"ok": True})
        item.done.set()
        return True

    def depth(self) -> int:
        return 0

    def status_snapshot(self) -> dict:
        return {"phase": "idle"}

    def fingerprint(self) -> str:
        return "0123456789ab"


class ContractTest(unittest.TestCase):
    def _health(self) -> dict:
        metrics = GatewayMetrics()
        health = {"ok": True, "version": "test", "app_version": "test", "ready": True,
                  "started_at": 0, "host_contract": 1, "runtime_contract": 1,
                  "runtime_gate_enabled": False}
        handler = server.make_handler(FakeWorker(), TOKEN, health=health,
                                      metrics=metrics, quiet=True)
        httpd = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        self.addCleanup(httpd.server_close)
        self.addCleanup(httpd.shutdown)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        url = f"http://127.0.0.1:{httpd.server_address[1]}/healthz"
        with urllib.request.urlopen(url, timeout=5) as response:
            return json.loads(response.read())

    def test_healthz_advertises_contract_and_capabilities(self) -> None:
        health = self._health()
        self.assertEqual(health["contract"],
                         {"version": 1, "min": 1, "max": 1})
        self.assertEqual(health["capabilities"], list(contract.CAPABILITIES))
        self.assertRegex(health["subject_fingerprint"], r"^[0-9a-f]{12}$")

    def test_contract_json_matches_the_runtime_table(self) -> None:
        published = json.loads((ROOT / "adapters" / "loopback" / "contract.json")
                               .read_text(encoding="utf-8"))
        self.assertEqual(published, contract.as_document())
        self.assertEqual(server.ROUTE_TABLE, contract.route_table())

    def test_subject_fingerprint_is_stable_and_non_reversible(self) -> None:
        with self._service({"owner_umo": "owner-x"}) as service:
            fingerprint = service.subject_fingerprint()
            self.assertEqual(fingerprint, hashlib.sha256(b"owner-x").hexdigest()[:12])
            self.assertNotIn("owner-x", fingerprint)
            self.assertRegex(fingerprint, r"^[0-9a-f]{12}$")

    @contextmanager
    def _service(self, config: dict):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            service = MemoryService(Path(tmp) / "data", config, quiet=True)
            try:
                yield service
            finally:
                service.store.close()


if __name__ == "__main__":
    unittest.main()
