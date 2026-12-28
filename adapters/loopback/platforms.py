"""Process-local counters for authenticated host traffic, separate from public probes."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from threading import Lock
import time


# Only protocol labels can enter the table. A header is a hint, never an identity.
_LABELS = frozenset({
    "dsh", "astrbot", "qq", "qq_official", "onebot", "telegram", "wechat",
    "wecom", "discord", "feishu", "dingtalk", "slack", "webchat",
})


@dataclass
class _Activity:
    requests: int = 0
    errors: int = 0
    captures: int = 0
    recalls: int = 0
    deliveries: int = 0
    host_errors: int = 0
    extractions: int = 0
    last_seen_at: float = 0
    last_status: int = 0
    health: str = "unknown"

    def record(self, route: str, kind: str, status: int) -> None:
        self.requests += 1
        self.last_seen_at = time.time()
        self.last_status = status
        self.health = "ok" if 200 <= status < 300 else "error"
        if route == "runtime_event" and kind == "record_error" and status == 501:
            self.host_errors += 1
        if self.health == "error":
            self.errors += 1
            return
        if route == "capture" or (route == "runtime_event" and kind in ("accept_user", "record_reply")):
            self.captures += 1
        elif route in ("recall", "runtime_context"):
            self.recalls += 1
        elif route == "runtime_event" and kind == "record_delivery":
            self.deliveries += 1
        elif route == "runtime_event" and kind == "record_error":
            self.host_errors += 1
        elif route == "extract_commit":
            self.extractions += 1


class PlatformActivity:
    """Bounded and independent of the memory worker. No Source or account lookup."""

    def __init__(self) -> None:
        self._lock = Lock()
        self._rows: dict[str, _Activity] = {}

    def record(self, labels: list[str], route: str, kind: str, status: int) -> None:
        label = labels[0].strip().lower() if len(labels) == 1 else ""
        with self._lock:
            row = self._rows.setdefault(label if label in _LABELS else "other", _Activity())
            row.record(route, kind, status)

    def snapshot(self) -> list[dict]:
        with self._lock:
            return [{"platform": key, **asdict(value)} for key, value in sorted(self._rows.items())]
