"""Short-lived owner tickets confined to this AstrBot plugin instance."""
from __future__ import annotations

from dataclasses import dataclass
import secrets

from ...app.runtime.contracts import ActionRequest
from .events import event_id
from .platform_status import command_executor
from .platforms import adapter_name, platform_name, private_route, supported_platform
from .ports import HookHost

_TICKET_SECONDS = 300
_MANUAL = "当前宿主不支持保存绑定。请管理员在 AstrBot 插件配置中填写 owner_umo 并重载插件。"
_CONFIRM = "管理员请在 SeekMemory 管理页「系统 → 运行与任务」输入 8 位数字确认。"
_VERIFY = "绑定后在本私聊发送“收发验收”，按回执提示操作。"


def setup_guide(host: HookHost, event) -> str:
    """Give private setup instructions without issuing a ticket / 仅说明私聊接入步骤，不发码。"""
    if not host.can_bind_owner():
        return _MANUAL
    command = "发送“绑定主人”或 /sm_bind" if adapter_name(event) == "telegram" else "发送“绑定主人”"
    return (f"{platform_name(event)} · 首次使用\n"
            f"1. 在本私聊{command}。\n"
            f"2. 绑定码 5 分钟内有效。{_CONFIRM}不要转发绑定码。\n"
            f"3. {_VERIFY}")


@dataclass(repr=False)
class _Ticket:
    code: str
    issued: float
    requests: dict[str, float]
    delivered: bool = False


class OwnerBinding:
    """Reserve before awaiting delivery. Only completed sends can be redeemed."""

    def __init__(self) -> None:
        self._tickets: dict[str, _Ticket] = {}

    def clear(self) -> None:
        self._tickets.clear()

    def _prune(self, now: float) -> None:
        self._tickets = {key: t for key, t in self._tickets.items() if 0 <= now - t.issued < _TICKET_SECONDS}

    def resolve(self, code: str, now: float) -> str:
        self._prune(now)
        for session, ticket in self._tickets.items():
            if ticket.delivered and ticket.code == code:
                return session
        raise ValueError("绑定码无效或已过期")

    def _reserve(self, session: str, now: float, message_id: str) -> _Ticket | None:
        self._prune(now)
        previous = self._tickets.get(session)
        if previous and now - previous.issued < 15:
            return None
        if not previous and len(self._tickets) >= 64:
            return None
        # Retain only recent message IDs across renewals, never previous codes.
        # 换码后仅保留近期请求编号，不保留旧码。15 秒间隔使每个私聊最多保留 20 条。
        requests = {
            key: at for key, at in previous.requests.items() if 0 <= now - at < _TICKET_SECONDS
        } if previous else {}
        if message_id:
            if message_id in requests:
                return None
            requests[message_id] = now
        used = {t.code for t in self._tickets.values()}
        for _ in range(8):
            code = f"{secrets.randbelow(100_000_000):08d}"
            if code not in used:
                ticket = _Ticket(code, now, requests)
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
            text = "当前私聊已绑定主人。发送“收发验收”检查消息送达，或发送“记忆帮助”查看可用操作。"
        elif command == "记忆帮助":
            text = setup_guide(host, event)
        elif not host.can_bind_owner():
            text = _MANUAL
        else:
            ticket = self._reserve(session, host.clock(), event_id(event))
            if not ticket:
                return
            text = (f"主人绑定码 {ticket.code}，5 分钟内有效。{_CONFIRM}\n"
                    f"不要转发或在聊天中回复绑定码。\n{_VERIFY}")
        # Pre-authorization messages must never create a memory, run or action record.
        try:
            port = command_executor(host.action_executor, event).port
            result = await port.execute(ActionRequest(session_id=session, text=text))
            if ticket:
                ticket.delivered = result.ok
        finally:
            if ticket and not ticket.delivered and self._tickets.get(session) is ticket:
                del self._tickets[session]
