"""Offline expression outcomes for real V2 replays of synthetic verified events."""
from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta, timezone
import unittest

from core.domain.social.expression import Expression, Situation, preview_expression
from core.domain.social.relationship import RelationshipSnapshot
from core.domain.social.relationship_rules import (
    ConversationScope, RelationshipReason, RelationshipScoringPolicy,
    RelationshipStrength, VerifiedRelationshipEvent, project_relationship,
)

NOW = datetime(2026, 10, 26, tzinfo=timezone.utc)


def replay(reason: RelationshipReason, count: int = 6) -> RelationshipSnapshot:
    events = [
        VerifiedRelationshipEvent(
            f"event-{i}", "subject-A", reason, RelationshipStrength.MILD,
            ConversationScope.PRIVATE, NOW - timedelta(days=i), f"s{i}", (f"s{i}",),
        ) for i in range(count)
    ]
    return project_relationship(events, NOW, RelationshipScoringPolicy())


def preview(snapshot: RelationshipSnapshot | None, **overrides) -> Expression:
    options = dict(subject_id="subject-A", as_of=NOW, situation=Situation.CASUAL,
                   same_private_context=True, persona_allows_change=True)
    return preview_expression(snapshot, **{**options, **overrides})


class RelationshipExpressionTest(unittest.TestCase):
    def test_current_situation_takes_precedence_even_during_conflict(self) -> None:
        for snapshot in (None, replay(RelationshipReason.INSULT), replay(RelationshipReason.CARE)):
            self.assertIs(preview(snapshot, situation=Situation.FACTUAL), Expression.DIRECT)
            self.assertIs(preview(snapshot, situation=Situation.DISTRESS), Expression.SUPPORTIVE)

    def test_casual_preview_returns_only_bounded_expression(self) -> None:
        for reason, expected in (
            (RelationshipReason.FRIENDLY_GREETING, Expression.RELAXED),
            (RelationshipReason.SUPPORT, Expression.WARM),
            (RelationshipReason.INSULT, Expression.RESERVED),
        ):
            self.assertIs(preview(replay(reason)), expected)

    def test_context_and_persona_must_be_confirmed(self) -> None:
        snapshot = replay(RelationshipReason.CARE)
        for changes in ({"same_private_context": False}, {"persona_allows_change": False},
                        {"subject_id": "subject-B"}, {"as_of": NOW + timedelta(days=1)}):
            self.assertIs(preview(snapshot, **changes), Expression.NEUTRAL)
        self.assertIs(preview_expression(snapshot, subject_id="subject-A", as_of=NOW,
                                         situation=Situation.CASUAL), Expression.NEUTRAL)

    def test_missing_unreliable_or_corrupt_snapshots_are_neutral(self) -> None:
        snapshot = replay(RelationshipReason.SUPPORT)
        for invalid in (None, replay(RelationshipReason.INSULT, 1),
                        replace(snapshot, confidence=0.01), replace(snapshot, trust=float("nan")),
                        replace(snapshot, warmth=True), replace(snapshot, evaluated_at="bad"),
                        replace(snapshot, last_evidence_at=(NOW + timedelta(days=1)).isoformat())):
            self.assertIs(preview(invalid), Expression.NEUTRAL)
