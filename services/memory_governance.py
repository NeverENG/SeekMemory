"""Owner-reviewed retirement of a small, current issue. No pending state survives a restart."""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import datetime
import secrets

from .access_service import AccessService
from .governance_commands import AUDIT, CANCEL, CONFIRM, PREVIEW, VERIFY, codes, reviewed_action
from .memory_quality import review
from .self_management import PrivateGovernanceStore, PrivateMemories, memory_code

try:
    from ..core.domain.memory.artifact import Artifact, revise
    from ..core.domain.memory.source import Source
    from ..recall.profile import profile_subjects
except ImportError:
    from core.domain.memory.artifact import Artifact, revise
    from core.domain.memory.source import Source
    from recall.profile import profile_subjects

_HELP = ("先发“记忆体检”。同组选择 2–4 个编号，第一个保留。发送“预览去重 #保留编号 #多余编号”"
         "或“预览裁决 #保留编号 #停用编号”。逐条核实，再确认。可发“取消治理”或“治理记录”。")
_INVALID = "预览不可用或事实已变化，未执行治理。请重新发送“记忆体检”。"


@dataclass(repr=False)
class _Plan:
    preview: Source
    action: str
    codes: tuple[str, ...]
    issued: float
    number: str
    delivered: bool = False
    checked: dict[str, Source] = field(default_factory=dict)


def _code(view: PrivateMemories, speaker: str, art: Artifact) -> str:
    return memory_code(view.owner, speaker, art.header.id, art.header.revision)


def _current(view: PrivateMemories, access: AccessService, speaker: str, plan: _Plan
             ) -> tuple[tuple[Artifact, ...], dict[str, Source]] | None:
    report = review(view, access)
    kind = "duplicate" if plan.action == "去重" else "conflict"
    wanted = set(plan.codes)
    if (not report or len(wanted) != len(plan.codes)
            or not any(item["kind"] == kind and wanted.issubset(item["codes"]) for item in report["issues"])):
        return None
    found, evidence = {}, {}
    subjects = profile_subjects(speaker, view.owner)
    for art in view.artifacts.private_facts(view.owner, subjects, "active"):
        code = _code(view, speaker, art)
        if code not in wanted:
            continue
        h = art.header
        rows = view.evidence(art, view.owner, speaker)
        if (code in found or not rows or h.state != "active" or h.said_by not in subjects
                or (code != plan.codes[0] and len(rows) + len(wanted) + 3 > 64)
                or len(set(h.lineage.sources)) != len(rows)
                or set(view.artifacts.current_evidence_ids(h.id, 65)) != set(h.lineage.sources)
                or view.artifacts.active_dependents(h.id, 1) or view.artifacts.tree_snapshot(h.id)
                or view.artifacts.tree_children(h.id, 1)):
            return None
        found[code] = art
        evidence.update({row.id: row for row in rows})
    if set(found) != wanted:
        return None
    return tuple(found[key] for key in plan.codes), evidence


def _history(view: PrivateMemories, speaker: str, page: int) -> str:
    entries = []
    subjects = profile_subjects(speaker, view.owner)
    for state in ("forgotten", "active"):
        for art in view.artifacts.private_facts(view.owner, subjects, state):
            h = art.header
            if h.revision < (2 if state == "forgotten" else 3):
                continue
            rows = view.evidence(art, view.owner, speaker)
            if not rows:
                continue
            if state == "forgotten":
                previous = memory_code(view.owner, speaker, h.id, h.revision - 1)
                action = reviewed_action(rows, previous)
                status = f"恢复编号 #{_code(view, speaker, art)}"
            else:
                previous = memory_code(view.owner, speaker, h.id, h.revision - 2)
                action = view.restored_review(art, speaker, rows)
                status = "已恢复"
            if action:
                when = datetime.fromisoformat(rows[-1].at.replace("Z", "+00:00"))
                entries.append((when.timestamp(), f"{when.date()} {action.action} · 原编号 #{previous} · {status}"))
    entries.sort(reverse=True)
    lines = [text for _, text in entries[(page - 1) * 5:page * 5]]
    if not lines:
        return "本页暂无可核对的治理记录。"
    if len(entries) > page * 5:
        lines.append(f"下一页发送“治理记录 {page + 1}”。")
    return "治理记录 · 最近状态\n" + "\n".join(lines) + "\n逐条发送“确认恢复 #恢复编号”。"


class PrivateGovernance:
    def __init__(self) -> None:
        self._plan: _Plan | None = None

    def sent(self, source_id: str, ok: bool) -> None:
        """Do not open verification until the original preview send has returned successfully."""
        if self._plan and self._plan.preview.id == source_id:
            if ok:
                self._plan.delivered = True
            else:
                self._plan = None

    def respond(self, view: PrivateMemories, access: AccessService, text: str, *,
                session: str, speaker: str, source_id: str, now: float) -> str:
        if (not session or session != view.owner or not speaker or not source_id
                or session.split(":")[1:] != ["FriendMessage", speaker] or session.startswith(":")
                or not access.may_recall(session, speaker) or not access.may_remember(session, speaker)):
            return ""
        if not isinstance(view.artifacts, PrivateGovernanceStore):
            return "当前仓储不支持原子治理，请勿逐条替代批量提交。"
        command = view.sources.sources_by_ids([source_id]).get(source_id)
        if (not command or command.id != source_id or command.role != "user" or command.text.strip() != text
                or command.session_id != session or command.speaker_id != speaker):
            return ""
        at = datetime.fromisoformat(command.at.replace("Z", "+00:00"))
        if at.tzinfo is None or not 0 <= now - at.timestamp() < 300:
            return _INVALID
        if audit := AUDIT.fullmatch(text):
            return _history(view, speaker, int(audit[1] or "1"))
        if text == CANCEL:
            self._plan = None
            return "已取消治理，未修改记忆。"
        if preview := PREVIEW.fullmatch(text):
            self._plan = None
            plan = _Plan(command, preview[1], codes(preview), now, f"{secrets.randbelow(100_000_000):08d}")
            current = _current(view, access, speaker, plan)
            if current is None:
                return _INVALID
            arts, rows = current
            lines = [f"{plan.action}预览 · 5 分钟内有效，尚未修改记忆。"]
            for index, art in enumerate(arts):
                dates = [datetime.fromisoformat(rows[k].at.replace("Z", "+00:00")).date()
                         for k in art.header.lineage.sources]
                label = "保留" if index == 0 else "停止召回"
                lines.append(f"{label} #{plan.codes[index]} · {len(dates)} 条来源，最近 {max(dates)}\n"
                             f"「{art.payload['text']}」")
            lines.append("逐条发送“核实记忆 #编号”，包括保留项。核实全部后才能确认。"
                         "原文和历史保留，可逐条恢复。存疑请发“取消治理”。")
            self._plan = plan
            return "\n".join(lines)
        verify, confirm = VERIFY.fullmatch(text), CONFIRM.fullmatch(text)
        if not verify and not confirm:
            return _HELP
        plan = self._plan
        if (not plan or plan.preview.session_id != session or not 0 <= now - plan.issued < 300):
            self._plan = None
            return _INVALID
        if at.timestamp() < int(plan.issued):
            return _INVALID
        if not plan.delivered:
            return "请等待预览送达后再核实。"
        if verify:
            key = verify[1].lstrip("#").lower()
            if key not in plan.codes:
                return "编号不在本次预览中，未核实。"
            if _current(view, access, speaker, plan) is None:
                self._plan = None
                return _INVALID
            plan.checked.setdefault(key, command)
            if len(plan.checked) < len(plan.codes):
                label = "保留" if key == plan.codes[0] else "停止召回"
                return f"#{key} · {label}。已核实 {len(plan.checked)}/{len(plan.codes)} 条，尚未修改记忆。"
            return (f"已全部核实。保留 #{plan.codes[0]}，其余 {len(plan.codes) - 1} 条停止召回。"
                    f"请发“确认治理 {plan.number}”或“取消治理”。")
        if len(plan.checked) != len(plan.codes) or confirm[1] != plan.number:
            return "请逐条核实并核对本次单号，尚未修改记忆。"
        self._plan = None
        current = _current(view, access, speaker, plan)
        if current is None:
            return _INVALID
        arts, evidence = current
        trail = (plan.preview, *(plan.checked[k] for k in plan.codes), command)
        ids = tuple(row.id for row in trail)
        if len(set(ids)) != len(ids) or set(ids).intersection(evidence):
            return _INVALID
        evidence.update({row.id: row for row in trail})
        updates = tuple(revise(art, state="forgotten", lineage=replace(
            art.header.lineage, sources=(*art.header.lineage.sources, *ids))) for art in arts[1:])
        view.artifacts.commit_reviewed_forget(arts, updates, evidence)
        try:
            for art in updates:
                view.cache.remove(art.header.id)
        except Exception:
            view.cache.load()
        recovery = " ".join("#" + _code(view, speaker, art) for art in updates)
        return (f"已保留 #{plan.codes[0]}，已停止召回 {len(updates)} 条。其他记忆未改动。"
                f"恢复编号 {recovery}。可发“治理记录”回看，或逐条发“确认恢复 #恢复编号”。")
