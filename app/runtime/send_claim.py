"""Recheck the background scheduling claim at the synchronous host-call boundary."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import Callable

from .contracts import SessionState, SessionStateStore
from .runs import RunHandle, RunSupersededError
from .transitions import proactive_changed
from .writeback import DeliveryWritebacks


class SendBlocked(RunSupersededError):
    """A schedule was revoked or could not be verified before the send."""

    def __init__(self, claim: SendClaim, code: str) -> None:
        self.claim = claim
        self.code = code
        super().__init__(code)


@dataclass(frozen=True, repr=False)
class SendClaim:
    """Check both a claimed schedule and optional run admission without changing either."""

    store: SessionStateStore
    writebacks: DeliveryWritebacks
    lane_id: str
    claimed: SessionState
    run_id: str
    handle: RunHandle | None
    through: int | None = None  # Proactive messages do not acknowledge unread input.
    enabled: Callable[[], bool] | None = None
    topic_current: Callable[[], bool] | None = None
    interrupted: asyncio.Event | None = None

    def raise_if_invalid(self) -> None:
        """Check before opening an audit attempt and again inside the action boundary."""
        if self.handle is not None:
            self.handle.raise_if_invalid()
        # A cancelled batch is final even if a later gate fails. Recheck after callbacks below.
        # 已撤销的批次优先于开关故障，回调期间发生的中断仍在下方复核。
        if self.interrupted is not None and self.interrupted.is_set():
            raise SendBlocked(self, "superseded")
        try:
            enabled = self.enabled is None or self.enabled()
        except Exception as exc:
            raise SendBlocked(self, "state_unavailable") from exc
        if not enabled:
            raise SendBlocked(self, "disabled")
        if self.writebacks.for_session(self.lane_id) is not None:
            raise SendBlocked(self, "writeback_pending")
        try:
            current = self.store.get(self.lane_id)
            if current.session_id != self.lane_id or self.claimed.session_id != self.lane_id:
                raise ValueError("session mismatch")
            if self.through is None:
                revoked = (
                    proactive_changed(current, self.claimed)
                    or current.quiet_until != self.claimed.quiet_until
                    or current.last_proactive_at != self.claimed.last_proactive_at
                    or current.ignored_streak != self.claimed.ignored_streak
                    or (self.topic_current is not None and not self.topic_current())
                )
            else:
                # A new ambient message can extend the existing wait in legacy mode.
                # An explicit request to wait supersedes only an older batch.
                # 明确要求等发完时只拦截之前的批次，新批次到期仍能发送。
                revoked = (
                    (current.wait_until <= 0 and current.next_retry_at <= 0)
                    or (current.last_unread_seq > self.claimed.last_unread_seq
                        and current.last_reason == "unfinished_turn")
                    or current.last_dispatched_source_id != self.claimed.last_dispatched_source_id
                    or current.dispatch_attempts != self.claimed.dispatch_attempts
                    or current.next_retry_at != self.claimed.next_retry_at
                    or (current.read_through_seq > self.claimed.read_through_seq
                        and current.read_through_seq >= self.through)
                )
        except Exception as exc:
            raise SendBlocked(self, "state_unavailable") from exc
        if revoked or (self.interrupted is not None and self.interrupted.is_set()):
            raise SendBlocked(self, "superseded")

    def mark_action_started(self) -> None:
        """Do not yield between the final check and entering the host port."""
        self.raise_if_invalid()
        if self.handle is not None:
            self.handle.mark_action_started()
