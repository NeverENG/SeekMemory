"""Replay and score raw dialogue entirely in memory / 仅在内存中重放原话并判分。"""
from __future__ import annotations

from collections import Counter
from collections.abc import Iterable
from dataclasses import asdict, dataclass
import hashlib

from recall.intent import intent_of

from .corpus import Day, OWNER, TimedProbe, fingerprint_row, timeline
from .report import summarize
from .scoring import grade
from .source_index import RawResult, SourceIndex
from .spec import SCENES, Case, Profile, digest


RECALL_K = 8
BUDGET_CHARS = 600


def score_source(issue: TimedProbe, index: SourceIndex, text: str, k: int, budget: int,
                 *, loose: bool, arm: str = "source") -> dict:
    """Use the same raw retrieval and scoring in both modes / 为两种模式共用原话检索和判分。"""
    session = SCENES[issue.probe.scene][0]
    raw = index.query(text, session, k + (2 if loose else 0), budget, recent=arm == "recent")
    return score_raw(issue, raw, k, arm=arm)


def score_raw(issue: TimedProbe, raw: RawResult, k: int, *, arm: str = "source") -> dict:
    """Grade the same evidence fields for lexical and vector ranks / 以相同证据字段判分词法及向量排序。"""
    scored = grade(issue, arm=arm, delivered=raw.delivered, context=raw.context, picked=raw.picked)
    scored.update(context_chars=len(raw.context), picked=len(raw.picked), delivered=len(raw.delivered),
                  eligible_sources=raw.eligible,
                  top_k=grade(issue, arm=arm, delivered=raw.picked[:k], context="")["hit_groups"])
    return scored


@dataclass(frozen=True)
class RawQuery:
    """Unmodified query text and common raw-retrieval limits / 未改写的问句和共用的原话检索限制。"""

    text: str
    k: int
    budget: int


def raw_query(issue: TimedProbe, variant: str) -> RawQuery:
    """Apply the same diagnostic context and limits to both rankings / 给两种排序使用相同诊断前文与限额。"""
    q = issue.probe
    text = q.diagnostic_text if variant else q.text
    if variant == "with-prior-context":
        text = f"{q.prefix}\n{text}"
    loose = intent_of(text) == "loose"
    return RawQuery(text, RECALL_K + (2 if loose else 0), int(BUDGET_CHARS * (1.4 if loose else 1.0)))


def probe_variants(issue: TimedProbe) -> tuple[str, ...]:
    """List the scored question first, then optional diagnostic variants / 先列计分题，再列可选诊断变体。"""
    return ("", "without-prior-context", "with-prior-context") if issue.probe.prefix else ("",)


def _probe(issue: TimedProbe, index: SourceIndex, variant: str) -> dict:
    q = issue.probe
    query = raw_query(issue, variant)
    raw = index.query(query.text, SCENES[q.scene][0], query.k, query.budget)
    result = score_raw(issue, raw, RECALL_K)
    return {"id": issue.key + (f"/{variant}" if variant else ""), "theme": issue.case.theme,
            "difficulty": q.difficulty, "kind": q.kind, "phase": q.phase, "date": issue.at.isoformat(),
            "audience": q.scene, "context_variant": bool(q.prefix), "diagnostic": bool(variant),
            "variant": variant, "char_budget": query.budget, "results": {"source": result}}


def play_source(cases: tuple[Case, ...], profile: Profile, name: str, *, revision: str, evaluator: str,
                days: Iterable[Day] | None = None) -> dict:
    """Stream only observed messages; never initialize production or a model.

    只逐步读入已经发生的消息，不初始化生产流程或模型。
    """
    index = SourceIndex({value[0] for value in SCENES.values()})
    fingerprint = hashlib.sha256()
    probes: list[dict] = []
    seen: Counter[str] = Counter()

    def ask(questions: tuple[TimedProbe, ...]) -> None:
        for issue in questions:
            probes.extend(_probe(issue, index, variant) for variant in probe_variants(issue))

    for day in timeline(cases, profile) if days is None else days:
        ask(day.after)
        for source in day.sources:
            index.add(source)
            fingerprint.update(fingerprint_row(source))
            seen[source.session_id] += 1
        ask(day.before)

    expected = sum(len(case.probes) for case in cases)
    graded = sum(not row["diagnostic"] for row in probes)
    messages = sum(seen.values())
    reason = ""
    if messages != profile.messages:
        reason = "message_count_mismatch"
    elif graded != expected:
        reason = "probe_count_mismatch"
    elif name == "full" and seen[OWNER] < 100_000:
        reason = "insufficient_owner_history"
    return {"schema": 1, "mode": "source-only", "profile": name, "profile_spec": asdict(profile),
            "revision": revision, "evaluator_sha256": evaluator, "fixture_sha256": digest(cases),
            "calendar": "UTC+08:00", "corpus_sha256": fingerprint.hexdigest(),
            "config": {"recall_k": RECALL_K, "budget_chars": BUDGET_CHARS},
            "messages": messages, "owner_messages": seen[OWNER], "probes": probes,
            "status": "incomplete" if reason else "complete", "reason": reason,
            "model": {"model": "none", "calls": 0, "input_tokens": 0, "output_tokens": 0},
            "score": summarize(probes, complete=not reason, expected=expected, formal=False, source_only=True)}
