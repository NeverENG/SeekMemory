"""Serve the existing Dashboard on a separate port with one shared gateway worker."""
from __future__ import annotations

from collections.abc import Callable
from contextlib import contextmanager
from http.client import HTTPConnection, HTTPException
import hmac
import json
from pathlib import Path
import re
import secrets
import stat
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


_REOPEN = "请重新打开管理界面"
_RECOVERY = ("请先等待网关启动完成再试。若仍失败，请核对并正常停止原网关，"
             "使用原 --data-dir 和 --panel 重新启动，保留记忆库。")


class DashboardUnavailable(Exception):
    """Safe, static messages only. Discovery files and HTTP responses stay local."""


def existing_dashboard(folder: Path) -> dict | None:
    """Probe a published Dashboard without creating a ticket or sending any credential."""
    path = folder / ".dashboard.json"
    try:
        try:
            meta = path.lstat()
        except FileNotFoundError:
            return None
        if not stat.S_ISREG(meta.st_mode) or meta.st_size > 8192:
            raise ValueError
        if meta.st_mtime_ns < (folder / "runtime.json").stat().st_mtime_ns:
            raise ValueError
        with path.open("rb") as handle:
            raw = handle.read(8193)
        if len(raw) > 8192:
            raise ValueError
        info = json.loads(raw)
        port, key = info["port"], info["token"]
        if (type(port) is not int or not 1 <= port <= 65535 or not isinstance(key, str)
                or not re.fullmatch(r"[A-Za-z0-9_-]{43}", key)):
            raise ValueError
    except (OSError, KeyError, TypeError, ValueError, RecursionError):
        raise DashboardUnavailable(".dashboard.json 无法读取、格式无效或早于当前网关。" + _RECOVERY) from None

    conn = HTTPConnection("127.0.0.1", port, timeout=2)
    try:
        # A healthy Dashboard rejects anonymous activity reads before touching the worker.
        conn.request("GET", "/api/activity")
        response = conn.getresponse()
        if response.status != 401:
            raise ValueError
        data = response.read(2049)
        if len(data) > 2048 or json.loads(data) != console.error(401, _REOPEN).data:
            raise ValueError
    except (OSError, HTTPException, ValueError, RecursionError, OverflowError):
        raise DashboardUnavailable(".dashboard.json 指向的管理页无响应或服务不匹配。" + _RECOVERY) from None
    finally:
        conn.close()
    return info


def _ticket(meta: dict) -> str:
    nonce = f"{int(time.time())}.{secrets.token_hex(16)}"
    return f"http://127.0.0.1:{meta['port']}/#launch={nonce}.{_sign(meta['token'], nonce)}"


def launch_url(folder: Path, *, before_launch: Callable[[], None] | None = None) -> str:
    """Validate before optional setup and mint the single-use ticket only afterwards."""
    meta = existing_dashboard(folder)
    if meta is None:
        raise FileNotFoundError("尚未发现 .dashboard.json。" + _RECOVERY)
    if before_launch:
        before_launch()
    return _ticket(meta)


def open_browser(folder: Path, *, before_launch: Callable[[], None] | None = None) -> None:
    _open_url(launch_url(folder, before_launch=before_launch))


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
        self._json(console.error(401, _REOPEN))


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
                url = _ticket(meta)
                threading.Thread(target=_open_url, args=(url,), daemon=True).start()
            yield
        finally:
            _remove_published(path, meta)
            server.shutdown()
            thread.join()
