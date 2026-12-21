"""Content-free request counters for the loopback gateway.

Only routes, status codes and timings are recorded: no message bodies, tokens,
session identifiers or peer addresses. The counters exist so an operator can tell
"busy" from "dead" without reading logs.
"""

from __future__ import annotations

import threading


class GatewayMetrics:
    """Thread-safe counters shared by HTTP handler threads and the worker."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._by_status: dict[str, int] = {}
        self._by_route: dict[str, int] = {}
        self._in_flight = 0
        self._max_in_flight = 0
        self._rejected = 0
        self._timed_out = 0
        self._slowest_ms = 0.0
        self._last_ms = 0.0
        self._total = 0

    def begin(self) -> None:
        with self._lock:
            self._in_flight += 1
            self._max_in_flight = max(self._max_in_flight, self._in_flight)

    def finish(self, route: str, status: int, elapsed_ms: float) -> None:
        key = str(status)
        with self._lock:
            self._in_flight = max(0, self._in_flight - 1)
            self._total += 1
            self._by_status[key] = self._by_status.get(key, 0) + 1
            self._by_route[route] = self._by_route.get(route, 0) + 1
            self._last_ms = round(elapsed_ms, 3)
            self._slowest_ms = max(self._slowest_ms, elapsed_ms)

    def reject(self) -> None:
        with self._lock:
            self._rejected += 1

    def timed_out(self) -> None:
        with self._lock:
            self._timed_out += 1

    def snapshot(self) -> dict:
        with self._lock:
            return {
                "requests": self._total,
                "by_status": dict(sorted(self._by_status.items())),
                "by_route": dict(sorted(self._by_route.items())),
                "in_flight": self._in_flight,
                "max_in_flight": self._max_in_flight,
                "rejected": self._rejected,
                "timed_out": self._timed_out,
                "last_ms": self._last_ms,
                "slowest_ms": round(self._slowest_ms, 3),
            }
