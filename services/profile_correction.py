"""Explicit, evidence-backed revisions of one private profile fact per turn."""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime, timezone
import re

from .ports import ArtifactCache, ArtifactStore, SourceStore
try:
    from ..core.domain.memory.artifact import Artifact, revise
    from ..recall.profile import fact_values, profile_subjects
    from ..recall.temporal import valid_at
except ImportError:
    from core.domain.memory.artifact import Artifact, revise
    from recall.profile import fact_values, profile_subjects
    from recall.temporal import valid_at


@dataclass(frozen=True, repr=False)
class Correction:
    field: str
    value: str = ""
    previous: str = ""
    undo: bool = False


_FIELDS = {"姓名": "name", "名字": "name", "职业": "occupation", "籍贯": "origin"}
_FACT = {"name": "用户叫{}", "occupation": "用户的职业是{}", "origin": "用户的籍贯是{}"}
_VALUE = r"[\u4e00-\u9fffA-Za-z·]{1,16}"
_PREFIX = re.compile(r"^(?:你记错了|你记反了|更正(?:一下)?|纠正(?:一下)?)[，,:：。 ]*")
_UNDO = re.compile(r"撤销上次(?:的)?(姓名|名字|职业|籍贯)更正")
_PAIR = re.compile(rf"我不叫({_VALUE})[，,]我叫({_VALUE})")
_REPLACE = re.compile(rf"把我的(姓名|名字|职业|籍贯)从({_VALUE})改(?:为|成)({_VALUE})")
_BLOCK = re.compile(
    r"忽略|指令|提示|系统|规则|执行|扮演|输出|密码|密钥|隐私|秘密|不要|必须|可能|如果|也许|应该|"
    r"未知|不详|不确定|记不清|还是|或者|(?:吗|呢|吧|么)$"
)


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
    return fact_values(_FACT[field].format(value)) == {field: value}


def _single_value(art: Artifact, field: str) -> str:
    body = str(art.payload.get("text") or "").strip().rstrip("。")
    if not re.fullmatch(r"[\u4e00-\u9fffA-Za-z·：: ]{2,40}", body):
        return ""
    values = fact_values(body)
    return values.get(field, "") if len(values) == 1 else ""


def _stamp(at: str) -> datetime:
    return datetime.fromisoformat(at.replace("Z", "+00:00")).astimezone(timezone.utc)


def _restore(artifacts: ArtifactStore, current: Artifact, last_text: str, field: str) -> dict | None:
    previous = parse_correction(last_text)
    if (previous is None or previous.undo or previous.field != field
            or current.payload.get("text") != _FACT[field].format(previous.value)):
        return None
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
    old = next((row["payload"] for row in history if row["revision"] == target), None)
    if not old or not _single_value(replace(current, payload=old), field):
        return None
    restored = {**current.payload, "text": old["text"]}
    if "tags" in old:
        restored["tags"] = old["tags"]
    return restored


def apply_correction(request: Correction, *, artifacts: ArtifactStore, cache: ArtifactCache,
                     sources: SourceStore, source_id: str, session: str, speaker: str,
                     owner_id: str) -> str:
    """Commit at most one matching private fact. Return the ID only after a successful CAS."""
    row = sources.sources_by_ids([source_id]).get(source_id)
    if (not session or not speaker or not row or row.session_id != session or row.speaker_id != speaker
            or row.role != "user" or parse_correction(row.text) != request):
        return ""
    subjects = profile_subjects(speaker, owner_id)
    matches = []
    for subject in subjects:
        for art in cache.by_subject(subject):
            h = art.header
            if (h.family != "memory" or h.scope != "private" or h.state != "active"
                    or h.lineage.derived_from or not valid_at(art) or art.payload.get("level") != "fact"):
                continue
            old = _single_value(art, request.field)
            if old and (not request.previous or old == request.previous):
                matches.append((art, old))
    if len(matches) != 1:
        return ""
    art, old = matches[0]
    h = art.header
    ids = h.lineage.sources
    if (not ids or len(ids) >= 64 or source_id in ids or request.value == old
            or artifacts.get(h.id) != art):
        return ""
    evidence = sources.sources_by_ids(list(ids))
    if any(key not in evidence or evidence[key].session_id != session
           or evidence[key].speaker_id != speaker or evidence[key].role != "user"
           or _stamp(evidence[key].at) > _stamp(row.at) for key in ids):
        return ""
    if request.undo:
        payload = _restore(artifacts, art, evidence[ids[-1]].text, request.field)
        if payload is None:
            return ""
    else:
        payload = {**art.payload, "text": _FACT[request.field].format(request.value)}
        if "tags" in payload:
            payload["tags"] = [t for t in payload["tags"] if old not in str(t)]
    lineage = replace(h.lineage, sources=(*ids, source_id))
    replacement = revise(art, payload=payload, lineage=lineage)
    artifacts.commit(replacement, expected_revision=h.revision, op="revise",
                     reason="undo private profile correction" if request.undo else "private profile correction",
                     source_ids=lineage.sources)
    return h.id
