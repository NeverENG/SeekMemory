"""Single-turn expression for social turns and explicit requests. No reply gate, scores or evidence in output.

日常社交或用户明确请求时只调整本轮语气，输出不含回复权限、分数或证据。
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
import re

from .ports import ArtifactStore, SourceStore

try:
    from ..app.ports import RelationshipEventStore
    from ..core.domain.character.bot_behavior import trusted_self_persona
    from ..core.domain.social.expression import Expression, Situation, preview_expression
    from ..core.domain.social.relationship import RelationshipSnapshot, relationship_id, snapshot_from_payload
    from ..core.domain.social.relationship_rules import RelationshipScoringPolicy, project_relationship
    from ..maintain.relationship import verified_event_from_row
except ImportError:
    from app.ports import RelationshipEventStore
    from core.domain.character.bot_behavior import trusted_self_persona
    from core.domain.social.expression import Expression, Situation, preview_expression
    from core.domain.social.relationship import RelationshipSnapshot, relationship_id, snapshot_from_payload
    from core.domain.social.relationship_rules import RelationshipScoringPolicy, project_relationship
    from maintain.relationship import verified_event_from_row


_REQUEST = re.compile(
    r"(?:请|麻烦你|能不能|可以)?(?:按|按照|根据|结合)(?:我们|咱们)(?:之间)?的?"
    r"(?:关系|熟悉的?程度|熟悉度|亲近程度)[，, ]*"
    r"(?:调整(?:一下)?(?:这次|本轮|这轮)?(?:聊天|说话|回复)?的?语气|(?:和|跟)我(?:聊天|聊聊|说话))"
    r"(?:吧|吗|好吗)?[。！!？?]*"
)
# Recognize whole social turns only. A greeting before a task, disclosure
# request or distress message must not change the response to that request.
_GREETING = r"(?:你好|嗨|哈[喽啰]|早(?:安|上好)?|中午好|下午好|晚上好|好久不见)"
_CHECK_IN = r"(?:(?:你)?(?:最近|今天)(?:过得)?(?:怎么样|好吗|还好吗|如何)|你好吗)"
_SOCIAL = re.compile(
    rf"(?:{_GREETING}[啊呀哇]?(?:[，,！! ]+{_CHECK_IN})?|{_CHECK_IN}|"
    r"我(?:又)?(?:回来|来找你|到家|下班)[了啦]|"
    r"(?:我们|咱们|陪我|和我|跟我)?(?:随便|随意)?(?:聊聊|聊会儿?天?|聊两句|闲聊一会儿?)|"
    r"谢谢(?:你(?:一直)?(?:陪着我|陪我聊天|听我说)?)?|辛苦(?:你)?了|"
    r"(?:(?:我)?先睡了[，, ]+)?晚安|再见|拜拜|明天见|回头聊)"
    r"(?:啊|呀|啦|吧|好吗|可以吗)?[。！!？?～~]*"
)
_STYLE = {
    Expression.WARM: "温和地回应，别强加亲密感",
    Expression.RELAXED: "表达可以轻松自然，不必套近乎",
    Expression.RESERVED: "保持克制、礼貌，仍正常提供帮助",
}
_FIXED = re.compile(r"固定语气|不(?:得|要|可)?(?:改变|调整|切换)语气|始终保持正式|严禁改变口吻")


@dataclass(frozen=True)
class RelationshipExpressionService:
    """Read the verified V2 projection only for eligible private turns."""

    artifacts: ArtifactStore
    sources: SourceStore
    events: RelationshipEventStore

    def directive(self, *, text: str, speaker_id: str, session_id: str, private: bool,
                  final_ids: tuple[str, ...], as_of: datetime) -> str:
        """Return a fixed instruction or nothing. Do not expose storage failures."""
        if (private is not True or not speaker_id or not session_id or not final_ids
                or len(text) > 80):
            return ""
        turn = text.strip()
        if not (_REQUEST.fullmatch(turn) or _SOCIAL.fullmatch(turn)):
            return ""
        try:
            personas = [art for key in final_ids if (art := self.artifacts.get(key))
                        and trusted_self_persona(art)]
            if len(personas) != 1:
                return ""
            persona = personas[0].payload
            if any(_FIXED.search(str(persona.get(k, ""))) for k in ("text", "style", "boundaries")):
                return ""
            style = self._style(speaker_id, session_id, as_of)
        except Exception:  # An unavailable view cannot interrupt or modify ordinary replies.
            return ""
        if not style:
            return ""
        # An invitation to chat stays open. A sign-off should end the exchange.
        scene = ""
        if re.search(r"晚安|明天见|再见|拜拜|回头聊", turn):
            scene = "简短道别，不追问或另起话题。"
        elif turn.startswith(("谢谢", "辛苦")):
            scene = "接住谢意，不追问或要求回报。"
        elif re.search(r"到家|下班", turn):
            scene = "关照一句，让对方歇歇，不追问行程。"
        elif re.fullmatch(rf"{_GREETING}[啊呀哇]?[。！!？?～~]*", turn) or turn.startswith(("我回来", "我又回来")):
            scene = "自然接一句招呼，省去自我介绍和客服套话。"
        return f"【本轮语气】仅在符合既有人格和边界时，{style}。{scene}不改变事实、权限或隐私限制。"

    def verified_snapshot(self, speaker: str, session: str, now: datetime) -> RelationshipSnapshot | None:
        """Replay a private snapshot only if all its immutable evidence belongs to this session."""
        if not speaker or not session or now.tzinfo is None:
            return None
        art = self.artifacts.get(relationship_id(speaker))
        if (not art or art.header.family != "relationship" or art.header.state != "active"
                or art.header.subject_id != speaker or art.header.scope != "private"):
            return None
        keys = frozenset(art.header.lineage.sources)
        if not keys or len(keys) > 128:
            return None
        evidence = self.sources.sources_by_ids(sorted(keys))
        if set(evidence) != keys or any(s.session_id != session for s in evidence.values()):
            return None
        stored = snapshot_from_payload(art.payload, subject_id=speaker, artifact_id="", revision=0)
        evaluated = datetime.fromisoformat(stored.evaluated_at)
        if evaluated > now:
            return None
        policy = RelationshipScoringPolicy(**art.payload["policy"])
        verified = []
        for row in self.events.by_subject(speaker, policy.verifier_version):
            if row.status != "verified" or row.subject_id != speaker or row.primary_source_id not in keys:
                continue
            event = verified_event_from_row(row, self.sources, evidence=evidence)
            if event is None or event.scope.value != "private":
                return None
            verified.append(event)
        if {key for event in verified for key in event.source_ids} != keys:
            return None
        if project_relationship(verified, evaluated, policy) != stored:
            return None
        return project_relationship(verified, now, policy)

    def _style(self, speaker: str, session: str, now: datetime) -> str:
        current = self.verified_snapshot(speaker, session, now)
        result = preview_expression(current, subject_id=speaker, as_of=now, situation=Situation.CASUAL,
                                    same_private_context=True, persona_allows_change=True)
        return _STYLE.get(result, "")
