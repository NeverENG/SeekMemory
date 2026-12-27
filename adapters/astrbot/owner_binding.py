"""Short-lived owner tickets confined to this AstrBot plugin instance."""
from __future__ import annotations

from dataclasses import dataclass
import secrets

from ...app.runtime.contracts import ActionRequest
from .platform_status import command_executor
from .platforms import private_route, supported_platform
from .ports import HookHost


@dataclass(repr=False)
class _Ticket:
    code: str
    issued: float
    delivered: bool = False


class OwnerBinding:
    """Reserve before awaiting delivery. Only completed sends can be redeemed."""

    def __init__(self) -> None:
        self._tickets: dict[str, _Ticket] = {}

    def clear(self) -> None:
        self._tickets.clear()

    def _prune(self, now: float) -> None:
        self._tickets = {key: t for key, t in self._tickets.items() if 0 <= now - t.issued < 300}

    def resolve(self, code: str, now: float) -> str:
        self._prune(now)
        for session, ticket in self._tickets.items():
            if ticket.delivered and ticket.code == code:
                return session
        raise ValueError("绑定码无效或已过期")

    def _reserve(self, session: str, now: float) -> _Ticket | None:
        self._prune(now)
        previous = self._tickets.get(session)
        if previous and now - previous.issued < 15:
            return None
        if not previous and len(self._tickets) >= 64:
            return None
        used = {t.code for t in self._tickets.values()}
        for _ in range(8):
            code = f"{secrets.randbelow(100_000_000):08d}"
            if code not in used:
                ticket = _Ticket(code, now)
                self._tickets[session] = ticket
                return ticket
        return None

    async def reply(self, host: HookHost, event, command: str) -> None:
        session = str(event.unified_msg_origin)
        speaker = str(event.get_sender_id() or "")
        if (not host.ready or not supported_platform(event) or not private_route(event, session, speaker)
                or getattr(event, "role", "") in ("bot", "system") or not host.action_executor):
            return
        event.stop_event()
        ticket = None
        if host.owner_umo:
            if session != host.owner_umo:
                return
            text = "当前私聊已绑定主人。发送“记忆帮助”查看可用操作。"
        elif not host.can_bind_owner():
            text = "当前宿主不支持保存绑定。请管理员在 AstrBot 插件配置中填写 owner_umo 并重载插件。"
        elif command == "记忆帮助":
            text = "首次使用请私聊发送“绑定主人”，再由管理员在 SeekMemory 管理页确认。"
        else:
            ticket = self._reserve(session, host.clock())
            if not ticket:
                return
            text = (f"主人绑定码 {ticket.code}，5 分钟内有效。请在 SeekMemory 管理页的"
                    "「系统 → 运行与任务」确认。不要转发或在聊天中回复绑定码。")
        # Pre-authorization messages must never create a memory, run or action record.
        try:
            port = command_executor(host.action_executor, event).port
            result = await port.execute(ActionRequest(session_id=session, text=text))
            if ticket:
                ticket.delivered = result.ok
        finally:
            if ticket and not ticket.delivered and self._tickets.get(session) is ticket:
                del self._tickets[session]
