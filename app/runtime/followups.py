"""Bounded private follow-up queue. Keep only Source references and deadlines in session state."""

from __future__ import annotations

from dataclasses import replace
from math import isfinite

from .contracts import SessionState
from .policy.followup import closed_topics, declines_one_check_in, followup_delay, requested_followup
from .unread_context import UnreadSourceReader

MAX_ITEMS = 10
EXPIRY = 86400
IDLE_HOLDS = frozenset({"reply_cancelled", "reply_paused", "unfinished_turn"})


def valid_queue(raw: object) -> bool:
    """Reject malformed persisted references rather than falling back to arbitrary conversation."""
    return isinstance(raw, dict) and len(raw) <= MAX_ITEMS and all(
        isinstance(key, str) and key and type(due) in (int, float) and 0 < due < float("inf")
        for key, due in raw.items()
    )


def first(state: SessionState) -> str:
    """Resolve ties deterministically even after a sorted JSON round trip."""
    return min(state.followup_due, key=lambda key: (state.followup_due[key], key), default="")


def consume(state: SessionState, key: str) -> SessionState:
    """Remove only the claimed Source, even after another request arrived during delivery."""
    if not key or key not in state.followup_due:
        return state
    remaining = dict(state.followup_due)
    del remaining[key]
    return replace(state, followup_due=remaining, proactive_due_at=min(remaining.values(), default=0.0),
                   proactive_attempts=0)


def update(state: SessionState, reader: UnreadSourceReader, *, text: str, speaker: str,
           source_id: str, idle: float, now: float) -> SessionState:
    """Replace the same topic, close named items or preserve pending items across ordinary chat."""
    request = requested_followup(text)
    closed = closed_topics(text)
    delay = followup_delay(text, idle_seconds=idle)
    if closed is None:
        return replace(state, followup_due={}, proactive_due_at=0.0, proactive_attempts=0)
    if state.followup_due and not request and not closed:
        return state
    if not state.followup_due and not request:
        # A later buffer callback must not rearm idle chat after the attention gate.
        if state.last_reason in IDLE_HOLDS:
            delay = None
        return replace(state, proactive_due_at=now + delay if delay is not None and not closed else 0.0,
                       last_seen_at=now, proactive_attempts=0)

    keys = list(state.followup_due)
    if request:
        keys.append(source_id)
    sources = reader.sources_by_ids(keys)

    def valid(key: str) -> bool:
        source = sources.get(key)
        return bool(source and source.id == key and source.session_id == state.session_id
                    and source.speaker_id == speaker and source.role == "user")

    if request and (not source_id or not valid(source_id) or sources[source_id].text.strip() != text.strip()
                    or delay is None or not isfinite(delay)):
        return state

    selective = declines_one_check_in(text)
    check_ins = []
    remaining = {}
    for key, due in state.followup_due.items():
        if not valid(key) or now > due + EXPIRY:
            continue
        old = requested_followup(sources[key].text)
        if not old or (request and old.topic == request.topic):
            continue
        if selective:
            if old.check_in:
                check_ins.append(key)
        elif old.topic in closed:
            continue
        remaining[key] = due
    if selective and len(check_ins) == 1:
        del remaining[check_ins[0]]
    if request:
        remaining[source_id] = now + delay
    result = replace(state, followup_due=remaining, proactive_due_at=min(remaining.values(), default=0.0),
                     last_seen_at=now)
    if first(state) != first(result):
        result.proactive_attempts = 0
    return result
