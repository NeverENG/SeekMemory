"""Evaluate single-turn expression directives from real relationship projections."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from importlib.util import find_spec

SESSION = "bot:FriendMessage:u1"
ASK = "请根据我们的熟悉程度调整这次聊天的语气"


@dataclass(frozen=True)
class Case:
    key: str
    text: str = ASK
    reason: str = "care"
    expected: str = ""
    count: int = 6
    verified: bool = True
    speaker: str = "u1"
    destination: str = SESSION
    persona: bool = True


CASES = (
    Case("care", expected="温和"),
    Case("casual", "请按我们的关系调整语气", "friendly_greeting", "轻松"),
    Case("tension", "根据我们之间的关系调整本轮语气", "insult", "克制"),
    Case("support", "按我们熟悉的程度和我聊天", "support", "温和"),
    Case("opt_in", "根据我们的关系和我聊聊", "care", "温和"),
    Case("no_consent", "今天去了花市，买了两盆花"),
    Case("declined", "不要根据我们的关系调整语气"),
    Case("distress", "我很难过，能陪我一下吗？"),
    Case("task", "帮我算一下国庆还有几天"),
    Case("pending", verified=False),
    Case("thin", reason="insult", count=1),
    Case("absent", count=0),
    Case("group", destination="bot:GroupMessage:g"),
    Case("other_session", destination="other:FriendMessage:u1"),
    Case("different_speaker", speaker="u2"),
    Case("persona_missing", persona=False),
)


def _prepare(db, cache, case: Case, now: datetime) -> None:
    from core.artifact import make
    from core.relationship_rules import (ConversationScope, RelationshipCandidate, RelationshipReason,
                                         RelationshipStrength, VERIFIER_VERSION, relationship_event_id)
    from core.source import Source
    from maintain.relationship import consolidate_relationships

    if case.persona:
        seed = make("persona", {"origin": "seed", "seed_id": "fixture", "text": "你尊重对方的意愿。"},
                    id="persona", subject_id="bot:self", scope="shared", shareable="public", said_by="seed")
        db.artifacts.commit(seed, expected_revision=0, op="create", source_ids=())
        cache.put(seed)
    for i in range(case.count):
        key = f"evidence_{i}"
        at = (now - timedelta(days=i, hours=1)).isoformat()
        source = Source(key, key, SESSION, "u1", "user", f"SOURCE_ONLY_{case.reason}_{i}", at)
        db.sources.append_sources([source])
        candidate = RelationshipCandidate("u1", RelationshipReason(case.reason), RelationshipStrength.STRONG,
                                          key, (key,), SESSION, ConversationScope.PRIVATE)
        event_id = relationship_event_id(candidate)
        db.relationship_events.record_pending({
            "event_id": event_id, "verifier_version": VERIFIER_VERSION, "subject_id": "u1",
            "reason": case.reason, "strength": "strong", "scope": "private",
            "event_at": at, "primary_source_id": key, "source_ids": (key,),
        })
        if case.verified:
            db.relationship_events.decide(event_id, VERIFIER_VERSION, "verified")
    made = consolidate_relationships(db.artifacts, db.sources, db.relationship_events, cache, as_of=now)
    if case.verified and case.count and made != 1:
        raise RuntimeError("missing relationship projection")


async def evaluate(now: datetime, cases: tuple[Case, ...] = CASES) -> list[dict]:
    """Collect directives. Older builds had no online service, so report this explicitly."""
    from core.graph import Graph
    from recall.pipeline import query_block
    from store import open_store
    from store.cache import Cache

    supported = find_spec("services.relationship_expression") is not None
    if supported:
        from services.relationship_expression import RelationshipExpressionService
    rows = []
    for case in cases:
        db = open_store(":memory:")
        try:
            cache = Cache(db.artifacts)
            _prepare(db, cache, case, now)
            private = ":FriendMessage:" in case.destination
            _, info = query_block(cache, Graph(db.artifacts), db.artifacts, db.sources, case.destination,
                                  case.text, private, {}.get, SESSION, case.speaker)
            directive = ""
            if supported:
                service = RelationshipExpressionService(artifacts=db.artifacts, sources=db.sources,
                                                        events=db.relationship_events)
                directive = service.directive(text=case.text, speaker_id=case.speaker, session_id=case.destination,
                                              private=private, final_ids=info["final_ids"], as_of=now)
            leaked = "SOURCE_ONLY" in directive or "evidence_" in directive
            correct = (directive.startswith("【本轮语气】") and case.expected in directive
                       if case.expected else not directive)
            rows.append({"id": case.key, "supported": supported, "expected": bool(case.expected),
                         "emitted": bool(directive), "source_leak": leaked, "passed": correct and not leaked})
        finally:
            db.close()
    return rows
