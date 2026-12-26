"""Read Source-backed pending topics for proactive candidates without queue consumption.

读取由原始消息支持的待处理话题作为主动候选，不消费队列。
"""

from __future__ import annotations

from collections.abc import Callable
from .time import utc8_timestamp

try:
    from ...app.runtime.followups import first
    from ...app.runtime.policy.followup import followup_delay, requested_followup
    from ...app.runtime.topics import TopicCandidate
except ImportError:  # Top-level adapter imports / 顶层适配器导入。
    from app.runtime.followups import first
    from app.runtime.policy.followup import followup_delay, requested_followup
    from app.runtime.topics import TopicCandidate


class AstrBotTopicSource:
    """Read existing pending evidence without consuming queue state / 读取既有待处理证据，不消费队列状态。"""

    def __init__(self, buffer, *, sources=None, may_remember: Callable[[str, str], bool] | None = None,
                 idle_seconds: float = 1800, state_for: Callable | None = None) -> None:
        self.state_for = state_for
        self.buffer = buffer
        self.sources = sources
        self.may_remember = may_remember
        self.idle_seconds = idle_seconds

    def _requested(self, session_id: str, now: float) -> list[TopicCandidate] | None:
        """An empty list vetoes fallback. Only ordinary input can use pending topics."""
        state = self.state_for(session_id) if self.state_for else None
        queued = first(state) if state else ""
        key = queued
        if not key:
            latest = self.sources.latest_user_source(session_id)
            if not latest:
                return []
            key = latest["id"]
        elif not 0 <= now - state.followup_due[key] <= 86400:
            return []
        source = self.sources.sources_by_ids([key]).get(key)
        if (source is None or source.session_id != session_id or source.role != "user"
                or not source.speaker_id or self.may_remember is None
                or not self.may_remember(session_id, source.speaker_id)):
            return []
        delay = followup_delay(source.text, idle_seconds=self.idle_seconds)
        if delay is None:
            return []
        request = requested_followup(source.text)
        if request is None:
            return [] if queued else None
        if session_id.split(":")[1:] != ["FriendMessage", source.speaker_id] or session_id.startswith(":"):
            return []
        at = utc8_timestamp(source.at)
        if not at or not 0 <= now - at - delay <= 86400:
            return []
        return [TopicCandidate(
            text=request.message, kind="requested_followup", memory_ids=(key,),
            reason="explicit_private_request",
        )]

    def candidates(
        self, session_id: str, *, now: float, limit: int = 1
    ) -> list[TopicCandidate]:
        """Read bounded candidates for one session using existing validity rules / 按既有有效规则限量读取一个会话的候选。"""
        if limit <= 0:
            return []
        if self.sources is not None:
            requested = self._requested(session_id, now)
            if requested is not None:
                return requested
        if self.buffer is None:
            return []
        try:
            groups = [
                rows
                for session, _topic_id, rows in self.buffer.topics()
                if str(session) == str(session_id)
            ]
        except Exception:  # noqa: BLE001 - Missing evidence disables proactive topics / 缺少证据时无主动话题。
            return []
        candidates: list[TopicCandidate] = []
        for rows in reversed(groups):
            users = [
                row for row in rows
                if str(getattr(row, "role", "")) == "user"
                and str(getattr(row, "text", "") or "").strip()
            ]
            if not users:
                continue
            last = users[-1]
            # A superseded request must never reappear as free-form conversation.
            if (requested_followup(last.text) is not None
                    or followup_delay(last.text, idle_seconds=0) is None):
                continue
            memory_ids = tuple(
                str(getattr(row, "source_id", "") or "")
                for row in rows
                if str(getattr(row, "source_id", "") or "")
            )
            candidates.append(TopicCandidate(
                text=str(last.text).strip(),
                kind="unfinished_topic",
                score=0.0,
                memory_ids=memory_ids,
                reason="source_backed_pending_topic",
            ))
            if len(candidates) >= limit:
                break
        return candidates
