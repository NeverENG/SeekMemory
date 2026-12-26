"""Single-writer job worker for the loopback gateway.

The worker thread constructs and owns ``MemoryService``, so the SQLite connection
and the in-memory Cache keep their single-thread ownership. HTTP handler threads
only enqueue work and read the last status snapshot; they never touch the store.
"""

from __future__ import annotations

import queue
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from .runtime import MemoryService

JOB_TIMEOUT_SECONDS = 30.0


@dataclass
class WorkItem:
    """One queued memory call and the result the handler will send."""

    route: str
    body: dict | None = None
    query: dict[str, str] = field(default_factory=dict)
    done: threading.Event = field(default_factory=threading.Event)
    result: tuple[int, dict] | None = None
    local_call: Callable[[MemoryService], tuple[int, dict]] | None = None


class ServiceWorker:
    """Serialize memory work on one thread and keep the latest status snapshot."""

    def __init__(self, data_dir: Path, config: dict[str, Any] | None, *, quiet: bool,
                 max_queue: int = 8,
                 factory: Callable[..., MemoryService] = MemoryService) -> None:
        self.max_queue = max(1, int(max_queue))
        self._data_dir = data_dir
        self._config = dict(config or {})
        self._quiet = quiet
        self._factory = factory
        self._queue: queue.Queue[WorkItem | None] = queue.Queue(maxsize=self.max_queue)
        self._ready = threading.Event()
        self._startup_error: BaseException | None = None
        self._thread = threading.Thread(target=self._run, name="seekmemory-worker", daemon=True)
        self._lock = threading.Lock()
        self._status: dict | None = None
        self._fingerprint = ""
        self._stopped = False

    # ---------- lifecycle ----------

    def start(self) -> None:
        """Start the worker and wait until the service exists or startup fails."""
        self._thread.start()
        if not self._ready.wait(30):
            raise TimeoutError("memory worker did not become ready")
        if self._startup_error is not None:
            raise self._startup_error

    def shutdown(self) -> None:
        """Ask the worker to close the store and wait for it to finish."""
        if self._stopped:
            return
        self._stopped = True
        try:
            self._queue.put_nowait(None)
        except queue.Full:
            pass
        self._thread.join(10)

    # ---------- submission ----------

    def submit(self, item: WorkItem, *, timeout: float = 0.05) -> bool:
        """Enqueue one item; false means the bounded queue is full."""
        try:
            self._queue.put(item, timeout=timeout)
            return True
        except queue.Full:
            return False

    def depth(self) -> int:
        return self._queue.qsize()

    def fingerprint(self) -> str:
        """Short, non-reversible subject fingerprint advertised by /healthz."""
        return self._fingerprint

    def status_snapshot(self) -> dict | None:
        with self._lock:
            return None if self._status is None else dict(self._status)

    # ---------- worker thread ----------

    def _remember(self, service: MemoryService) -> None:
        try:
            _code, payload = service.status()
        except Exception:  # A status failure must not kill the worker.
            return
        with self._lock:
            self._status = dict(payload)

    def _dispatch(self, service: MemoryService, item: WorkItem) -> tuple[int, dict]:
        if item.local_call is not None:
            return item.local_call(service)
        handler = getattr(service, item.route)
        # POST routes carry a body; GET routes always receive their query mapping.
        return handler(item.body) if item.body is not None else handler(item.query)

    def _run(self) -> None:
        try:
            service = self._factory(self._data_dir, self._config, quiet=self._quiet)
        except BaseException as exc:  # surfaced to start()
            self._startup_error = exc
            self._ready.set()
            return
        try:
            self._remember(service)
            try:
                self._fingerprint = service.subject_fingerprint()
            except Exception:  # A missing fingerprint must not block startup.
                self._fingerprint = ""
            self._ready.set()
            while True:
                item = self._queue.get()
                if item is None:
                    return
                try:
                    item.result = self._dispatch(service, item)
                except Exception:  # Content-free failure; details stay out of the response.
                    item.result = (500, {"error": "internal_error"})
                finally:
                    # Refresh before waking the caller so /status cannot lag its own write.
                    self._remember(service)
                    item.done.set()
        finally:
            try:
                service.store.close()
            except Exception:
                pass
