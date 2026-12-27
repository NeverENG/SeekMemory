"""Read-only resolution of competing current profile claims using local user evidence."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timezone
import re
from typing import TYPE_CHECKING

from .profile import current_project, fact_values

if TYPE_CHECKING:
    from ..app.ports import SourceStore
    from ..core.domain.memory.artifact import Artifact
    from ..core.domain.memory.source import Source

_MAX_SOURCES = 64
_REVISION = r"更正|纠正|修正|说错了|记错了|打错了|写错了|口误|改成|改为"
_CHANGE = {
    "birthday": re.compile(_REVISION),
    "recipient": re.compile(_REVISION + r"|换成"),
    "schedule": re.compile(_REVISION + r"|改到|改在|推迟到|提前到"),
    "name": re.compile(_REVISION + r"|改名|改叫"),
    "occupation": re.compile(
        _REVISION + r"|转行|改行|转职|转岗|换岗|改做|转做|换了?(?:一?份|一?个)?(?:工作(?!服)|岗位)"
    ),
    "origin": re.compile(_REVISION + r"|改籍"),
}
_UNCERTAIN = re.compile(r"[?？]|假如|如果|可能|并非|不是|不要|没有|据说|不叫|假设|打算|计划|准备|考虑|想要|尚未|并未|没(?:有)?(?:改|转|换|打错|写错|说错|口误)")


@dataclass(frozen=True, repr=False)
class _Claim:
    identity: str
    value: str
    sources: tuple[str, ...]


def _instant(value: str) -> datetime:
    stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return stamp.astimezone(timezone.utc)


def _corrects(source: Source, field: str, value: str) -> bool:
    # A newer timestamp or an extraction label alone cannot establish a correction.
    for sentence in re.split(r"[。！!；;\n]", source.text):
        marker = _CHANGE[field.partition(":")[0]].search(sentence)
        if marker is None or _UNCERTAIN.search(sentence):
            continue
        # A change of date or recipient must belong to this very assertion.
        # Keep the subject before an inline verb (e.g. 团建改到周五).
        start = marker.start()
        if field == "recipient" or field.startswith("schedule:"):
            start = max(sentence.rfind(sep, 0, start) for sep in " ，,\t") + 1
        if (fact_values(sentence[start:]).get(field) == value
                or fact_values(sentence).get(field) == value and marker.start() < sentence.rfind(value)):
            return True
    return False


def _resolve(claims: list[_Claim], field: str, evidence: dict[str, Source],
             session: str, subjects: frozenset[str]) -> set[str]:
    local = []
    for claim in claims:
        if not claim.sources or any(key not in evidence for key in claim.sources):
            return set()
        rows = [evidence[key] for key in claim.sources]
        if all(row.session_id == session and row.speaker_id in subjects and row.role == "user"
               for row in rows):
            local.append(claim)
    if len({c.value for c in local}) <= 1:
        return {c.identity for c in local}

    # Compare immutable evidence times, never cache order, weight or maintenance dates.
    stamps = {key: _instant(evidence[key].at) for c in local for key in c.sources}
    latest = max(stamps.values())
    newest = [c for c in local if any(stamps[k] == latest for k in c.sources)]
    if len({c.value for c in newest}) != 1:
        return set()
    return {c.identity for c in newest if any(
        stamps[k] == latest and _corrects(evidence[k], field, c.value) for k in c.sources
    )}


def conflicting_ids(pool: list[Artifact], fields: frozenset[str], sources: SourceStore,
                    session: str, subjects: frozenset[str]) -> set[str]:
    """Withhold unresolved alternatives by field, before ranking or budget truncation.

    同一属性存在多个有效值时才批量读取证据。无明确依据的冲突留空，不改写历史。
    """
    groups = defaultdict(list)
    for art in pool:
        if art.header.family != "memory":
            continue
        for field, value in fact_values(art.payload.get("text", "")).items():
            if not fields or field in fields:
                groups[field].append(_Claim(art.header.id, value, art.header.lineage.sources))
    competing = {field: rows for field, rows in groups.items() if len({c.value for c in rows}) > 1}
    # A project is context, not an alternative title or a way around disputed roles.
    blocked = ({art.header.id for art in pool if current_project(art)}
               if "occupation" in fields and groups.get("occupation") else set())
    if not competing:
        return blocked
    keys = {key for rows in competing.values() for claim in rows for key in claim.sources}
    try:
        evidence = sources.sources_by_ids(sorted(keys)) if 0 < len(keys) <= _MAX_SOURCES else {}
    except Exception:
        evidence = {}
    for field, rows in competing.items():
        try:
            keep = _resolve(rows, field, evidence, session, subjects)
        except (ValueError, TypeError, AttributeError, OverflowError, OSError):
            keep = set()
        blocked.update(c.identity for c in rows if c.identity not in keep)
    return blocked
