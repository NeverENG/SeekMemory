"""Compose real loopback runtime ingress with existing capture and disclosed recall.

将真实本机运行时入口接到既有捕获及已披露的召回，不另写记忆。
"""

from __future__ import annotations

import datetime
import math
import time
from typing import Callable

from app.runtime import AgentRuntime, InMemoryStateStore
from adapters.host_gateway import HostGateway, HostRequest


def _event_at(value: float) -> str:
    """Match DSH's Date(eventTime * 1000).toISOString for legacy Source timestamps.

    匹配旧 DSH 消息捕获时的毫秒级 UTC 时间格式。
    """
    try:
        seconds = float(value or 0.0)
        if not math.isfinite(seconds) or seconds <= 0:
            return ""
        # JavaScript Date truncates sub-millisecond precision before formatting.
        millis = math.trunc(seconds * 1000)
        return (datetime.datetime.fromtimestamp(millis / 1000, datetime.timezone.utc)
                .isoformat(timespec="milliseconds").replace("+00:00", "Z"))
    except (TypeError, ValueError, OverflowError, OSError):
        return ""


_INPUT_FIELDS = frozenset({
    "session_id", "text", "speaker_id", "scene", "conversation_id", "thread_id",
    "self_id", "role", "event_id", "kind", "private", "mentioned", "question",
    "addressed", "reply_to_me", "event_time", "received_at", "unread_count", "unread_seq",
})


def _valid_input(facts: dict) -> bool:
    """Validate wire facts before the irreversible Source capture / 写入 Source 前校验入站事实.

    Unknown keys are ignored rather than rejected: a newer host may always add a field,
    and failing the whole capture would lose the evidence. They are counted separately.
    """
    strings = {"session_id", "text", "speaker_id", "scene", "conversation_id", "thread_id",
               "self_id", "role", "event_id", "kind"}
    flags = {"private", "mentioned", "question", "addressed", "reply_to_me"}
    timestamps = {"event_time", "received_at"}
    cursors = {"unread_count", "unread_seq"}
    if not isinstance(facts, dict) or not isinstance(facts.get("session_id"), str) \
            or not facts["session_id"] or not isinstance(facts.get("text"), str) \
            or not facts["text"].strip() or facts.get("kind", "message") != "message":
        return False
    for key, value in facts.items():
        if key in strings:
            if not isinstance(value, str):
                return False
        elif key in flags:
            if type(value) is not bool:
                return False
        elif key in timestamps:
            if type(value) not in (int, float) or not math.isfinite(value) or value < 0:
                return False
        elif key in cursors:
            if type(value) is not int or value < 0:
                return False
        # Any other key is additive host metadata; see the docstring above.
    return True


def _delivery_fields(body: dict) -> tuple[int, tuple[str, ...], int | None] | None:
    """Validate optional delivery fields before they reach runtime state.

    Returns ``None`` when a field has the wrong type; the caller maps that to a 400
    instead of letting a conversion error surface as an internal 500.
    """
    raw_chars = body.get("response_chars")
    if raw_chars is None:
        response_chars = 0
    elif type(raw_chars) is int and raw_chars >= 0:
        response_chars = raw_chars
    else:
        return None
    raw_calls = body.get("tool_calls")
    if raw_calls is None:
        tool_calls: tuple[str, ...] = ()
    elif isinstance(raw_calls, (list, tuple)) and all(isinstance(item, str) for item in raw_calls):
        tool_calls = tuple(raw_calls)
    else:
        return None
    seq = body.get("read_through_seq")
    if seq is not None and (type(seq) is not int or seq < 0):
        return None
    return response_chars, tool_calls, seq


class RuntimeIngress:
    """Accept DSH runtime events without replacing Source/Buffer or disclosure owners.

    接收 DSH 运行时事件，不取代 Source/Buffer 写入及披露的原所有者。
    """

    def __init__(self, *, owner: str, capture: Callable[[dict], tuple[int, dict]],
                 recall: Callable[[dict], tuple[int, dict]]) -> None:
        self.owner = owner
        self.capture = capture
        self.recall = recall
        # Fields a newer host sent that this kernel does not know; exposed by /status.
        self.ignored_fields: dict[str, int] = {}
        # The live memory store remains authoritative; runtime decision state is process-local.
        self.runtime = AgentRuntime(InMemoryStateStore(), clock=time.time)

    def _accept_unknown(self, facts: dict) -> dict:
        """Drop additive host fields instead of failing the whole capture."""
        for key in facts:
            if key not in _INPUT_FIELDS:
                self.ignored_fields[key] = self.ignored_fields.get(key, 0) + 1
        return {key: value for key, value in facts.items() if key in _INPUT_FIELDS}

    def _allowed(self, body: dict) -> bool:
        return not body.get("subject_key") or str(body["subject_key"]) == self.owner

    def event(self, body: dict) -> tuple[int, dict]:
        """Capture evidence once, then let AgentRuntime observe the accepted input.

        原路径接纳证据后，由 AgentRuntime 观察已接纳输入。
        """
        if not isinstance(body, dict):
            return 400, {"error": "bad_request"}
        if not self._allowed(body):
            return 403, {"error": "subject_mismatch"}
        kind = str(body.get("kind") or "")
        if kind == "accept_user":
            try:
                facts = body.get("input")
                if not isinstance(facts, dict):
                    return 400, {"error": "invalid_runtime_input"}
                facts = self._accept_unknown(facts)
                if not _valid_input(facts):
                    return 400, {"error": "invalid_runtime_input"}
                event = HostGateway.project(HostRequest(**facts))
                event_id = str(body.get("event_id") or event.event_id or "")
            except (TypeError, ValueError, OverflowError):
                return 400, {"error": "invalid_runtime_input"}
            # The fixed subject can label a whole group. Only bind private owner
            # events with stable IDs, preserving legacy content-derived Source IDs.
            speaker = self.owner if (
                event_id and body.get("subject_key") == self.owner and event.speaker_id == self.owner
                and event.private and event.scene == "private"
            ) else ""
            status, saved = self.capture({
                "subject_key": self.owner, "session": event.session_id, "role": "user", "speaker": speaker,
                "text": event.text, "msg_id": event_id, "at": _event_at(event.event_time),
            })
            if status != 200:
                return status, saved
            receipt = self.runtime.accept_user(event, event_id=event_id, now=time.time())
            return 200, {
                "decision": {
                    "action": receipt.decision.action.value,
                    "reason": receipt.decision.reason,
                    "attention": receipt.decision.attention.value,
                    "must_reply": receipt.decision.must_reply,
                },
                "source_id": saved["source_id"],
                "turn_id": event_id or saved["source_id"],
                "read_through_seq": receipt.read_through_seq,
            }
        if kind == "record_reply":
            text = body.get("text")
            at = body.get("at") or ""
            if not isinstance(text, str) or not text.strip() or not isinstance(at, str):
                return 400, {"error": "invalid_runtime_reply"}
            status, saved = self.capture({
                "subject_key": self.owner, "session": str(body.get("session_id") or ""),
                "role": "assistant", "speaker": "assistant", "text": text,
                "msg_id": str(body.get("turn_id") or ""), "at": at,
                "reply_to": str(body.get("reply_to") or ""),
            })
            if status != 200:
                return status, saved
            return 200, {
                "run_id": str(body.get("run_id") or ""),
                "session_id": str(body.get("session_id") or ""),
                "turn_id": str(body.get("turn_id") or saved["source_id"]),
                "assistant_source_id": saved["source_id"], "response_chars": len(text),
            }
        if kind == "record_delivery":
            reply = _delivery_fields(body)
            if reply is None:
                return 400, {"error": "invalid_runtime_reply"}
            response_chars, tool_calls, read_through_seq = reply
            self.runtime.record_delivery(
                run_id=str(body.get("run_id") or ""), session_id=str(body.get("session_id") or ""),
                decision=str(body.get("decision") or "reply"),
                reason=str(body.get("reason") or "delivered"),
                response_chars=response_chars,
                tool_calls=tool_calls,
                user_source_id=str(body.get("user_source_id") or ""),
                assistant_source_id=str(body.get("assistant_source_id") or ""),
                read_through_seq=read_through_seq, now=time.time(),
            )
            return 200, {"accepted": True}
        if kind == "record_error":
            self.runtime.record_error(
                run_id=str(body.get("run_id") or ""), session_id=str(body.get("session_id") or ""),
                decision=str(body.get("decision") or "reply"), reason=str(body.get("reason") or "error"),
                error=str(body.get("error") or "host_error"),
                user_source_id=str(body.get("user_source_id") or ""),
                assistant_source_id=str(body.get("assistant_source_id") or ""),
            )
            return 200, {"accepted": True}
        if kind == "action_result":
            # No action ledger is wired into this process. Acknowledging would claim an
            # audit record that does not exist, so report the gap explicitly instead.
            return 501, {"error": "not_implemented"}
        return 400, {"error": "unsupported_event"}

    def context(self, body: dict) -> tuple[int, dict]:
        """Adapt the runtime transport to the existing disclosure and budget owner.

        复用已有召回披露与预算，不另起记忆规则。
        """
        if not isinstance(body, dict):
            return 400, {"error": "bad_request"}
        if not self._allowed(body):
            return 403, {"error": "subject_mismatch"}
        private = body.get("private", False)
        if type(private) is not bool:
            return 400, {"error": "invalid_private_flag"}
        status, result = self.recall({
            "subject_key": self.owner,
            "query": str(body.get("query") or body.get("value") or ""),
            "speaker": str(body.get("speaker_id") or ""),
            "private": private,
            "budget_chars": body.get("budget_chars"),
            "k": body.get("k"),
        })
        if status != 200:
            return status, result
        return 200, {"text": result["block"], "info": result["info"]}
