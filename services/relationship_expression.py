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
    from ..core.domain.memory.artifact import Artifact
    from ..core.domain.social.expression import Expression, Situation, preview_expression
    from ..core.domain.social.turn_boundary import TEMPORARY_PAUSE
    from ..core.domain.social.relationship import RelationshipSnapshot, relationship_id, snapshot_from_payload
    from ..core.domain.social.relationship_rules import RelationshipScoringPolicy, project_relationship
    from ..maintain.relationship import verified_event_from_row
except ImportError:
    from app.ports import RelationshipEventStore
    from core.domain.character.bot_behavior import trusted_self_persona
    from core.domain.memory.artifact import Artifact
    from core.domain.social.expression import Expression, Situation, preview_expression
    from core.domain.social.turn_boundary import TEMPORARY_PAUSE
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
    r"我(?:又)?(?:回来|来找你)[了啦]|我又来了|"
    r"(?:(?:我)?(?:刚|终于)(?:到家|下班)[了啦]?|(?:我又?)?(?:到家|下班)[了啦])|"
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
_NUMERIC = re.compile(r"[，,？?。！!；;] *(?:请)?(?:只|仅)(?:回答|输出|回复|给出)(?:阿拉伯)?数字[。！!]*$")


# A mixed request, quotation or invitation must retain the normal conversation policy.
_LISTEN_ONLY = re.compile(
    r"(?:这件?事儿?|这个话题)?(?:"
    r"(?:请)?你?(?:先)?(?:别|不要|不用|不必)再?追?问我?|"
    r"(?:我想|让我)(?:自己)?(?:静静|安?静一?会儿?)|"
    r"我不想再?(?:聊|说话)|"
    r"(?:请)?你?(?:就|先)?(?:听着|听我(?:说说?|讲讲?))(?:就好|就行)?"
    r")(?:了|啦|吧)?[。！!～~]*"
)
_LISTEN_CUE = "\n【本轮边界】对方只想安静或被倾听。顺着上文轻轻回应一句就停，不提问、不索要回应、不建议行动。"


def _listening_turn(turn: str) -> bool:
    """Require explicit listening intent and reject any clause with a different purpose."""
    if len(turn) > 80:
        return False
    listening = False
    for clause in re.split(r"[，,。！!；;]+", turn.strip().rstrip("。！!")):
        text = clause.strip()
        if _LISTEN_ONLY.fullmatch(text):
            listening = True
        elif not TEMPORARY_PAUSE.fullmatch(text):
            return False
    return listening


def persona_chat_frame(art: Artifact | None, block: str, turn: str) -> str:
    """Use a chat cue only for an unaccompanied, flexible, authored persona."""
    if not art or not trusted_self_persona(art) or art.payload.get("origin") != "seed":
        return ""
    persona = art.payload
    if block.strip() != persona.get("text") or any(
        _FIXED.search(str(persona.get(k, ""))) for k in ("text", "style", "boundaries")
    ):
        return ""
    return (
        "\n\n【你的记忆】\n" + block + "\n\n【聊天方式】这是线上文字聊天。用语气体现性格。"
        "日常只发一两句，接住眼前这句话就好，不必反问。不虚构亲身经历或线下互动。"
        "用户要求创作、扮演或办事时按要求来。"
        + (_LISTEN_CUE if _listening_turn(turn) else "")
    )


def task_format_hint(text: str) -> str:
    """Keep an explicit answer format ahead of small talk. Never insert input or a result."""
    turn = text.strip()
    if len(turn) > 160 or re.search(r"[“”「」『』‘’《》＂\"'`\r\n]", turn):
        return ""
    match = _NUMERIC.search(turn)
    if not match:
        return ""
    task = turn[:match.start() + 1]
    if (not re.search(r"几|多少|[?？]|计算|算出|算一下|求出|数一数|等于|给出|换算", task)
            or re.search(r"翻译|转述|举例|引用|改写|(?:他|她|我|你)(?:说|问)[，,：:]", task)):
        return ""
    # A calculation may follow a greeting. Keep factual lookups on the shorter format cue.
    if re.search(r"计算|算出|算一下|求出|[零〇一二三四五六七八九十百千万两\d]\s*(?:加|减|乘|除|[+×÷*/−-])", task):
        return "【本轮格式】用户问的是数字问题。不要回答问候语，请在权限允许时给出正确结果，仅输出阿拉伯数字。"
    return "【本轮格式】这次用户要求精确的数字答案。权限允许时，只输出数字结果，跳过问候与解释。"


@dataclass(frozen=True)
class TurnExpression:
    """A single replay drives tone and the optional return cue, never reply eligibility."""
    text: str = ""
    tone: Expression = Expression.NEUTRAL


@dataclass(frozen=True)
class RelationshipExpressionService:
    """Read the verified V2 projection only for eligible private turns."""

    artifacts: ArtifactStore
    sources: SourceStore
    events: RelationshipEventStore

    def directive(self, *, text: str, speaker_id: str, session_id: str, private: bool,
                  final_ids: tuple[str, ...], as_of: datetime) -> str:
        """Return a fixed instruction or nothing. Do not expose storage failures."""
        return self.suggest(text=text, speaker_id=speaker_id, session_id=session_id, private=private,
                            final_ids=final_ids, as_of=as_of).text

    def suggest(self, *, text: str, speaker_id: str, session_id: str, private: bool,
                final_ids: tuple[str, ...], as_of: datetime) -> TurnExpression:
        if (private is not True or not speaker_id or not session_id or not final_ids
                or len(text) > 80):
            return TurnExpression()
        turn = text.strip()
        if not (_REQUEST.fullmatch(turn) or _SOCIAL.fullmatch(turn)):
            return TurnExpression()
        try:
            personas = [art for key in final_ids if (art := self.artifacts.get(key))
                        and trusted_self_persona(art)]
            if len(personas) != 1:
                return TurnExpression()
            persona = personas[0].payload
            if any(_FIXED.search(str(persona.get(k, ""))) for k in ("text", "style", "boundaries")):
                return TurnExpression()
            tone = self._tone(speaker_id, session_id, as_of)
            style = _STYLE.get(tone)
        except Exception:  # An unavailable view cannot interrupt or modify ordinary replies.
            return TurnExpression()
        if not style:
            return TurnExpression()
        # An invitation to chat stays open. A sign-off should end the exchange.
        scene = ""
        if re.search(r"晚安|明天见|再见|拜拜|回头聊", turn):
            scene = "简短道别，不追问或另起话题。"
        elif turn.startswith(("谢谢", "辛苦")):
            scene = "简短回应对方的谢意，不追问。"
        elif re.search(r"到家|下班", turn):
            scene = "用一句陈述句收尾，不追问。"
        elif re.fullmatch(rf"{_GREETING}[啊呀哇]?[。！!？?～~]*", turn) or turn.startswith(("我回来", "我又回来", "我又来了")):
            scene = ("简短回应招呼，不主动重提过去的话题。" if tone == Expression.RESERVED
                     else "自然接一句招呼，省去自我介绍和客服套话。")
        note = f"【本轮语气】仅在符合既有人格和边界时，{style}。{scene}不改变事实、权限或隐私限制。"
        return TurnExpression(note, tone)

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

    def _tone(self, speaker: str, session: str, now: datetime) -> Expression:
        current = self.verified_snapshot(speaker, session, now)
        return preview_expression(current, subject_id=speaker, as_of=now, situation=Situation.CASUAL,
                                  same_private_context=True, persona_allows_change=True)
