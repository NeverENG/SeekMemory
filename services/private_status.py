"""Read-only command replies for an authorized private chat. No host or model dependencies."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

from .access_service import AccessService
from .private_commands import command_name
from .ports import ArtifactStore, SourceStore
from .relationship_expression import RelationshipExpressionService

try:
    from ..app.ports import RelationshipEventStore
    from ..core.domain.social.expression import Expression, Situation, preview_expression
except ImportError:
    from app.ports import RelationshipEventStore
    from core.domain.social.expression import Expression, Situation, preview_expression

_RELATION = "查看我的好感度"
_USAGE = "查看我的使用情况"
_HELP = "记忆帮助"
_SUMMARY = "查看陪伴状态"
_UNKNOWN = "本次私聊的证据不足，暂时无法判断好感度。"
_GUIDE = (
    "私聊记忆帮助\n"
    "常用短命令：陪伴状态 /sm_status、我的记忆 /sm_list、使用情况 /sm_usage。\n"
    "QQ 官方机器人、Telegram 或微信绑定后，可发“收发验收”核对私聊回执。\n"
    "发“查看陪伴状态”一起查看好感度和使用情况。\n"
    "发“查看我的好感度”了解相处状态，发“查看我的使用情况”查看近期互动。\n"
    "主人可发“记忆体检”排查问题，发“记忆变迁”核对时间线，发“记忆治理”查看核实流程或发“治理记录”回看。\n"
    "发“查看我的记忆”获取编号，再发“查看记忆来源 编号”或“查看记忆历史 编号”。\n"
    "记错时可以说“我喜欢喝的不是咖啡，是红茶”。发“撤销上次偏好更正”可撤销。\n"
    "“确认遗忘 编号”会停止召回，仍保留原文与历史。发“查看已遗忘记忆”获取编号，再发“确认恢复 编号”。"
)
_LABELS = {
    Expression.WARM: "相处温和",
    Expression.RELAXED: "相处轻松",
    Expression.RESERVED: "需要多留些空间",
    Expression.NEUTRAL: "暂时没有明显倾向",
}


def recognizes(text: str) -> bool:
    """Only whole commands belong to this handler."""
    return command_name(text) in (_RELATION, _USAGE, _HELP, _SUMMARY)


def _level(value: float) -> str:
    return "较高" if value >= 0.7 else "中等" if value >= 0.4 else "较低"


def _direction(value: float) -> str:
    return "偏积极" if value > 0 else "偏谨慎" if value < 0 else "平稳"


@dataclass(frozen=True)
class PrivateStatus:
    """The host checks permissions and private routing before calling this service."""

    artifacts: ArtifactStore
    sources: SourceStore
    events: RelationshipEventStore | None
    owner: str = ""

    def respond(self, text: str, *, session: str, speaker: str, source_id: str,
                private: bool, now: datetime, enabled: bool = True) -> str:
        if (private is not True or not session or not speaker or not source_id
                or ":GroupMessage:" in session or not recognizes(text)
                or (":FriendMessage:" in session and session.rsplit(":FriendMessage:", 1)[1] != speaker)):
            return ""
        row = self.sources.sources_by_ids([source_id]).get(source_id)
        if (not row or row.id != source_id or row.session_id != session or row.speaker_id != speaker
                or row.role != "user" or row.text.strip() != text):
            return ""
        text = command_name(text)
        if text == _HELP:
            return _GUIDE
        if text == _RELATION:
            return _relation_text(self._relation(session, speaker, now, enabled))
        usage = _usage_text(self._usage(session, speaker, source_id, now))
        if text == _SUMMARY:
            return _relation_text(self._relation(session, speaker, now, enabled)) + "\n\n" + usage
        return usage

    def owner_summary(self, access: AccessService, *, now: datetime, enabled: bool) -> dict | None:
        """Read the configured owner's private session only. Never capture a chat command."""
        parts = self.owner.split(":")
        if (len(parts) != 3 or parts[1] != "FriendMessage"
                or any(not part or any(c.isspace() for c in part) for part in parts)):
            return None
        speaker = parts[2]
        if not access.may_recall(self.owner, speaker) or not access.may_remember(self.owner, speaker):
            return None
        return {
            "relationship": self._relation(self.owner, speaker, now, enabled),
            "usage": self._usage(self.owner, speaker, "", now),
        }

    def _relation(self, session: str, speaker: str, now: datetime, enabled: bool) -> dict:
        missing = {"state": "insufficient", "label": _UNKNOWN, "dimensions": None, "evidenceCount": None}
        if not enabled:
            return {**missing, "state": "disabled", "label": "关系观察已关闭，暂时无法查看好感度。"}
        if self.events is None:
            return missing
        try:
            view = RelationshipExpressionService(self.artifacts, self.sources, self.events)
            state = view.verified_snapshot(speaker, session, now)
            if not state or state.evidence_count < 2 or state.confidence < 0.5:
                return missing
            style = preview_expression(state, subject_id=speaker, as_of=now, situation=Situation.CASUAL,
                                       same_private_context=True, persona_allows_change=True)
            return {
                "state": "available", "label": _LABELS[style], "evidenceCount": state.evidence_count,
                "dimensions": {
                    "familiarity": _level(state.familiarity), "trust": _direction(state.trust),
                    "warmth": _direction(state.warmth), "tension": _level(state.tension),
                    "stability": _level(state.stability), "confidence": _level(state.confidence),
                },
            }
        except Exception:
            return missing

    def _usage(self, session: str, speaker: str, source_id: str, now: datetime) -> dict | None:
        read = getattr(self.sources, "session_sources", None)
        if not callable(read) or now.tzinfo is None:
            return None
        since = now.replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=6)
        try:
            rows = read(session, since=since.isoformat(), limit=201)
            dates = []
            for row in rows[:200]:
                if (row.session_id != session or row.speaker_id != speaker or row.role != "user"
                        or row.id == source_id):
                    continue
                at = datetime.fromisoformat(row.at.replace("Z", "+00:00"))
                if at.tzinfo is not None and since <= at <= now:
                    dates.append(at.astimezone(now.tzinfo).date())
            return {"activeDays": len(set(dates)), "inputCount": len(dates), "truncated": len(rows) > 200}
        except Exception:
            return None


def _relation_text(data: dict) -> str:
    dim = data["dimensions"]
    if dim is None:
        return data["label"]
    return (
        f"本次私聊的好感度 · {data['label']}\n"
        f"熟悉度{dim['familiarity']}，信任感{dim['trust']}，亲切感{dim['warmth']}。\n"
        f"紧张度{dim['tension']}，稳定性{dim['stability']}。\n"
        f"根据 {data['evidenceCount']} 条已核验互动估计，可信度{dim['confidence']}。"
    )


def _usage_text(data: dict | None) -> str:
    if data is None:
        return "暂时无法统计本次私聊的使用情况。"
    bound = "仅统计最近 200 条会话记录。" if data["truncated"] else ""
    return (f"最近 7 天，你在本次私聊中有 {data['activeDays']} 天发过消息，"
            f"共记录 {data['inputCount']} 条输入。{bound}不含本次查询，仅统计时间明确的消息。"
            "\n发“记忆帮助”查看可用操作。")
