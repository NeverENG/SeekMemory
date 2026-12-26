"""Bounded expression decision. No reply, disclosure or authorization decisions.

判断有界表达风格，不决定是否回复、披露或授权。
"""
from __future__ import annotations

from datetime import datetime
from enum import Enum

from .relationship import RelationshipSnapshot


class Situation(str, Enum):
    """Current conversational purpose supplied by the evaluator / 评测方标注的当下情境。"""

    FACTUAL = "factual"
    DISTRESS = "distress"
    CASUAL = "casual"


class Expression(str, Enum):
    """Bounded outcome, safe to compare without retaining underlying evidence."""

    NEUTRAL = "neutral"
    DIRECT = "direct"
    SUPPORTIVE = "supportive"
    RELAXED = "relaxed"
    WARM = "warm"
    RESERVED = "reserved"


def _reliable(snapshot: RelationshipSnapshot, as_of: datetime) -> bool:
    # Compare a replay at the evaluation clock. An old projection must be replayed
    # before preview so that V2 applies its own decay to stale evidence.
    try:
        evaluated = datetime.fromisoformat(snapshot.evaluated_at)
        last = datetime.fromisoformat(snapshot.last_evidence_at)
        if (evaluated.utcoffset() is None or last.utcoffset() is None
                or evaluated != as_of or last > evaluated):
            return False
        for value in (snapshot.familiarity, snapshot.tension, snapshot.stability, snapshot.confidence):
            if type(value) not in (int, float) or not 0 <= value <= 1:
                return False
        for value in (snapshot.trust, snapshot.warmth):
            if type(value) not in (int, float) or not -1 <= value <= 1:
                return False
        # Conservative evidence minimum. It cannot determine whether a reply is sent.
        return (type(snapshot.evidence_count) is int and snapshot.evidence_count >= 2
                and min(snapshot.confidence, snapshot.stability, snapshot.familiarity) >= 0.5)
    except (ValueError, TypeError, OverflowError):
        return False


def preview_expression(
    snapshot: RelationshipSnapshot | None, *, subject_id: str, as_of: datetime,
    situation: Situation, same_private_context: bool = False, persona_allows_change: bool = False,
) -> Expression:
    """Compare expression under verified private context and stable persona constraints.

    Only a caller that verified the same private context for all evidence may opt in.
    V2 dimensions alone do not encode conversation provenance.
    仅当调用方确认全部证据属于同一私聊时才能启用关系调节，V2 维度不含来源会话。
    """
    if situation is Situation.FACTUAL:
        return Expression.DIRECT
    if situation is Situation.DISTRESS:
        return Expression.SUPPORTIVE
    if (situation is not Situation.CASUAL or same_private_context is not True
            or persona_allows_change is not True or not isinstance(snapshot, RelationshipSnapshot)
            or not subject_id or snapshot.subject_id != subject_id or not _reliable(snapshot, as_of)):
        return Expression.NEUTRAL
    if snapshot.tension > 0 and snapshot.trust < 0 and snapshot.warmth < 0:
        return Expression.RESERVED
    if snapshot.tension == 0 and snapshot.warmth > 0 and snapshot.trust >= 0:
        return Expression.WARM if snapshot.trust > 0 else Expression.RELAXED
    return Expression.NEUTRAL
