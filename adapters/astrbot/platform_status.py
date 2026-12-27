"""Session-bound command replies and content-free process-local platform counters."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

from ...app.runtime.actions import ActionExecutor
from ...services.private_commands import command_name
from ...services.private_status import PrivateStatus, recognizes
from .actions import AstrBotActionPort
from .events import event_id
from .platforms import adapter_name, platform_name, private_route
from .time import UTC8

PLATFORMS = "查看平台状态"


@dataclass
class Activity:
    received: int = 0
    commands: int = 0
    failed: int = 0
    last_seen: float = 0.0


class ActivityMonitor:
    def __init__(self) -> None:
        self.rows: dict[str, Activity] = {}

    def receive(self, event, now: float) -> None:
        row = self.rows.setdefault(platform_name(event), Activity())
        row.received += 1
        row.last_seen = now

    def result(self, event, ok: bool) -> None:
        row = self.rows.setdefault(platform_name(event), Activity())
        row.commands += 1
        row.failed += int(not ok)

    def reply(self, host, turn, source_id: str, event, now: float) -> str:
        session, speaker = turn.session_id, turn.speaker_id
        db = host.store
        command = command_name(turn.text)
        if command == PLATFORMS:
            if session != host.owner_umo:
                return "仅主人可在已配置的主人私聊中查看平台状态。"
            row = db.sources.sources_by_ids([source_id]).get(source_id)
            if (not row or row.id != source_id or row.role != "user" or row.session_id != session
                    or row.speaker_id != speaker or row.text.strip() != turn.text):
                return ""
            lines = ["AstrBot · 本次启动以来的活动（北京时间）"]
            for name, stats in sorted(self.rows.items()):
                at = datetime.fromtimestamp(stats.last_seen, UTC8).strftime("%m-%d %H:%M")
                lines.append(f"{name} · 输入 {stats.received} 条，管理回复 {stats.commands} 次，"
                             f"失败 {stats.failed} 次，最近 {at}")
            lines.append("只统计已接收的输入和已尝试的管理回复，不能据此判断平台在线状态。")
            return "\n".join(lines)
        if not recognizes(turn.text):
            return host.services.management_service.private_message(
                turn.text, session=session, speaker=speaker, source_id=source_id,
            )
        reply = PrivateStatus(db.artifacts, db.sources, db.relationship_events, host.owner_umo).respond(
            turn.text, session=session, speaker=speaker, source_id=source_id, private=turn.private,
            now=datetime.fromtimestamp(now, UTC8),
            enabled=str(host._c("relationship_mode", "observe")).lower() in ("observe", "enforce"),
        )
        if command == "查看陪伴状态" and reply:
            return f"{platform_name(event)} · 当前私聊\n{reply}"
        return reply


class _Reply:
    """Bind a passive reply to the original event, including official QQ reply metadata."""
    def __init__(self, event, before_send: Callable[[], None] | None = None) -> None:
        self.before_send = before_send
        self.event = event
        self.session = event.unified_msg_origin
        self.platform = adapter_name(event)
        self.mid = event_id(event)

    async def send_message(self, session_id: str, chain):
        if (session_id != self.session or self.mid != event_id(self.event)
                or self.platform != adapter_name(self.event)
                or not private_route(self.event, session_id, session_id.rsplit(":", 1)[-1])):
            return False
        # Native QQ defaults to Markdown even for plain command replies. Avoid
        # requiring an extra permission or triggering an SDK fallback send.
        if self.platform in ("qq_official", "qq_official_webhook", "qqofficial"):
            markdown = getattr(chain, "use_markdown", None)
            if callable(markdown):
                markdown(False)
        if self.before_send:
            self.before_send()
        return await self.event.send(chain)


def native_port(executor: ActionExecutor, event,
                before_send: Callable[[], None] | None = None) -> AstrBotActionPort | None:
    """Bind a port to this event only, with no session-based fallback."""
    if not callable(getattr(event, "send", None)) or not isinstance(executor.port, AstrBotActionPort):
        return None
    return AstrBotActionPort(_Reply(event, before_send), executor.port.message_factory)


def command_executor(executor: ActionExecutor, event) -> ActionExecutor:
    """Use native replies when available. Never retry an ambiguous delivery on a second route."""
    port = native_port(executor, event)
    return ActionExecutor(port, executor.ledger, executor.clock) if port else executor
