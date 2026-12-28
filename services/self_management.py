"""Private, revision-bound memory controls. Never render Source or historical payloads."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, replace
from datetime import date
from typing import Protocol, runtime_checkable
import hashlib
import re

from .governance_commands import ReviewedAction, reviewed_action
from .private_commands import command_name
from .ports import ArtifactCache, ArtifactStore, SourceStore

try:
    from ..core.domain.memory.source import Source
    from ..core.domain.memory.artifact import Artifact, revise
    from ..core.domain.memory.disclosure import DEFAULT_PRIVACY_POLICY, PrivacyPolicy, RecallScene
    from ..recall.disclosure import disclose
    from ..recall.profile import profile_subjects
    from ..recall.temporal import valid_at
except ImportError:
    from core.domain.memory.source import Source
    from core.domain.memory.artifact import Artifact, revise
    from core.domain.memory.disclosure import DEFAULT_PRIVACY_POLICY, PrivacyPolicy, RecallScene
    from recall.disclosure import disclose
    from recall.profile import profile_subjects
    from recall.temporal import valid_at


_LIST = re.compile(r"(查看我的记忆|查看已遗忘记忆)(?: +([1-9][0-9]{0,8}))?")
_DETAIL = re.compile(r"(查看记忆来源|查看记忆历史|确认遗忘|确认恢复) *#?([0-9a-fA-F]{12})")
_OPS = {"create": "创建", "forget": "遗忘", "revise": "修订", "reinforce": "强化"}
_UNAVAILABLE = "这条记忆不可用或版本已变化，请重新发送“查看我的记忆”。"


@runtime_checkable
class PrivateFactReader(Protocol):
    """Optional reads for bounded self-service. Unsupported repositories fail closed."""

    def recent_operations(self, node_id: str) -> list[dict]: ...
    def private_facts(self, session: str, subjects: frozenset[str], state: str) -> list[Artifact]: ...
    def active_dependents(self, node_id: str, limit: int) -> list[str]: ...


@runtime_checkable
class PrivateFactHistory(Protocol):
    """Independent from the recent report window."""

    def private_fact_heads(self, session: str, subjects: frozenset[str], state: str) -> Iterator[tuple[str, int]]: ...


@runtime_checkable
class PrivateGovernanceStore(PrivateFactReader, Protocol):
    """Optional atomic owner reviews. Legacy self-service readers retain their existing contract."""

    def current_evidence_ids(self, node_id: str, limit: int) -> list[str]: ...
    def tree_snapshot(self, child_id: str) -> tuple: ...
    def tree_children(self, node_id: str, limit: int) -> list[str]: ...
    def verified_private_forget(self, art: Artifact, *, restored_revision: int | None = None) -> bool: ...
    def commit_reviewed_forget(self, observed: tuple[Artifact, ...], updates: tuple[Artifact, ...],
                               evidence: dict[str, Source]) -> None: ...


def recognizes(text: str) -> bool:
    """Reserve complete commands only."""
    text = command_name(text)
    return len(text) <= 48 and bool(_LIST.fullmatch(text) or _DETAIL.fullmatch(text))


def memory_code(session: str, speaker: str, node_id: str, revision: int) -> str:
    """Label a revision after disclosure checks. This identifier never authorizes a read or write."""
    parts = (session, speaker, node_id, str(revision))
    return hashlib.sha256("\0".join(parts).encode()).hexdigest()[:12]


def _code(session: str, speaker: str, art: Artifact, offset: int = 0) -> str:
    return memory_code(session, speaker, art.header.id, art.header.revision + offset)


def simple_private_fact(art: Artifact, subjects: frozenset[str]) -> bool:
    """Shared shape and validity gate. Evidence and disclosure are still required."""
    return private_fact_shape(art, subjects) and valid_at(art)


def private_fact_shape(art: Artifact, subjects: frozenset[str]) -> bool:
    """Check shape only. This cannot authorize reading an expired fact or disclosing text."""
    h, text = art.header, art.payload.get("text")
    return (h.family == "memory" and h.scope == "private" and h.shareable != "secret"
            and h.subject_id in subjects and not h.lineage.derived_from
            and art.payload.get("level") == "fact" and isinstance(text, str)
            and bool(text.strip()) and len(text) <= 100 and not re.search(r"[\r\n\x00-\x1f]", text))


def _date(value: str) -> str:
    return date.fromisoformat(value[:10]).isoformat()


@dataclass(frozen=True)
class PrivateMemories:
    artifacts: ArtifactStore
    cache: ArtifactCache
    sources: SourceStore
    owner: str
    policy: PrivacyPolicy | None = None

    def evidence(self, art: Artifact, session: str, speaker: str) -> list:
        h = art.header
        if (not simple_private_fact(art, profile_subjects(speaker, self.owner))
                or not 1 <= len(h.lineage.sources) <= 64):
            return []
        evidence = self.sources.sources_by_ids(list(h.lineage.sources))
        if any(key not in evidence or evidence[key].id != key or evidence[key].session_id != session
               or evidence[key].speaker_id != speaker or evidence[key].role != "user"
               for key in h.lineage.sources):
            return []
        if h.state == "forgotten":
            # An administrative or automatic retirement must never become user-restorable.
            previous = _DETAIL.fullmatch(evidence[h.lineage.sources[-1]].text.strip())
            original = _code(session, speaker, art, -1)
            if not (previous and previous[1] == "确认遗忘" and previous[2].lower() == original):
                if (self.owner != session or not isinstance(self.artifacts, PrivateGovernanceStore)
                        or not self.artifacts.verified_private_forget(art)
                        or not reviewed_action([evidence[key] for key in h.lineage.sources], original)):
                    return []
            history = self.artifacts.recent_operations(h.id)
            if not history or history[0]["revision"] != h.revision or history[0]["op"] != "forget":
                return []
        info = {}
        disclose([art], 1.0, scene=RecallScene(session, speaker, self.owner, (speaker,)),
                 sources=self.sources, umo=session, owner_umo=self.owner,
                 overrides={}, disclosure_info=info,
                 privacy_policy=self.policy if self.policy is not None else DEFAULT_PRIVACY_POLICY)
        return [evidence[key] for key in h.lineage.sources] if info.get(h.id) == "full" else []

    def restored_review(self, art: Artifact, speaker: str, rows: list, *,
                        cycles_back: int = 0) -> ReviewedAction | None:
        """Check one consecutive forget/restore pair against its exact versions and approvals."""
        offset = -2 * cycles_back
        revision = art.header.revision + offset
        if not rows or art.header.state != "active" or revision < 3:
            return None
        latest = _DETAIL.fullmatch(rows[-1].text.strip())
        if (not latest or latest[1] != "确认恢复"
                or latest[2].lower() != _code(self.owner, speaker, art, offset - 1)):
            return None
        action = reviewed_action(rows[:-1], _code(self.owner, speaker, art, offset - 2))
        if (action and isinstance(self.artifacts, PrivateGovernanceStore)
                and self.artifacts.verified_private_forget(art, restored_revision=revision)):
            return action
        return None

    def _candidates(self, session: str, speaker: str, state: str, code: str) -> Iterator[Artifact]:
        subjects = profile_subjects(speaker, self.owner)
        if isinstance(self.artifacts, PrivateFactHistory):
            for key, revision in self.artifacts.private_fact_heads(session, subjects, state):
                if code and memory_code(session, speaker, key, revision) != code:
                    continue
                art = self.artifacts.get(key)
                if art and art.header.revision == revision and art.header.state == state:
                    yield art
        elif isinstance(self.artifacts, PrivateFactReader):
            for art in self.artifacts.private_facts(session, subjects, state):
                if not code or _code(session, speaker, art) == code:
                    yield art

    def respond(self, text: str, *, session: str, speaker: str, source_id: str) -> str:
        """Require an exact received command before reading or revising anything."""
        if not (speaker and session and source_id and recognizes(text)):
            return ""
        row = self.sources.sources_by_ids([source_id]).get(source_id)
        if (not row or row.id != source_id or row.session_id != session or row.speaker_id != speaker
                or row.role != "user" or row.text.strip() != text):
            return ""
        text = command_name(text)
        listing = _LIST.fullmatch(text)
        detail = _DETAIL.fullmatch(text)
        if not isinstance(self.artifacts, PrivateFactReader):
            return _UNAVAILABLE
        archived = bool(listing and listing[1] == "查看已遗忘记忆" or detail and detail[1] == "确认恢复")
        state = "forgotten" if archived else "active"
        candidates = self._candidates(session, speaker, state, detail[2].lower() if detail else "")
        if listing:
            page = int(listing[2] or 1)
            start = (page - 1) * 5
            lines = []
            skipped = 0
            for art in candidates:
                rows = self.evidence(art, session, speaker)
                if not rows:
                    continue
                if skipped < start:
                    skipped += 1
                    continue
                label = (f"{_date(rows[-1].at)} 遗忘，原编号 {_code(session, speaker, art, -1)}"
                         if archived else art.payload["text"])
                lines.append(f"#{_code(session, speaker, art)} {label}")
                if len(lines) > 5:
                    break
            result = lines[:5] or ["本页暂无可查看的私聊事实。"]
            if len(lines) > 5:
                result.append(f"下一页发送“{listing[1]} {page + 1}”。")
            if archived:
                result.append("发送“确认恢复 编号”重新启用该事实。")
            else:
                result.append("发送“查看记忆来源 编号”或“查看记忆历史 编号”。"
                              "“确认遗忘 编号”停止召回，保留原文与历史，可用“查看已遗忘记忆”找回。")
            return "\n".join(result)
        art = next(candidates, None)
        if art is None or next(candidates, None) is not None:
            return _UNAVAILABLE
        rows = self.evidence(art, session, speaker)
        if not rows:
            return _UNAVAILABLE
        if detail[1] in ("确认遗忘", "确认恢复"):
            h = art.header
            if (source_id in h.lineage.sources or len(rows) > (63 if archived else 62)
                    or self.artifacts.active_dependents(h.id, 1)):
                return _UNAVAILABLE
            lineage = replace(h.lineage, sources=(*h.lineage.sources, source_id))
            updated = revise(art, state="active" if archived else "forgotten", lineage=lineage)
            self.artifacts.commit(updated, expected_revision=h.revision,
                                  op="revise" if archived else "forget",
                                  reason="private memory control", source_ids=lineage.sources,
                                  require_independent=True)
            try:
                if archived:
                    self.cache.put(updated)
                else:
                    self.cache.remove(h.id)
            except Exception:
                self.cache.load()
            if archived:
                return "已恢复这条记忆。"
            return f"已遗忘这条记忆，原文与历史仍保留。如需恢复，发送“确认恢复 #{_code(session, speaker, updated)}”。"
        if detail[1] == "查看记忆来源":
            days = sorted({_date(item.at) for item in rows})
            return f"本次私聊中你发出的 {len(rows)} 条消息，最近的来源日期为" + "、".join(days[-5:]) + "。"
        history = self.artifacts.recent_operations(art.header.id)
        return "最近的版本记录\n" + "\n".join(
            f"v{int(item['revision'])} {_date(item['at'])} {_OPS.get(item['op'], '更新')}"
            for item in history)
