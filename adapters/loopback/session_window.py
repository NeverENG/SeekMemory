"""Single-worker Gateway admission. Keep live work resident and park settled cursors.

单工作线程的会话准入。未完成的任务常驻，已结清的游标按需转存。
"""
from __future__ import annotations

from collections import OrderedDict
from dataclasses import asdict
import time

from app.runtime import InMemoryStateStore, SessionState
from app.runtime.replay_index import ReplayIndex


def _settled(state: SessionState) -> bool:
    return (not state.unread_count and not state.unread_sources
            and state.read_through_seq == state.last_unread_seq
            and not state.followup_due and not state.proactive_due_at
            and not state.next_retry_at and not state.dispatch_attempts)


class SessionWindow(InMemoryStateStore):
    """Stage reads and spill before capture. Only get/put commits a new resident."""

    def __init__(self, *, capacity: int) -> None:
        super().__init__(capacity=capacity)
        self._idle: OrderedDict[str, None] = OrderedDict()
        self._cold = ReplayIndex[str, dict](dict, dict)
        self._prepared: SessionState | None = None

    def prepare(self, session_id: str) -> bool:
        """No fallible cold I/O is left between capture and observation."""
        self._prepared = None
        if session_id in self._items:
            return True
        try:
            incoming = self._cold.get(session_id)
            if not self.can_accept(session_id):
                now = time.time()
                for _ in range(len(self._idle)):
                    key = next(iter(self._idle))
                    old = self._items[key]
                    if max(old.wait_until, old.quiet_until) > now:
                        self._idle.move_to_end(key)
                        continue
                    if _settled(old):
                        self._cold[key] = asdict(old)
                        del self._items[key]
                        del self._idle[key]
                        break
                    del self._idle[key]
                else:
                    return False
        except OSError:
            return False
        self._prepared = SessionState(**incoming) if incoming else SessionState(session_id=session_id)
        return True

    def get(self, session_id: str) -> SessionState:
        """Restore high-water marks before the runtime computes a new cursor."""
        if session_id not in self._items:
            if self._prepared is None or self._prepared.session_id != session_id:
                if not self.prepare(session_id):
                    raise OverflowError("session capacity reached")
            assert self._prepared is not None
            self.put(self._prepared)
            self._prepared = None
        return self._items[session_id]

    def put(self, state: SessionState) -> None:
        """Only successful writes change the recycling order."""
        super().put(state)
        self._idle.pop(state.session_id, None)
        if _settled(state):
            self._idle[state.session_id] = None
