"""Exercise authenticated platform accounting across real loopback HTTP and SQLite."""

import http.client
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

from adapters.loopback.metrics import GatewayMetrics
from adapters.loopback.server import make_handler
from adapters.loopback.worker import ServiceWorker


class LoopbackPlatformsTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.worker = ServiceWorker(Path(folder.name), {}, quiet=True)
        self.worker.start()
        self.addCleanup(self.worker.shutdown)
        handler = make_handler(self.worker, "secret-token", health={"ready": True},
                               metrics=GatewayMetrics(), quiet=True)
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        self.addCleanup(self.httpd.server_close)
        self.addCleanup(self.httpd.shutdown)
        threading.Thread(target=self.httpd.serve_forever, args=(0.01,), daemon=True).start()

    def request(self, path, body=None, *, label=None, auth=True):
        conn = http.client.HTTPConnection(*self.httpd.server_address, timeout=3)
        try:
            headers = {"authorization": "Bearer secret-token"} if auth else {}
            if label:
                headers["X-SeekMemory-Platform"] = label
            if body is not None:
                conn.request("POST", path, json.dumps(body), headers)
            else:
                conn.request("GET", path, headers=headers)
            response = conn.getresponse()
            if path == "/platforms" and response.status == 200:
                self.assertEqual(response.getheader("Cache-Control"), "no-store")
            return response.status, json.loads(response.read() or b"{}")
        finally:
            conn.close()

    def test_probes_and_bad_tokens_do_not_create_activity(self):
        self.assertEqual(self.request("/platforms", auth=False)[0], 401)
        self.assertEqual(self.request("/capture", {}, auth=False, label="qq")[0], 401)
        self.assertEqual(self.request("/platforms", {})[0], 404)
        self.request("/sensitive-path", auth=False)
        _, health = self.request("/healthz", auth=False)
        self.assertNotIn("sensitive-path", json.dumps(health))
        self.assertIn("platforms", health["capabilities"])
        self.assertNotIn("platforms", health)
        self.request("/status", label="dsh")
        _, report = self.request("/platforms", label="astrbot")
        self.assertEqual(report["platforms"], [])
        self.assertTrue(report["gateway"]["ready"])
        self.assertEqual(report["relationship"], {"available": False, "reason": "shared_subject"})

    def test_usage_by_label_never_echoes_private_input(self):
        self.assertEqual(self.request("/capture", {"text": "private-text"}, label="DSH")[0], 200)
        self.assertEqual(self.request("/recall", {"query": "private-text"}, label="dsh")[0], 200)
        self.assertEqual(self.request("/capture", {}, label="astrbot")[0], 400)
        self.request("/recall", {}, label="private-user-id")
        self.request("/recall", {})
        status, report = self.request("/platforms")
        self.assertEqual(status, 200)
        for value in ("secret-token", "private-text", "private-user-id", "loopback:default"):
            self.assertNotIn(value, json.dumps(report))
        rows = {item["platform"]: item for item in report["platforms"]}
        self.assertEqual(set(rows), {"dsh", "astrbot", "other"})
        self.assertEqual(rows["dsh"]["captures"], 1)
        self.assertEqual(rows["dsh"]["recalls"], 1)
        self.assertEqual(rows["dsh"]["requests"], 2)
        self.assertEqual(rows["other"]["requests"], 2)
        self.assertGreaterEqual(rows["other"]["last_seen_at"], report["since"])
        self.assertEqual(rows["astrbot"]["errors"], 1)
        self.assertEqual(rows["astrbot"]["captures"], 0)
        self.assertEqual(rows["astrbot"]["last_status"], 400)
        self.assertEqual(rows["astrbot"]["health"], "error")
        self.assertEqual(self.request("/platforms")[1], report)

    def test_timeout_then_redelivery_observes_input_only_once(self):
        from adapters.loopback import server
        body = {"kind": "accept_user", "event_id": "first",
                "input": {"session_id": "room", "text": "hello?", "mentioned": True}}
        # A request times out after admission while the real serialized worker continues.
        release = threading.Event()
        from adapters.loopback.runtime import MemoryService
        original = MemoryService.runtime_event

        def delayed(service, data):
            release.wait(3)
            return original(service, data)

        with patch.object(MemoryService, "runtime_event", delayed), patch.object(server, "JOB_TIMEOUT_SECONDS", 0.1):
            try:
                self.assertEqual(self.request("/runtime/events", body, label="qq")[0], 503)
            finally:
                release.set()
        code, repeated = self.request("/runtime/events", body, label="qq")
        self.assertEqual(code, 200)
        self.assertEqual(repeated["decision"]["action"], "ignore")
        body["event_id"] = "second"
        self.assertEqual(self.request("/runtime/events", body, label="qq")[1]["read_through_seq"], 2)

    def test_retries_count_as_requests_but_not_new_captures_or_deliveries(self):
        def send(body):
            return self.request("/runtime/events", body, label="qq")
        event = {"kind": "accept_user", "event_id": "m1",
                 "input": {"session_id": "room", "text": "hello"}}
        code, receipt = send(event)
        self.assertEqual(code, 200)
        self.assertTrue(send(event)[1]["replayed"])
        confirmation = {"kind": "record_delivery", "session_id": "room", "run_id": "r",
                        "read_through_seq": receipt["read_through_seq"], "user_source_id": receipt["source_id"]}
        self.assertEqual(send(confirmation)[0], 200)
        self.assertTrue(send(confirmation)[1]["replayed"])
        row, = self.request("/platforms")[1]["platforms"]
        self.assertEqual((row["requests"], row["captures"], row["deliveries"]), (4, 1, 1))
        event["input"]["text"] = "conflicting content"
        self.assertEqual(send(event), (409, {"error": "event_conflict"}))

    def test_runtime_events_and_backpressure_do_not_double_count(self):
        def send(body):
            return self.request("/runtime/events", body, label="qq")[0]
        self.assertEqual(send({"kind": "accept_user", "input": {"session_id": "room", "text": "hi"}}), 200)
        self.assertEqual(send({"kind": "record_reply", "session_id": "room", "text": "hello"}), 200)
        self.assertEqual(send({"kind": "record_delivery", "session_id": "room", "run_id": "r"}), 200)
        self.assertEqual(send({"kind": "record_error", "session_id": "room"}), 501)
        with patch.object(self.worker, "submit", return_value=False):
            self.assertEqual(self.request("/recall", {}, label="qq")[0], 429)
            status, data = self.request("/platforms")
            self.assertEqual(status, 200)
            row, = data["platforms"]
            self.assertEqual(row["requests"], 5)
            self.assertEqual(row["errors"], 2)
            self.assertEqual(row["captures"], 2)
            self.assertEqual(row["deliveries"], 1)
            self.assertEqual(row["host_errors"], 1)
            self.assertEqual(row["recalls"], 0)
        self.assertEqual(self.request("/runtime/context", {"session_id": "room", "query": "hi"}, label="qq")[0], 200)
        row, = self.request("/platforms")[1]["platforms"]
        self.assertEqual(row["recalls"], 1)
        self.assertEqual(row["health"], "ok")
        self.assertEqual(row["errors"], 2)

    def test_duplicate_headers_are_unattributed_and_cannot_override_identity(self):
        conn = http.client.HTTPConnection(*self.httpd.server_address, timeout=3)
        try:
            conn.putrequest("POST", "/recall")
            conn.putheader("Authorization", "Bearer secret-token")
            conn.putheader("X-SeekMemory-Platform", "dsh")
            conn.putheader("X-SeekMemory-Platform", "qq")
            conn.putheader("Content-Length", "2")
            conn.endheaders(b"{}")
            response = conn.getresponse()
            self.assertEqual(response.status, 200)
            response.read()
        finally:
            conn.close()
        row, = self.request("/platforms")[1]["platforms"]
        self.assertEqual(row["platform"], "other")
        self.assertEqual(row["recalls"], 1)
