"""Identify exact, reversible self-service transitions in private profile evidence."""

from __future__ import annotations

import re

from .governance_commands import reviewed_action
from .ports import ArtifactStore
from .self_management import PrivateGovernanceStore, memory_code

try:
    from ..core.domain.memory.artifact import Artifact
    from ..core.domain.memory.source import Source
except ImportError:
    from core.domain.memory.artifact import Artifact
    from core.domain.memory.source import Source


_CONTROL = re.compile(r"确认(遗忘|恢复) *#?([0-9a-fA-F]{12})")


def assertion_ids(artifacts: ArtifactStore, art: Artifact, evidence: dict[str, Source]) -> tuple[str, ...]:
    """Exclude verified management cycles only from interpretation, retaining every link on commit."""
    ids = art.header.lineage.sources
    rows = [evidence[key] for key in ids]
    if not any(row.text.strip().startswith("确认恢复") for row in rows):
        return ids
    versions = {item["revision"]: item for item in artifacts.history(art.header.id)}
    session, speaker = rows[0].session_id, rows[0].speaker_id
    cycles = {}
    for revision, item in versions.items():
        previous = versions.get(revision - 1)
        restored = versions.get(revision + 1)
        if (item["op"] == "forget" and previous and restored and restored["op"] == "revise"
                and revision < art.header.revision
                and previous["payload"] == item["payload"] == restored["payload"]):
            cycles[memory_code(session, speaker, art.header.id, revision)] = revision
    keep = []
    latest = 0
    for i, row in enumerate(rows):
        match = _CONTROL.fullmatch(row.text.strip())
        if not match or match[1] != "恢复":
            keep.append(row.id)
            continue
        revision = cycles.get(match[2].lower(), 0)
        if revision <= latest or not keep:
            return ()
        original = memory_code(row.session_id, row.speaker_id, art.header.id, revision - 1)
        forget = _CONTROL.fullmatch(rows[i - 1].text.strip())
        if forget and forget[1] == "遗忘" and forget[2].lower() == original:
            keep.pop()
        else:
            review = reviewed_action(rows[:i], original)
            if (not review or not isinstance(artifacts, PrivateGovernanceStore)
                    or not artifacts.verified_private_forget(art, restored_revision=revision + 1)):
                return ()
            del keep[-review.source_count:]
        latest = revision
    return tuple(keep)
