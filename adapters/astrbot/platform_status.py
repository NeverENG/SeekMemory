"""Session-bound command replies and content-free process-local platform counters."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from ...app.runtime.actions import ActionExecutor
from ...services.private_status import PrivateStatus, recognizes
from .actions import AstrBotActionPort
from .time import UTC8

PLATFORMS = "查看平台状态"
_NAMES = {
    "qq_official": "QQ 官方机器人", "qqofficial": "QQ 官方机器人",
    "aiocqhttp": "QQ / OneBot", "onebot": "QQ / OneBot", "qq": "QQ",
    "telegram": "Telegram", "wechat": "微信", "weixin": "微信", "wecom": "企业微信",
    "discord": "Discord", "lark": "飞书", "feishu": "飞书", "dingtalk": "钉钉",
    "slack": "Slack", "webchat": "网页会话",
}


def platform_name(event) -> str:
    """Never echo configurable instance names, UMO strings or platform IDs."""
    try:
        name = str(event.get_platform_name()).lower()
    except Exception:
        name = ""
    return _NAMES.get(name, "其他平台")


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
        if turn.text == PLATFORMS:
            if session != host.owner_umo:
                return "仅主人可在已配置的主人私聊中查看平台状态。"
            row = db.sources.sources_by_ids([source_id]).get(source_id)
            if (not row or row.role != "user" or row.session_id != session
                    or row.speaker_id != speaker or row.text.strip() != PLATFORMS):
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
        if turn.text == "查看陪伴状态" and reply:
            return f"{platform_name(event)} · 当前私聊\n{reply}"
        return reply


class _Reply:
    """Bind a passive reply to the original event, including official QQ reply metadata."""
    def __init__(self, event) -> None:
        self.event = event

    async def send_message(self, session_id: str, chain):
        if session_id != self.event.unified_msg_origin:
            return False
        return await self.event.send(chain)


def command_executor(executor: ActionExecutor, event) -> ActionExecutor:
    """Use native replies when available. Never retry an ambiguous delivery on a second route."""
    if not callable(getattr(event, "send", None)) or not isinstance(executor.port, AstrBotActionPort):
        return executor
    port = AstrBotActionPort(_Reply(event), executor.port.message_factory)
    return ActionExecutor(port, executor.ledger, executor.clock)
