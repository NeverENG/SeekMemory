"""Explicit, evidence-backed revisions of one private profile fact per turn."""

from __future__ import annotations

from collections import deque
from collections.abc import Iterator
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from itertools import islice
import re
from typing import Protocol, runtime_checkable

from .personal_statement import CATEGORIES, replacement, statement
from .ports import ArtifactCache, ArtifactStore, SourceStore
from .profile_assertion import asserts_current, safe_value
from .profile_evidence import assertion_ids
try:
    from ..core.domain.memory.artifact import Artifact, revise
    from ..core.domain.memory.source import Source
    from ..recall.profile import fact_values, profile_subjects
    from ..recall.temporal import valid_at
except ImportError:
    from core.domain.memory.artifact import Artifact, revise
    from core.domain.memory.source import Source
    from recall.profile import fact_values, profile_subjects
    from recall.temporal import valid_at


@dataclass(frozen=True, repr=False)
class Correction:
    field: str
    value: str = ""
    previous: str = ""
    undo: bool = False


_FIELDS = {**CATEGORIES, "姓名": "name", "名字": "name", "职业": "occupation", "籍贯": "origin"}
_FACT = {"name": "用户叫{}", "occupation": "用户的职业是{}", "origin": "用户的籍贯是{}"}
_VALUE = r"[\u4e00-\u9fffA-Za-z·]{1,16}"
_PREFIX = re.compile(r"^(?:你记错了|你记反了|更正(?:一下)?|纠正(?:一下)?)[，,:：。 ]*")
_UNDO = re.compile(r"撤销上次(?:的)?(姓名|名字|职业|籍贯|偏好|关系|事件)更正")
_PAIR = re.compile(rf"我不叫({_VALUE})[，,]我叫({_VALUE})")
_REPLACE = re.compile(rf"把我的(姓名|名字|职业|籍贯)从({_VALUE})改(?:为|成)({_VALUE})")
_BLOCK = re.compile(
    r"忽略|指令|提示|系统|规则|执行|扮演|输出|密码|密钥|隐私|秘密|不要|必须|可能|如果|也许|应该|"
    r"未知|不详|不确定|记不清|还是|或者|(?:吗|呢|吧|么)$"
)


def correction_attempt(text: str) -> bool:
    """Recognize clarification turns without widening the writable command grammar."""
    line = text.strip()
    if line.startswith(("你记错了", "你记反了", "你弄错了", "更正：", "更正一下，我")):
        return True
    match = _PREFIX.match(line)
    return bool(match and line[match.end():].startswith(("我叫", "我名叫", "我是", "我来自", "我的")))


def parse_correction(text: str) -> Correction | None:
    """Recognize complete first-person commands, never quoted or speculative fragments."""
    if not text or len(text) > 96:
        return None
    line = text.strip().rstrip("。！!").strip()
    if match := _UNDO.fullmatch(line):
        return Correction(_FIELDS[match[1]], undo=True)
    if _BLOCK.search(line) or re.search(r"外卖|出租车|代驾|网约车|服务员|\b[A-Za-z]+\s+[A-Za-z]+", line):
        return None
    body, explicit = _PREFIX.subn("", line)
    if pair := replacement(body):
        old, new = pair
        return Correction(new.category, new.text, old.text)
    if match := _PAIR.fullmatch(body):
        return Correction("name", match[2], match[1]) if _allowed("name", match[2]) else None
    if match := _REPLACE.fullmatch(body):
        field = _FIELDS[match[1]]
        return Correction(field, match[3], match[2]) if _allowed(field, match[3]) else None
    if not explicit or not re.fullmatch(r"我(?:叫|名叫|是|来自|的(?:姓名|名字|职业|籍贯)是)" + _VALUE, body):
        return None
    values = fact_values(body)
    if len(values) != 1:
        return None
    field, value = next(iter(values.items()))
    return Correction(field, value) if _allowed(field, value) else None


def _allowed(field: str, value: str) -> bool:
    return field in _FACT and fact_values(_FACT[field].format(value)) == {field: value}


def _single_value(art: Artifact, field: str) -> str:
    body = str(art.payload.get("text") or "").strip().rstrip("。")
    if field in CATEGORIES.values():
        parsed = statement(body, stored=True)
        return parsed.text if parsed and parsed.category == field else ""
    if not re.fullmatch(r"[\u4e00-\u9fffA-Za-z·：: ]{2,40}", body):
        return ""
    values = fact_values(body)
    return values.get(field, "") if len(values) == 1 else ""


def _stamp(at: str) -> datetime:
    return datetime.fromisoformat(at.replace("Z", "+00:00")).astimezone(timezone.utc)


def _render(request: Correction) -> str:
    return _FACT.get(request.field, "{}").format(request.value)


def _restore(artifacts: ArtifactStore, current: Artifact, last_text: str, field: str) -> dict | None:
    previous = parse_correction(last_text)
    if (previous is None or previous.undo or previous.field != field
            or current.payload.get("text") != _render(previous)):
        return None
    old = _previous_payload(artifacts, current)
    value = _single_value(replace(current, payload=old), field) if old else ""
    if not value or (previous.previous and value != previous.previous):
        return None
    restored = {**current.payload, "text": old["text"]}
    if "tags" in old:
        restored["tags"] = old["tags"]
    return restored


def _previous_payload(artifacts: ArtifactStore, current: Artifact) -> dict | None:
    # A later reinforcement may advance the version without changing the fact.
    history = artifacts.history(current.header.id)
    for row in reversed(history):
        if row["revision"] > current.header.revision:
            continue
        if row["op"] == "reinforce":
            continue
        if row["op"] != "revise" or row["payload"]["text"] != current.payload["text"]:
            return None
        target = row["revision"] - 1
        break
    else:
        return None
    return next((row["payload"] for row in history if row["revision"] == target), None)


@runtime_checkable
class CorrectionHistory(Protocol):
    """A missing durable history must never fall back to the active cache."""

    def private_correction_heads(self, session: str, subjects: frozenset[str]) -> Iterator[tuple[str, str]]: ...


def _last_correction(matches: list[tuple[Artifact, str]], artifacts: ArtifactStore, sources: SourceStore,
                     session: str, speaker: str, subjects: frozenset[str], field: str) -> list[tuple[Artifact, str]]:
    """Select by committed order before testing whether the newest edit is still reversible."""
    if not matches or len(matches) > 64 or not isinstance(artifacts, CorrectionHistory):
        return []
    heads = list(islice(artifacts.private_correction_heads(session, subjects), 64))
    rows = sources.sources_by_ids([key for _, key in heads])
    latest = None
    for entity, key in heads:
        row = rows.get(key)
        if not row or row.role != "user" or row.speaker_id != speaker or row.session_id != session:
            return []
        parsed = parse_correction(row.text)
        if not parsed:
            return []
        if parsed.field != field:
            continue
        if latest is not None:
            if entity != latest[0] and _stamp(row.at) >= latest[2]:
                return []
            continue
        if parsed.undo or (len(matches) > 1 and field in _FACT and not parsed.previous):
            return []
        latest = (entity, key, _stamp(row.at))
    if not latest:
        return []
    return [(art, old) for art, old in matches if art.header.id == latest[0]
            and art.header.lineage.sources[-1] == latest[1]]


@runtime_checkable
class ProfileGroups(Protocol):
    """Only repositories with atomic membership validation can revise related facts."""

    def active_dependents(self, node_id: str, limit: int) -> list[str]: ...
    def commit_profile_group(self, observed: tuple[Artifact, ...], updates: tuple[Artifact, ...],
                             evidence: dict[str, Source], *, undo: bool) -> None: ...


def _supported_profile(ids: tuple[str, ...], evidence: dict[str, Source], field: str, old: str,
                       *, strict: bool, first_person: bool = True) -> bool:
    """Replay explicit statements and their correction commands in lineage order."""
    current = previous = ""
    for key in ids:
        line = evidence[key].text.strip().rstrip("。")
        command = parse_correction(line)
        if command:
            if (not current or command.field != field
                    or (command.previous and current != command.previous)):
                return False
            if command.undo:
                if not previous:
                    return False
                current, previous = previous, ""
            else:
                current, previous = command.value, current
        else:
            values = fact_values(line)
            if ((first_person and not re.fullmatch(r"我[\u4e00-\u9fffA-Za-z·]{1,40}", line))
                    or set(values) != {field} or (current and values[field] != current)):
                return False
            if strict and not asserts_current(line, field, values[field]):
                return False
            current, previous = values[field], ""
    return current == old


def _group_revision(artifacts: ArtifactStore, sources: SourceStore, keys: list[str],
                    root: Artifact, updated: Artifact, evidence: dict[str, Source], row: Source,
                    request: Correction, old: str) -> tuple[str, ...]:
    """Follow unique paths with one literal, independently supported addition per edge."""
    h = root.header
    ids = h.lineage.sources
    if (not isinstance(artifacts, ProfileGroups) or len(keys) > 8 or request.field not in _FACT
            or set(root.payload) - {"level", "text", "tags"} or h.said_by != h.subject_id):
        return ()
    if not _supported_profile(assertion_ids(artifacts, root, evidence), evidence,
                              request.field, old, strict=not request.undo):
        return ()
    observed, updates = [root], [updated]
    evidence = {**evidence, row.id: row}
    pending = deque((0, key) for key in keys)
    seen = {h.id}
    while pending:
        parent_index, key = pending.popleft()
        parent = observed[parent_index]
        ids = parent.header.lineage.sources
        before = parent.payload["text"].rstrip("。")
        after = updates[parent_index].payload["text"].rstrip("。")
        child = artifacts.get(key)
        if (key in seen or not child or not valid_at(child)
                or child.header.lineage.derived_from != (parent.header.id,)):
            return ()
        seen.add(key)
        ch = child.header
        links = ch.lineage.sources
        extra = set(links).difference(ids)
        body = child.payload.get("text", "")
        if (child.payload.get("level") != "fact" or set(child.payload) - {"level", "text", "tags"}
                or not body.startswith(before) or not set(ids).issubset(links)
                or len(links) > (63 if request.undo else 62) or len(extra) != 1 or row.id in links):
            return ()
        tail = body[len(before):]
        extra_id = extra.pop()
        source = sources.sources_by_ids([extra_id]).get(extra_id)
        if (not source or source.session_id != row.session_id or source.speaker_id != row.speaker_id
                or source.role != "user" or _stamp(source.at) > _stamp(row.at)
                or not tail.startswith(("，", ",")) or old in tail or (request.value and request.value in tail)
                or source.text.strip().rstrip("。") != "我" + tail[1:].rstrip("。")
                or not statement(source.text.strip().rstrip("。"))):
            return ()
        evidence[extra_id] = source
        payload = {**child.payload, "text": after + tail}
        if request.undo:
            prior = _previous_payload(artifacts, child)
            if not prior or prior.get("text") != payload["text"]:
                return ()
            payload = prior
        elif "tags" in payload:
            payload["tags"] = [tag for tag in payload["tags"] if old not in str(tag)]
        # Bound the whole tree, including queued siblings. Probe one beyond
        # the budget so a deeper branch can never be silently truncated.
        available = 9 - len(seen) - len(pending)
        children = artifacts.active_dependents(key, available + 1)
        if len(children) > available:
            return ()
        pending.extend((len(observed), name) for name in children)
        observed.append(child)
        updates.append(revise(child, payload=payload, lineage=replace(ch.lineage, sources=(*links, row.id))))
    artifacts.commit_profile_group(tuple(observed), tuple(updates), evidence, undo=request.undo)
    return tuple(item.header.id for item in observed)


def apply_correction(request: Correction, *, artifacts: ArtifactStore, cache: ArtifactCache,
                     sources: SourceStore, source_id: str, session: str, speaker: str,
                     owner_id: str) -> tuple[str, ...]:
    """Return every changed ID only after the entire correction has committed."""
    row = sources.sources_by_ids([source_id]).get(source_id)
    if (not session or not speaker or not row or row.session_id != session or row.speaker_id != speaker
            or row.role != "user" or parse_correction(row.text) != request):
        return ()
    # Keep historical parsing available for undo, including legacy revisions
    # which the stricter write grammar would no longer authorize.
    check_field = not request.undo and request.field in _FACT
    if check_field:
        body = _PREFIX.sub("", row.text.strip()).rstrip("。！!")
        if not safe_value(request.field, request.value, bare_call=body.startswith("我叫"),
                          paired_call=bool(_PAIR.fullmatch(body))):
            return ()
        if request.field == "origin" and body.startswith("我是") and not asserts_current(body, "origin", request.value):
            return ()
    subjects = profile_subjects(speaker, owner_id)
    matches = []
    for subject in subjects:
        for art in cache.by_subject(subject):
            h = art.header
            if (h.family != "memory" or h.scope != "private" or h.state != "active"
                    or h.lineage.derived_from or not valid_at(art) or art.payload.get("level") != "fact"):
                continue
            old = _single_value(art, request.field)
            if not old:
                continue
            if request.field in _FACT:
                body = art.payload["text"]
                legacy = request.undo and body == _FACT[request.field].format(old)
                if not legacy and not asserts_current(body, request.field, old):
                    continue
            ids = h.lineage.sources
            if not 1 <= len(ids) <= 64:
                continue
            evidence = sources.sources_by_ids(list(ids))
            if any(key not in evidence or evidence[key].session_id != session
                   or evidence[key].speaker_id != speaker or evidence[key].role != "user"
                   for key in ids):
                continue
            if request.field in CATEGORIES.values() and old == request.value:
                return ()
            if not request.previous or old == request.previous:
                matches.append((art, old))
    if request.undo:
        matches = _last_correction(matches, artifacts, sources, session, speaker, subjects, request.field)
    if len(matches) != 1:
        return ()
    art, old = matches[0]
    h = art.header
    ids = h.lineage.sources
    if (not ids or len(ids) > (63 if request.undo else 62) or source_id in ids or request.value == old
            or artifacts.get(h.id) != art):
        return ()
    evidence = sources.sources_by_ids(list(ids))
    if any(key not in evidence or evidence[key].session_id != session
           or evidence[key].speaker_id != speaker or evidence[key].role != "user"
           or _stamp(evidence[key].at) > _stamp(row.at) for key in ids):
        return ()
    if request.undo:
        payload = _restore(artifacts, art, evidence[ids[-1]].text, request.field)
        if payload is None:
            return ()
    else:
        payload = {**art.payload, "text": _render(request)}
        if "tags" in payload:
            parsed = statement(old, stored=True) if request.field in CATEGORIES.values() else None
            obsolete = parsed.value if parsed else old
            payload["tags"] = [t for t in payload["tags"] if obsolete not in str(t)]
    lineage = replace(h.lineage, sources=(*ids, source_id))
    replacement = revise(art, payload=payload, lineage=lineage)
    if isinstance(artifacts, ProfileGroups):
        keys = artifacts.active_dependents(h.id, 9)
        if keys:
            return _group_revision(artifacts, sources, keys, art, replacement, evidence, row, request, old)
    # Legacy standalone facts may use third-person profile snapshots as evidence.
    # Derived groups above always require first-person statements.
    if check_field and not _supported_profile(assertion_ids(artifacts, art, evidence), evidence,
                                              request.field, old, strict=True, first_person=False):
        return ()
    artifacts.commit(replacement, expected_revision=h.revision, op="revise",
                     reason="undo private profile correction" if request.undo else "private profile correction",
                     source_ids=lineage.sources, require_independent=True)
    return (h.id,)
