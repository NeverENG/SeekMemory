"""Short-lived private turn fragments, kept out of system instructions and storage.

暂存私聊分段，不写入系统指令或持久化存储。
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace
import re

from ...app.runtime.contracts import RuntimeInput, WakeAction
from ...app.runtime.policy.attention import PRIVATE_PAUSE_SECONDS
from ...services.private_commands import command_name
from ...services.self_management import recognizes as manages_memory
from .platform_status import recognizes as checks_status
from .platforms import private_route
from .runtime import AstrBotRuntimeAdapter as Host

_PAUSE = re.compile(r"(?:请)?(?:暂停(?:一下)?(?:回复|回答)|等我(?:说|发|讲|贴)完再(?:回答|回复|回我))[。！!\s]*")
_RESUME = re.compile(r"(?:(?:我(?:已经)?)?(?:说|发|讲|贴)完了|(?:现在)?可以(?:回复|回答|回我)了|继续(?:回答|回复|吧)?)[。！!\s]*")


class PrivateTurns:
    """Retain bounded segments for a single speaker until explicit release / 限量保留同一发言人的片段，直到明确放行。"""

    def __init__(self):
        self.generation = object()
        self.pending: dict[tuple[str, str], tuple[float, str]] = {}
        self._captured_waits: dict[tuple[str, int], str] = {}

    def capture_wait(self, session: str, cursor: int | None, source_id: str) -> None:
        """Only a successful buffer callback binds an unfinished turn to its cursor."""
        if source_id and cursor is not None:
            self._captured_waits[session, cursor] = source_id
            if len(self._captured_waits) > 512:
                self._captured_waits.pop(next(iter(self._captured_waits)))

    def wait_source(self, session: str, cursor: int) -> str:
        """Arrival timestamps alone cannot distinguish two inputs in the same second."""
        return self._captured_waits.get((session, cursor), "")

    def wait_cursor(self, session: str, source_id: str) -> int:
        """Bound retry acknowledgments to a confirmed fragment, or zero after eviction."""
        return min((cursor for (owner, cursor), key in self._captured_waits.items()
                    if owner == session and key == source_id), default=0)

    def prepare(self, turn: RuntimeInput, now: float) -> RuntimeInput:
        """Classify without consuming a pause for stale input / 分类时不让迟到输入消耗暂停。"""
        for key, (at, _) in tuple(self.pending.items()):
            if not 0 <= now - at < PRIVATE_PAUSE_SECONDS:
                del self.pending[key]
        if not turn.private or not turn.speaker_id or not turn.session_id:
            return turn
        text = turn.text.strip()
        if _PAUSE.fullmatch(text):
            return replace(turn, kind="pause_reply")
        if (turn.session_id, turn.speaker_id) not in self.pending:
            return turn
        name = command_name(text)
        if (text.startswith("/") or manages_memory(name) or checks_status(name)
                or name in ("绑定主人", "收发验收", "查看平台状态")):
            return turn
        return replace(turn, kind="resume_reply" if _RESUME.fullmatch(text) else "paused_segment")

    def accept(self, event, turn: RuntimeInput, decision, now: float) -> None:
        """Commit only observed transitions and bind released text to one event / 仅提交有效状态变化，放行片段只绑定本次事件。"""
        if not turn.private or decision.reason in ("stale_event", "replayed_event"):
            return
        key = (turn.session_id, turn.speaker_id)
        _, previous = self.pending.pop(key, (now, ""))
        if decision.reason == "reply_paused":
            if turn.kind == "paused_segment":
                previous = (previous + "\n" + turn.text).strip()[-4096:]
            self.pending[key] = (now, previous)
            if len(self.pending) > 64:
                self.pending.pop(next(iter(self.pending)))
        elif previous and turn.kind == "resume_reply" and decision.action is WakeAction.REPLY:
            Host.set_extra(event, "_seekmemory_segments", (Host.attention_key(event, turn), previous, self.generation))

    def attach(self, event, turn: RuntimeInput, req) -> None:
        """Only prepend to the matching user prompt / 仅拼入匹配的用户提示。"""
        saved = Host.get_extra(event, "_seekmemory_segments")
        if (turn.private and saved and saved[2] is self.generation and saved[0] == Host.attention_key(event, turn)
                and isinstance(getattr(req, "prompt", None), str)):
            prefix = saved[1] + "\n"
            if not req.prompt.startswith(prefix):
                req.prompt = prefix + req.prompt


@dataclass(frozen=True)
class PendingReply:
    """Event-local response until confirmation, never audit uncommitted text.

    回复在确认前仅随事件暂存，不将未发出的正文写入审计。
    """

    generation: object
    run_id: str
    session_id: str
    event_id: str
    user_source_id: str
    turn_id: str
    cursor: int
    text: str = field(repr=False)
    speaker_id: str
    recall_ids: tuple[str, ...]

    @classmethod
    def capture(cls, event, run_id: str, text: str, generation: object) -> PendingReply | None:
        """Require stable private input and result capabilities / 要求稳定的私聊输入和结果接口。"""
        cursor = Host.read_through_seq(event)
        if (not callable(getattr(event, "get_result", None))
                or not private_route(event, event.unified_msg_origin, str(event.get_sender_id()))
                or not run_id or not Host.event_id(event) or not Host.user_source_id(event)
                or cursor is None or not Host.turn_id(event)):
            return None
        return cls(generation, run_id, event.unified_msg_origin, Host.event_id(event), Host.user_source_id(event),
                   Host.turn_id(event), cursor, text, str(event.get_self_id()), tuple(Host.recall_ids(event)))

    def matches(self, event, run_id: str, generation: object) -> bool:
        """Reject a reused event or replaced input / 拒绝被复用的事件或被替换的输入。"""
        return (self.generation is generation and run_id == self.run_id
                and private_route(event, self.session_id, str(event.get_sender_id()))
                and Host.event_id(event) == self.event_id and Host.user_source_id(event) == self.user_source_id
                and Host.turn_id(event) == self.turn_id and Host.read_through_seq(event) == self.cursor)
