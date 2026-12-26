"""Serve the existing Dashboard on a separate port with one shared gateway worker."""
from __future__ import annotations

from contextlib import contextmanager
import hmac
import json
from pathlib import Path
import secrets
import threading
import time
import webbrowser

from scripts.console_http import console
from scripts.gateway_manager import GATEWAY_VERSION, dsh_setup
from _seekmemory_standalone.adapters.console.runtime import console_status
from _seekmemory_standalone.webui.console_api import ConsoleApi
from adapters.loopback.server import _publish_runtime, _remove_published
from adapters.loopback.worker import ServiceWorker, WorkItem
from adapters.persona_packs import FilePersonaPacks
from store.run_trace import TraceStore


class SharedConsole:
    """Never create a ConsoleWorker or a second database/cache for the same folder."""

    def __init__(self, worker: ServiceWorker, activity) -> None:
        self.worker = worker
        self.activity = activity
        self.api = None

    def handle(self, action: str, method: str, query: dict, body: object = None):
        def dispatch(service):
            if self.api is None:
                management = service.management_service
                management.packs = FilePersonaPacks(console.ROOT / "persona_seeds", service.data_dir / "persona_packs")
                management.dreams = service.store.dreams
                traces = TraceStore(service.data_dir / "run_traces.jsonl", read_only=True)
                self.api = ConsoleApi(management, status=lambda: console_status(service.status_service),
                                      traces=traces.snapshot)
            result = self.api.handle(action, method, query, body)
            return result.status, result.data

        item = WorkItem("console", local_call=dispatch)
        if not self.worker.submit(item):
            return console.error(503, "网关队列已满，请稍后再试")
        if not item.done.wait(13) or not item.result:
            return console.error(504, "处理超时，结果未确认，请刷新后核对")
        return console.ApiResponse(*item.result)

    def snapshot(self) -> dict:
        status = self.worker.status_snapshot() or {}
        row = next((r for r in self.activity.snapshot() if r["platform"] == "dsh"), None)
        invalid = status.get("ledger_valid") is False
        return {
            "pending": status.get("progress", {}).get("pending"),
            "depth": self.worker.depth(), "max": self.worker.max_queue,
            "ledgerInvalid": invalid,
            **({"appVersion": GATEWAY_VERSION} if GATEWAY_VERSION else {}),
            "dsh": row,
            **({"dshSetup": dsh_setup()} if row is None and not invalid else {}),
        }


def _sign(key: str, value: str) -> str:
    return hmac.digest(key.encode(), value.encode(), "sha256").hex()


def launch_url(folder: Path) -> str:
    """Sign a single-use ticket. Neither long-lived credential enters the URL."""
    meta = json.loads((folder / ".dashboard.json").read_text(encoding="utf-8"))
    port = meta["port"]
    if type(port) is not int or not 1 <= port <= 65535:
        raise ValueError("无效的管理端口")
    nonce = f"{int(time.time())}.{secrets.token_hex(16)}"
    return f"http://127.0.0.1:{port}/#launch={nonce}.{_sign(meta['token'], nonce)}"


def open_browser(folder: Path) -> None:
    _open_url(launch_url(folder))


def _open_url(url: str) -> None:
    try:
        if webbrowser.open(url):
            return
    except Exception:
        # Browser errors can include the full single-use URL.
        pass
    print("未能自动打开 Dashboard。请另开终端用 --status 查看网关状态，或用 --watch 持续查看。"
          "恢复本机默认浏览器后，用 --panel 或菜单 7 重新打开。自定义目录请沿用原 --data-dir 参数。",
          flush=True)


class DashboardServer(console.ConsoleServer):
    def __init__(self, api: SharedConsole):
        super().__init__(0, api, secrets.token_urlsafe(32))
        self.RequestHandlerClass = DashboardHandler
        self.launch_key = secrets.token_urlsafe(32)
        self.used: dict[str, float] = {}
        self.lock = threading.Lock()

    def consume(self, ticket: str) -> bool:
        try:
            timestamp, salt, signature = ticket.split(".")
            issued = int(timestamp)
        except ValueError:
            return False
        now = time.time()
        if (not ticket.isascii() or not 0 <= now - issued < 45
                or not hmac.compare_digest(signature, _sign(self.launch_key, timestamp + "." + salt))):
            return False
        with self.lock:
            self.used = {k: expiry for k, expiry in self.used.items() if expiry > now}
            if signature in self.used:
                return False
            self.used[signature] = issued + 45
            return True


class DashboardHandler(console.ConsoleHandler):
    def _handle(self) -> None:
        if self.path not in ("/api/launch", "/api/activity"):
            return super()._handle()
        if not self._boundary():
            return
        header = self.headers.get("Authorization", "")
        if self.path == "/api/launch":
            if self.command != "POST" or self.headers.get("Origin") != f"http://127.0.0.1:{self.server.server_port}":
                return self._json(console.error(403, "请从本机启动器打开"))
            if header.startswith("Bearer ") and self.server.consume(header[7:]):
                return self._json(console.ApiResponse(200, {"token": self.server.token}))
        elif self.command == "GET" and hmac.compare_digest(header.encode(), ("Bearer " + self.server.token).encode()):
            return self._json(console.ApiResponse(200, self.server.api.snapshot()))
        self._json(console.error(401, "请重新打开管理界面"))


@contextmanager
def dashboard(folder: Path, worker: ServiceWorker, activity, *, launch: bool):
    """Publish only the launch key, and drain all handlers before the gateway exits."""
    path = folder / ".dashboard.json"
    with DashboardServer(SharedConsole(worker, activity)) as server:
        meta = {"port": server.server_port, "token": server.launch_key}
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            _publish_runtime(path, meta)
            if launch:
                # Some browser handlers wait for the browser to exit. The kernel
                # must reach serve_forever even while the handler is waiting.
                url = launch_url(folder)
                threading.Thread(target=_open_url, args=(url,), daemon=True).start()
            yield
        finally:
            _remove_published(path, meta)
            server.shutdown()
            thread.join()
