"""Adapt authenticated loopback HTTP to memory services; own listener lifetime.

Handler threads only parse requests, enforce limits and enqueue work. The memory
service lives on one worker thread (``worker.ServiceWorker``), so the SQLite
connection keeps its single-thread ownership and probes never wait for a slow job.
"""

from __future__ import annotations

from contextlib import nullcontext
import hmac
import json
import os
import re
import secrets
import signal
import tempfile
import time
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from typing import Any, Callable, ContextManager

from ..local_http import LocalHTTPServer
from .bounded_io import DeadlineReader, IngressError
from .contract import (CAPABILITIES, CONTRACT_MAX, CONTRACT_MIN, CONTRACT_VERSION,
                       route_table)
from .metrics import GatewayMetrics
from .platforms import PlatformActivity
from .runtime import APP_VERSION, HOST_CONTRACT, STARTED_AT
from .worker import JOB_TIMEOUT_SECONDS, ServiceWorker, WorkItem

# Byte ceilings apply to the encoded JSON on the wire, not decoded characters.
POST_BYTES = 4 * 1024 * 1024
COMMIT_BYTES = 8 * 1024 * 1024
HEADER_SECONDS = 2
BODY_SECONDS = 5

# method/path -> (service method, needs a JSON body); kept in contract.py.
ROUTE_TABLE = route_table()

_REQUEST_ID = re.compile(r"^[A-Za-z0-9._-]{1,64}$")


def make_handler(worker: ServiceWorker, token: str, *, health: dict[str, Any],
                 metrics: GatewayMetrics, quiet: bool = False, activity: PlatformActivity | None = None):
    activity = activity or PlatformActivity()

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.0"

        def setup(self) -> None:
            super().setup()
            self.rfile = DeadlineReader(self.connection, self.rfile, HEADER_SECONDS)
            self._request_id = ""
            self._sent_status = 500
            self._activity_route = ""
            self._event_kind = ""

        def handle(self) -> None:
            try:
                super().handle()
            except IngressError as exc:
                # No complete request line: a response cannot be framed reliably.
                self.close_connection = True
                if self.request_version != "HTTP/0.9":
                    try:
                        self._send(exc.status, {"error": exc.reason})
                    except OSError:
                        pass
            except (BrokenPipeError, ConnectionResetError):
                self.close_connection = True

        def send_error(self, code: int, message: str | None = None,
                       explain: str | None = None) -> None:
            # The standard handler echoes malformed request lines in its HTML error.
            self.close_connection = True
            try:
                self._send(code, {"error": "bad_request"})
            except OSError:
                pass

        def log_message(self, fmt: str, *args: Any) -> None:  # 静音默认日志
            return

        # ---------- responses ----------

        def _send(self, code: int, payload: dict | None,
                  headers: dict[str, str] | None = None) -> None:
            self._sent_status = code if payload is not None else 204
            if self._activity_route:
                activity.record(self.headers.get_all("x-seekmemory-platform", []),
                                self._activity_route, self._event_kind, self._sent_status)
                self._activity_route = ""
            self.send_response(self._sent_status)
            self.send_header("x-request-id", self._request_id)
            for key, value in (headers or {}).items():
                self.send_header(key, value)
            if self._sent_status == 204:
                # HTTP 204 prohibits both a payload and Content-Length.
                self.end_headers()
                return
            raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_header("content-type", "application/json; charset=utf-8")
            self.send_header("content-length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def _request_identifier(self) -> str:
            supplied = (self.headers.get("x-request-id") or "").strip()
            return supplied if _REQUEST_ID.match(supplied) else secrets.token_hex(8)

        def _auth_ok(self) -> bool:
            header = self.headers.get("authorization") or ""
            return hmac.compare_digest(header, f"Bearer {token}")

        # ---------- routing ----------

        def _route(self, method: str) -> None:
            started = time.monotonic()
            path = self.path.split("?", 1)[0]
            self._request_id = self._request_identifier()
            metrics.begin()
            try:
                self._dispatch(method, path)
            finally:
                elapsed = (time.monotonic() - started) * 1000
                # Do not propagate arbitrary path fragments to public probe counters.
                if path != "/healthz" and (method, path) not in ROUTE_TABLE:
                    path = "unknown"
                metrics.finish(path, self._sent_status, elapsed)
                if not quiet:
                    print(f"[serve] {path} {self._sent_status} {elapsed:.1f}ms "
                          f"{self._request_id}", flush=True)

        def _dispatch(self, method: str, path: str) -> None:
            if path == "/healthz":
                return self._send_health()
            if not self._auth_ok():
                return self._send(401, {"error": "unauthorized"})
            try:
                query = self._query()
                entry = ROUTE_TABLE.get((method, path))
                if entry is None:
                    return self._send(404, {"error": "not found"})
                route, needs_body = entry
                if route == "status":
                    return self._send_status()
                if route == "platforms":
                    return self._send_platforms()
                self._activity_route = route
                body = self._read_body() if needs_body else None
                if route == "runtime_event" and body is not None:
                    self._event_kind = body.get("kind", "")
                self._submit(route, body, query)
            except IngressError as exc:
                self.close_connection = True  # Unread body bytes must not become another request.
                self._send(exc.status, {"error": exc.reason})

        def _query(self) -> dict[str, str]:
            if "?" not in self.path:
                return {}
            from urllib.parse import parse_qs
            return {key: values[-1] for key, values in
                    parse_qs(self.path.split("?", 1)[1]).items()}

        def _submit(self, route: str, body: dict | None, query: dict[str, str]) -> None:
            item = WorkItem(route=route, body=body, query=query)
            if not worker.submit(item):
                metrics.reject()
                return self._send(429, {"error": "queue_full"}, headers={"Retry-After": "1"})
            if not item.done.wait(JOB_TIMEOUT_SECONDS):
                metrics.timed_out()
                return self._send(503, {"error": "job_timeout"},
                                  headers={"Retry-After": "1"})
            code, payload = item.result or (500, {"error": "internal_error"})
            if route == "runtime_event" and payload.get("replayed") is True:
                self._event_kind = "replay"
            self._send(code, payload)

        # ---------- probes ----------

        def _send_health(self) -> None:
            payload = dict(health)
            payload["uptime_s"] = round(time.time() - STARTED_AT)
            payload["queue"] = {"depth": worker.depth(), "max": worker.max_queue}
            payload["metrics"] = metrics.snapshot()
            payload["contract"] = {"version": CONTRACT_VERSION,
                                   "min": CONTRACT_MIN, "max": CONTRACT_MAX}
            payload["capabilities"] = list(CAPABILITIES)
            payload["subject_fingerprint"] = worker.fingerprint()
            self._send(200, payload)

        def _send_platforms(self) -> None:
            # One shared subject/token cannot authorize a personal relationship view.
            self._send(200, {
                "since": STARTED_AT,
                "gateway": {
                    "ready": bool(health.get("ready") and worker.status_snapshot() is not None),
                    "queue": {"depth": worker.depth(), "max": worker.max_queue},
                },
                "platforms": activity.snapshot(),
                "relationship": {"available": False, "reason": "shared_subject"},
            }, headers={"Cache-Control": "no-store"})

        def _send_status(self) -> None:
            snapshot = worker.status_snapshot()
            if snapshot is None:
                return self._send(503, {"error": "starting"})
            payload = dict(snapshot)
            payload["queue"] = {"depth": worker.depth(), "max": worker.max_queue}
            payload["metrics"] = metrics.snapshot()
            self._send(200, payload)

        # ---------- request body ----------

        def _read_body(self) -> dict:
            lengths = self.headers.get_all("content-length", [])
            if self.headers.get("transfer-encoding") or len(lengths) > 1:
                raise IngressError(400, "invalid_content_length")
            if not lengths:
                raise IngressError(411, "length_required")
            value = lengths[0].strip()
            if not value or any(char < "0" or char > "9" for char in value):
                raise IngressError(400, "invalid_content_length")
            limit = COMMIT_BYTES if self.path.split("?", 1)[0] == "/extract/commit" else POST_BYTES
            significant = value.lstrip("0") or "0"
            if len(significant) > len(str(limit)) or int(significant) > limit:
                raise IngressError(413, "body_too_large")
            length = int(significant)
            if length == 0:
                return {}
            raw = self.rfile.read_exact(length, seconds=BODY_SECONDS)
            try:
                parsed = json.loads(raw.decode("utf-8"))
            except (UnicodeError, json.JSONDecodeError) as exc:
                raise IngressError(400, "invalid_json") from exc
            if not isinstance(parsed, dict):
                raise IngressError(400, "invalid_body")
            return parsed

        def do_GET(self) -> None:  # noqa: N802
            self._route("GET")

        def do_POST(self) -> None:  # noqa: N802
            self._route("POST")

    return Handler


def _publish_runtime(path: Path, metadata: dict[str, Any]) -> None:
    """Atomically replace connection metadata with owner-only token permissions."""
    temporary: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, prefix=".runtime-",
                                         encoding="utf-8", delete=False) as handle:
            temporary = Path(handle.name)
            json.dump(metadata, handle, ensure_ascii=False)
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def _remove_published(path: Path, published: dict[str, Any] | None) -> None:
    """Delete the discovery file only when it is still the one this process wrote.

    只删除本进程发布的发现文件；另一个实例替换过它时保持原样。
    """
    if not published:
        return
    try:
        current = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return
    if (current.get("token") != published.get("token")
            or current.get("port") != published.get("port")):
        return
    try:
        path.unlink()
    except OSError:
        return


def _install_sigterm() -> None:
    """Route SIGTERM through the same cleanup path as Ctrl+C where the OS delivers it.

    Windows terminates the process without running handlers; there the file is left
    for the next start to replace, which the issue documents as an accepted difference.
    """
    if os.name != "posix" or not hasattr(signal, "SIGTERM"):
        return

    def _raise(_signum: int, _frame: object) -> None:
        raise KeyboardInterrupt

    try:
        signal.signal(signal.SIGTERM, _raise)
    except (ValueError, OSError):
        return


def serve(data_dir: Path, *, port: int = 0, token: str = "",
          config: dict[str, Any] | None = None, quiet: bool = False,
          companion: Callable[[ServiceWorker, PlatformActivity], ContextManager] | None = None) -> None:
    """Bind loopback, publish discovery metadata and remove it again on exit."""
    settings = dict(config or {})
    metrics = GatewayMetrics()
    worker = ServiceWorker(data_dir, settings, quiet=quiet,
                           max_queue=int(settings.get("gateway_queue_size", 8)))
    worker.start()
    health = {
        "ok": True,
        "version": APP_VERSION or "unknown",
        "app_version": APP_VERSION or "unknown",
        "pid": os.getpid(),
        "ready": True,
        "started_at": STARTED_AT,
        "host_contract": HOST_CONTRACT,
        "runtime_contract": 1,
        "runtime_gate_enabled": bool(settings.get("runtime_gate_enabled", False)),
    }
    server: LocalHTTPServer | None = None
    published: dict[str, Any] | None = None
    try:
        credential = token or secrets.token_urlsafe(24)
        activity = PlatformActivity()
        handler = make_handler(worker, credential, health=health, metrics=metrics, activity=activity,
                               quiet=quiet)
        server = LocalHTTPServer(("127.0.0.1", port), handler)
        runtime = {"port": server.server_address[1], "token": credential,
                   "host_contract": HOST_CONTRACT}
        _publish_runtime(data_dir / "runtime.json", runtime)
        published = runtime
        print(f"memory kernel listening on 127.0.0.1:{server.server_address[1]}", flush=True)
        print(f"runtime file: {data_dir / 'runtime.json'}", flush=True)
        _install_sigterm()
        try:
            with companion(worker, activity) if companion else nullcontext():
                server.serve_forever()
        except KeyboardInterrupt:
            pass
    finally:
        if server is not None:
            server.server_close()
        worker.shutdown()
        _remove_published(data_dir / "runtime.json", published)
