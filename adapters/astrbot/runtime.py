"""Map event fields and correlation extras without importing SDK event types.

映射事件字段及关联附加值，不导入 SDK 事件类型。
"""

from __future__ import annotations

from dataclasses import dataclass, replace

from .time import utc8_timestamp
from .events import event_id as host_event_id, to_host_request

try:
    from ..host_gateway import HostGateway
    from ...app.runtime.contracts import (
        RunDecision,
        RuntimeInput,
        UserRunReceipt,
        WakeAction,
    )
    from ...app.runtime.recorder import RecordedReply
    from ...core.domain.memory.source import make_source_id
    from ...app.runtime.tools import ToolPolicy, trace_tool_call
except ImportError:
    from adapters.host_gateway import HostGateway
    from app.runtime.contracts import (
        RunDecision,
        RuntimeInput,
        UserRunReceipt,
        WakeAction,
    )
    from app.runtime.recorder import RecordedReply
    from core.domain.memory.source import make_source_id
    from app.runtime.tools import ToolPolicy, trace_tool_call


@dataclass(frozen=True)
class _AttentionBinding:
    """One gate decision and its input fingerprint / 同一条输入的决策和指纹。"""

    key: str
    receipt: UserRunReceipt


@dataclass(frozen=True)
class _DeliveryBinding:
    """Immutable acknowledgement boundary for one captured reply, without message text."""

    reply: RecordedReply
    event_id: str
    user_source_id: str
    read_through_seq: int | None


class AstrBotRuntimeAdapter:
    """Map event data and correlation extras without importing host event types / 映射事件数据及关联附加值，不导入宿主事件类型。"""

    @staticmethod
    def from_event(event, text: str, umo: str, sender: str,
                   unread_count: int = 0, unread_seq: int = 0,
                   received_at: float | None = None, owner_id: str = "",
                   names: tuple[str, ...] = (),
                   clock=None) -> RuntimeInput:
        """Use the single host-event mapper and supplied clock / 使用唯一宿主事件映射及给定时钟。"""
        mapped = to_host_request(
            event, session_id=umo, owner_id=owner_id, names=names,
            unread_count=unread_count, unread_seq=unread_seq, received_at=received_at,
            clock=clock,
        )
        value = str(text or "")
        request = replace(
            mapped,
            session_id=str(umo or ""),
            text=value,
            speaker_id=str(sender or ""),
            mentioned=mapped.mentioned,
            question=("?" in value or "\uff1f" in value),
        )
        return HostGateway.project(request)

    @staticmethod
    def source_event_time(source: dict | None) -> float:
        """Convert a known persisted Source instant; unknown legacy time returns zero / 转换已知持久原始消息时刻，未知旧时间返回零。"""
        raw = str((source or {}).get("at") or "")
        return utc8_timestamp(raw)

    @staticmethod
    def event_id(event) -> str:
        """Read one stable platform event identity for callback correlation / 读取用于回调关联的稳定平台事件身份。"""
        return host_event_id(event)

    @staticmethod
    def get_extra(event, key: str, default=None):
        """Read event correlation metadata with existing fallback / 按既有回退读取事件关联元数据。"""
        try:
            return event.get_extra(key, default)
        except Exception:
            return default

    @staticmethod
    def set_extra(event, key: str, value) -> None:
        """Write event correlation metadata at the host edge / 在宿主适配处写入事件关联元数据。"""
        try:
            event.set_extra(key, value)
        except Exception:  # noqa: BLE001 - Isolate host metadata failures / 隔离宿主元数据失败。
            return

    @classmethod
    def turn_id(cls, event) -> str:
        """Read or derive the existing stable user-turn identity / 读取或派生既有稳定用户轮次身份。"""
        return str(cls.get_extra(event, "_seekmemory_turn_id", "") or "")

    @classmethod
    def user_source_id(cls, event) -> str:
        """Read the bound immutable user Source identity / 读取已绑定不可变用户原始消息身份。"""
        return str(cls.get_extra(event, "_seekmemory_source_id", "") or "")

    @classmethod
    def reply_turn_id(cls, event, text: str) -> str:
        """Read the reply turn identity with its existing legacy fallback / 按既有旧回退读取回复轮次身份。"""
        existing = cls.turn_id(event)
        if existing:
            return existing
        try:
            return make_source_id(
                session_id=str(getattr(event, "unified_msg_origin", "") or ""),
                speaker_id=str(event.get_sender_id()),
                role="assistant",
                text=str(text or ""),
            )
        except Exception:
            return ""

    @classmethod
    def assistant_source_id(cls, event) -> str:
        """Read the bound immutable assistant Source identity / 读取已绑定不可变助手原始消息身份。"""
        return str(cls.get_extra(event, "_seekmemory_assistant_source_id", "") or "")

    @classmethod
    def reply_chars(cls, event) -> int:
        """Read observed assistant reply length / 读取观察到的助手回复长度。"""
        try:
            return int(cls.get_extra(event, "_seekmemory_reply_chars", 0) or 0)
        except (TypeError, ValueError):
            return 0

    @classmethod
    def recall_ids(cls, event) -> tuple[str, ...]:
        """Read normalized final included memory IDs / 读取规范化的最终包含记忆编号。"""
        raw = cls.get_extra(event, "_seekmemory_recall_ids", ()) or ()
        return tuple(str(item) for item in raw)

    @classmethod
    def tool_calls(cls, event) -> tuple:
        """Read recorded tool names without arguments/results / 读取已记录工具名称，不包含参数或结果。"""
        return tuple(cls.get_extra(event, "_seekmemory_tool_calls", ()) or ())

    @classmethod
    def runtime_action(cls, event) -> str:
        """Read the existing bound runtime action / 读取既有绑定运行时动作。"""
        return str(
            cls.get_extra(event, "_seekmemory_runtime_action", "") or "observe"
        )

    @classmethod
    def runtime_reason(cls, event) -> str:
        """Read the existing bound runtime reason code / 读取既有绑定运行时原因码。"""
        return str(cls.get_extra(event, "_seekmemory_runtime_reason", "") or "")

    @classmethod
    def attention_key(cls, event, turn: RuntimeInput) -> str:
        """Scope a decision to this envelope, even without an ID / 仅在同一事件内核对决策身份。"""
        return make_source_id(
            event_id=cls.event_id(event), session_id=turn.session_id, speaker_id=turn.speaker_id,
            role="user", text=turn.text.strip(),
        )

    @classmethod
    def cached_attention(cls, event, turn: RuntimeInput) -> UserRunReceipt | None:
        """Only reuse an observation for its own input / 仅复用本条输入的观察结果。"""
        binding = cls.get_extra(event, "_seekmemory_attention_binding")
        if isinstance(binding, _AttentionBinding) and binding.key == cls.attention_key(event, turn):
            return binding.receipt
        return None

    @classmethod
    def bind_attention(cls, event, turn: RuntimeInput, receipt: UserRunReceipt) -> None:
        """Store identity and cursor together / 整体绑定输入身份与游标。"""
        binding = _AttentionBinding(cls.attention_key(event, turn), receipt)
        cls.set_extra(event, "_seekmemory_attention_binding", binding)

    @classmethod
    def input_identity(cls, event, turn: RuntimeInput) -> str:
        """Match recorder identity only for stable platform IDs / 仅稳定消息编号可用于重放判断。"""
        return cls.attention_key(event, turn) if cls.event_id(event) else ""

    @classmethod
    def repeats_input(cls, event, turn: RuntimeInput) -> bool:
        """Recognize a previously bound callback / 识别保留原绑定的重复回调。"""
        source = cls.user_source_id(event)
        return bool(source and cls.matches_input(event) and source == cls.input_identity(event, turn))

    @classmethod
    def bind_source(cls, event, source_id: str) -> None:
        """Link evidence independently of the read cursor / 独立绑定原始证据，不转移已读游标。"""
        cls.set_extra(event, "_seekmemory_input_session", str(getattr(event, "unified_msg_origin", "") or ""))
        cls.set_extra(event, "_seekmemory_input_event", cls.event_id(event))
        cls.set_extra(event, "_seekmemory_source_id", source_id)

    @classmethod
    def bind_user(cls, event, receipt: UserRunReceipt) -> None:
        """Bind a saved user receipt and decision to this host event / 将已保存用户回执及决策绑定到宿主事件。"""
        cls.bind_source(event, receipt.source_id)
        cls.set_extra(event, "_seekmemory_turn_id", receipt.turn_id)
        cls.set_extra(event, "_seekmemory_read_through_seq", receipt.read_through_seq)

    @classmethod
    def read_through_seq(cls, event) -> int | None:
        """Read the covered-input cursor from the bound receipt / 从已绑定回执读取已覆盖输入游标。"""
        value = cls.get_extra(event, "_seekmemory_read_through_seq")
        return value if type(value) is int and value >= 0 else None

    @classmethod
    def matches_input(cls, event) -> bool:
        """Reject changed session or event IDs when input was captured."""
        session = str(getattr(event, "unified_msg_origin", "") or "")
        event_id = cls.event_id(event)
        return (cls.get_extra(event, "_seekmemory_input_session", session) == session
                and cls.get_extra(event, "_seekmemory_input_event", event_id) == event_id)

    @classmethod
    def bind_reply(cls, event, reply: RecordedReply) -> None:
        """Bind saved assistant evidence without claiming delivery / 绑定已保存助手证据，不声称已交付。"""
        cls.set_extra(event, "_seekmemory_delivery", _DeliveryBinding(
            reply, cls.event_id(event), cls.user_source_id(event), cls.read_through_seq(event),
        ))
        cls.set_extra(event, "_seekmemory_turn_id", reply.turn_id)
        cls.set_extra(event, "_seekmemory_assistant_source_id", reply.assistant_source_id)
        cls.set_extra(event, "_seekmemory_reply_chars", reply.response_chars)
        cls.set_extra(event, "_seekmemory_recall_ids", ())

    @classmethod
    def delivery(cls, event, run_id: str) -> _DeliveryBinding | None:
        """Resolve only a matching callback, never a different run on the same event."""
        binding = cls.get_extra(event, "_seekmemory_delivery")
        if not isinstance(binding, _DeliveryBinding):
            return None
        reply = binding.reply
        if (reply.session_id != str(getattr(event, "unified_msg_origin", "") or "")
                or binding.event_id != cls.event_id(event)
                or reply.run_id != run_id or reply.turn_id != cls.turn_id(event)
                or reply.assistant_source_id != cls.assistant_source_id(event)
                or binding.user_source_id != cls.user_source_id(event)):
            return None
        return binding

    @classmethod
    def set_recall_ids(cls, event, ids) -> None:
        """Bind only normalized final memory identities for later reinforcement / 仅绑定规范化最终记忆身份，供后续强化使用。"""
        cls.set_extra(
            event,
            "_seekmemory_recall_ids",
            tuple(str(item) for item in ids),
        )

    @classmethod
    def accepts_reply_callback(cls, event, run_id: str, *, new_response: bool = False) -> bool:
        """Keep terminal callbacks scoped to their original send / 将终态回调限定在原发送尝试内。"""
        if cls.episode_recorded(event) or not cls.matches_input(event) or cls.runtime_reason(event) == "replayed_event":
            return False
        if cls.get_extra(event, "_seekmemory_failed_run") == run_id:
            return False
        if cls.get_extra(event, "_seekmemory_delivery") is None:
            return True
        # RunRecorder accepts a single reply per run / 每次运行只接纳一条回复。
        return not new_response and cls.delivery(event, run_id) is not None

    @classmethod
    def episode_recorded(cls, event) -> bool:
        """Read the existing per-event audit completion marker / 读取既有每事件审计完成标记。"""
        return bool(cls.get_extra(event, "_seekmemory_episode_recorded", False))

    @classmethod
    def mark_episode_recorded(cls, event) -> None:
        """Mark the event audit callback acknowledged / 标记事件审计回调已确认。"""
        cls.set_extra(event, "_seekmemory_episode_recorded", True)

    @classmethod
    def apply_decision(cls, event, decision: RunDecision) -> None:
        """Bind the existing runtime action/reason to host metadata / 将既有运行时动作及原因绑定到宿主元数据。"""
        cls.set_extra(event, "_seekmemory_runtime_action", decision.action.value)
        cls.set_extra(event, "_seekmemory_runtime_reason", decision.reason)

    @classmethod
    def apply_llm_gate(cls, event, decision: RunDecision, enabled: bool) -> None:
        """Map reply permission to AstrBot's prohibition flag only when enabled / 仅启用时将回复许可映射为 AstrBot 的禁止标记。"""
        if not enabled:
            return

        try:
            event.should_call_llm(
                not (decision.must_reply or decision.action is WakeAction.REPLY)
            )
        except Exception:  # noqa: BLE001 - Optional host gate / 可选宿主条件。
            return


    @classmethod
    def observe_tool(cls, event, tool, tool_args, policy: ToolPolicy):
        """Observe tool policy metadata and audit its attempt; do not enforce after invocation / 观察工具规则元数据并审计尝试，不在调用后执行拦截。"""
        name = str(getattr(tool, "name", tool) or "")
        call = trace_tool_call(name, tool_args, policy)
        existing = cls.tool_calls(event)
        cls.set_extra(event, "_seekmemory_tool_calls", existing + (call.name,))
        if not call.allowed:
            mismatches = cls.get_extra(
                event, "_seekmemory_tool_policy_mismatches", ()
            ) or ()
            cls.set_extra(
                event,
                "_seekmemory_tool_policy_mismatches",
                tuple(mismatches) + (call.name,),
            )
        cls.set_extra(event, "_seekmemory_tool_policy_enforced", False)
        return call
