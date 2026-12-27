"""One bounded owner disclosure gate for quality checks and chronological review."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from .access_service import AccessService
from .self_management import PrivateMemories, memory_code, private_fact_shape, simple_private_fact

try:
    from ..core.domain.memory.disclosure import DEFAULT_PRIVACY_POLICY, DisclosureLevel, RecallScene
    from ..recall.profile import profile_subjects
    from ..recall.temporal import as_date
except ImportError:
    from core.domain.memory.disclosure import DEFAULT_PRIVACY_POLICY, DisclosureLevel, RecallScene
    from recall.profile import profile_subjects
    from recall.temporal import as_date


@dataclass(frozen=True, repr=False)
class Fact:
    text: str
    code: str | None
    original: str | None
    timestamps: tuple[str, ...]
    expired: date | None = None


@dataclass(frozen=True, repr=False)
class Window:
    facts: list[Fact]
    limited: bool


def owner_facts(view: PrivateMemories, access: AccessService, *, lifecycle_day: date | None = None
                ) -> Window | None:
    """Expired entries are available only as dates, with no text or revision labels."""
    session = view.owner
    parts = session.split(":")
    if (len(parts) != 3 or parts[1] != "FriendMessage"
            or any(not part or any(c.isspace() for c in part) for part in parts)):
        return None
    speaker = parts[2]
    if not access.may_recall(session, speaker) or not access.may_remember(session, speaker):
        return None
    candidates = getattr(view.artifacts, "private_facts", None)
    committed = getattr(view.artifacts, "current_evidence_ids", None)
    if not callable(candidates) or not callable(committed):
        return None
    subjects = profile_subjects(speaker, session)
    policy = view.policy if view.policy is not None else DEFAULT_PRIVACY_POLICY
    scene = RecallScene(session, speaker, session, (speaker,))
    facts = []
    window = candidates(session, subjects, "active")[:120]
    for art in window:
        h = art.header
        if h.state != "active" or h.said_by not in subjects or len(h.lineage.sources) > 64:
            continue
        expired = None
        if lifecycle_day is None:
            if not simple_private_fact(art, subjects):
                continue
        else:
            if not private_fact_shape(art, subjects):
                continue
            bounds = (h.time.valid_from, h.time.valid_to, h.time.expires)
            if any(value and as_date(value) is None for value in bounds):
                continue
            start, until, expiry = map(as_date, bounds)
            end = min((d for d in (until, expiry) if d), default=None)
            if start and (start > lifecycle_day or (end and start > end)):
                continue
            if end and end < lifecycle_day:
                expired = end
        links = committed(h.id, 65)
        if not links or len(links) > 64:
            continue
        ids = set(links).union(h.lineage.sources)
        rows = view.sources.sources_by_ids(sorted(ids))
        if (not any(key in rows for key in links)
                or any(row.id != key or row.session_id != session or row.speaker_id != speaker
                       or row.role != "user" for key, row in rows.items())):
            continue
        origins = tuple(row.session_id for row in rows.values())
        policy.scope_prior(art)
        if policy.decide(art, scene, 1.0, origins).level != DisclosureLevel.FULL:
            continue
        if (set(links) != set(h.lineage.sources) or set(rows) != ids
                or any(not row.text.strip() for row in rows.values())):
            if lifecycle_day is None:
                facts.append(Fact("", None, None, ()))
            continue
        statements = [rows[k] for k in h.lineage.sources]
        # Strip only consecutive, proven administrative pairs. Each uses at least
        # five evidence slots, so the 64-source bound limits this walk to 12 pairs.
        for cycles_back in range(len(statements) // 5):
            restored = view.restored_review(art, speaker, statements, cycles_back=cycles_back)
            if not restored:
                break
            statements = statements[:-restored.source_count - 1]
        dates = tuple(row.at for row in statements)
        if expired:
            facts.append(Fact("", None, None, dates, expired))
            continue
        original = statements[0].text if len(statements) == 1 and len(statements[0].text) <= 100 else None
        facts.append(Fact(art.payload["text"], memory_code(session, speaker, h.id, h.revision),
                          original, dates))
    return Window(facts, len(window) == 120)
