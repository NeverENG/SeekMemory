"""Bounded, read-only reconciliation for disclosable owner facts. No raw content in reports."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
import re
import unicodedata

from .access_service import AccessService
from .self_management import PrivateMemories, memory_code, simple_private_fact

try:
    from ..core.domain.memory.disclosure import DEFAULT_PRIVACY_POLICY, DisclosureLevel, RecallScene
    from ..recall.profile import fact_values, profile_subjects
except ImportError:
    from core.domain.memory.disclosure import DEFAULT_PRIVACY_POLICY, DisclosureLevel, RecallScene
    from recall.profile import fact_values, profile_subjects


@dataclass(frozen=True, repr=False)
class _Claim:
    field: str
    value: str


def _normalize(text: str) -> str:
    text = unicodedata.normalize("NFC", text)
    return " ".join(text.strip().removesuffix("。").split())


def _claim(text: str, *, source: bool = False) -> _Claim | None:
    """Compare only single, unqualified assertions. Keep nicknames and historical facts separate."""
    if len(text) > 100:
        return None
    line = _normalize(text)
    if source and not line.startswith("我"):
        return None
    if re.search(r"[，,；;？?！!。]|以前|之前|过去|曾经|当时|原来|后来|改名|改叫|更正|可能|也许|据说|如果|或|假如", line):
        return None
    body = re.sub(r"^(?:用户|本人|主人|我|他|她)", "", line)
    pref = re.fullmatch(r"(不?)喜欢((?:喝|吃|听|玩|看)[\w]{1,12})", body)
    if pref:
        return _Claim("preference:" + pref[2], "negative" if pref[1] else "positive")
    if not re.match(r"^(?:叫|名叫|的?(?:姓名|名字|出生地|生日|籍贯|职业|主业)|出生在|出生于)", body):
        return None
    values = fact_values(line)
    if len(values) != 1:
        return None
    field, value = next(iter(values.items()))
    if field == "origin" and "出生" in body:
        field = "birthplace"
    if field == "birthday":
        day = re.fullmatch(r"([0-9]{1,2})月([0-9]{1,2})[日号]", value)
        if not day:
            return None
        value = f"{int(day[1])}-{int(day[2])}"
    return _Claim(field, value)


def _issue(kind: str, reason: str, advice: str, codes: list[str]) -> dict:
    return {"kind": kind, "reason": reason, "advice": advice, "codes": codes[:4]}


def review(view: PrivateMemories, access: AccessService) -> dict | None:
    """Only an owner route with an exact, current, private source anchor enters the review."""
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
    groups: dict[str, list[str]] = defaultdict(list)
    claims: dict[str, dict[str, str]] = defaultdict(dict)
    issues = []
    checked = 0
    window = candidates(session, subjects, "active")[:120]
    for art in window:
        h = art.header
        if (h.state != "active" or h.said_by not in subjects or not simple_private_fact(art, subjects)
                or len(h.lineage.sources) > 64):
            continue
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
        checked += 1
        if (set(links) != set(h.lineage.sources) or set(rows) != ids
                or any(not row.text.strip() for row in rows.values())):
            issues.append(_issue("evidence", "当前版本的来源关联不完整。",
                                 "缺少可核对的原文或版本关联，暂缓处理，不要自动合并。", []))
            continue
        text = _normalize(art.payload["text"])
        claim = _claim(text)
        supported = False
        statements = [rows[k] for k in h.lineage.sources]
        # Strip only consecutive, proven administrative pairs. Each uses at least
        # five evidence slots, so the 64-source bound limits this walk to 12 pairs.
        for cycles_back in range(len(statements) // 5):
            restored = view.restored_review(art, speaker, statements, cycles_back=cycles_back)
            if not restored:
                break
            statements = statements[:-restored.source_count - 1]
        if claim and len(statements) == 1:
            original = _claim(statements[0].text, source=True)
            supported = original == claim
            if original and original.field == claim.field and original.value != claim.value:
                issues.append(_issue("evidence", "事实与唯一来源中的明确说法不一致。",
                                     "可能存在抽取偏差，请在主人私聊核对原话后明确更正。", []))
                continue
        code = memory_code(session, speaker, h.id, h.revision)
        if text:
            groups[text].append(code)
        # A paraphrase that dropped a time qualifier, or a revision backed by
        # several turns, cannot establish a present contradiction on its own.
        if claim and supported:
            claims[claim.field].setdefault(claim.value, code)

    evidence = issues
    issues = []
    limited = len(window) == 120
    for values in claims.values():
        if len(values) > 1:
            limited |= len(values) > 4
            issues.append(_issue("conflict", "同一资料项有不同说法，或同一偏好出现相反表述。",
                                 "核对来源日期和版本，区分情况变化与记错。无法确认时保留两者。", list(values.values())))
    for codes in groups.values():
        if len(codes) > 1:
            limited |= len(codes) > 4
            issues.append(_issue("duplicate", "多条有效事实的正文一致，忽略空白差异与末尾句号。",
                                 "先核对来源和时间，确认属于同一件事再决定是否遗忘多余版本。", codes))
    issues.extend(evidence)
    return {"checked": checked, "limited": limited or len(issues) > 12, "issues": issues[:12],
            **{kind: sum(i["kind"] == kind for i in issues) for kind in ("duplicate", "conflict", "evidence")}}


def summary(report: dict | None) -> str:
    if report is None:
        return "暂时无法核对记忆，请稍后重试。"
    lines = [f"记忆体检 · 已检查 {report['checked']} 条主人私聊事实。",
             f"疑似重复 {report['duplicate']} 组，可能冲突 {report['conflict']} 组，证据待核 {report['evidence']} 条。"]
    for item in report["issues"][:3]:
        codes = " ".join("#" + code for code in item["codes"])
        lines.append(f"{codes} {item['reason']}{item['advice']}".strip())
    if report["limited"] or len(report["issues"]) > 3:
        lines.append("仅展示部分结果，更多信息请查看管理页的记忆库。")
    if report["duplicate"] or report["conflict"]:
        lines.append("同组可发“预览去重 #保留编号 #多余编号”或“预览裁决 #保留编号 #停用编号”。")
    lines.append("可发送“查看记忆来源 #编号”或“查看记忆历史 #编号”核实。本次未修改记忆。")
    return "\n".join(lines)
