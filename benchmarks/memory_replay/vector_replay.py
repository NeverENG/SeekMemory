"""Compare BM25 and exact vector ranking with the same raw-memory replay.

沿用同一原话重放，对比 BM25 与精确向量排序。
"""
from __future__ import annotations

from bisect import bisect_left
from collections import Counter, defaultdict
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from core.domain.memory.source import Source
from .corpus import TimedProbe, timeline
from .report import summarize_context_errors
from .source_index import render_raw
from .source_replay import RECALL_K, play_source, probe_variants, raw_query, score_raw
from .spec import SCENES, Case, Profile
from .vector_cache import document_vectors, normalized
from .vector_model import BATCH_SIZE, OllamaEmbeddings


@dataclass(frozen=True)
class _Target:
    issue: TimedProbe
    variant: str
    cutoff: int

    @property
    def key(self) -> str:
        return self.issue.key + (f"/{self.variant}" if self.variant else "")


def _rank(documents: np.ndarray, sources: list[Source], indices: list[int], eligible: int,
          query: np.ndarray, k: int) -> list[Source]:
    # Filter by scope and time before the dot products, including at the boundary of a day.
    # 计算相似度前先按会话范围和提问时间筛选，包括一天的边界。
    scores = np.empty(eligible, dtype=np.float32)
    for start in range(0, eligible, 8192):
        stop = min(start + 8192, eligible)
        scores[start:stop] = documents[indices[start:stop]] @ query
    if eligible > k:
        threshold = np.partition(scores, eligible - k)[eligible - k]
        candidates = np.flatnonzero(scores >= threshold)
    else:
        candidates = range(eligible)
    ranked = sorted(candidates, key=lambda i: (-float(scores[i]), sources[indices[i]].id))[:k]
    return [sources[indices[i]] for i in ranked]


def play_vector(cases: tuple[Case, ...], profile: Profile, name: str, *, cache: Path, revision: str,
                evaluator: str, progress: Callable[[dict], None]) -> dict:
    """Encode the frozen corpus locally and report paired changes at each probe.

    在本机编码冻结语料，报告各题的成对变化。
    """
    days = tuple(timeline(cases, profile))
    baseline = play_source(cases, profile, name, revision=revision, evaluator=evaluator, days=days)
    if baseline["status"] != "complete":
        raise ValueError(f"Source baseline incomplete: {baseline['reason']}")
    scopes = {scene: [] for scene, *_ in SCENES.values()}
    sources: list[Source] = []
    targets: list[_Target] = []

    def ask(questions: tuple[TimedProbe, ...]) -> None:
        targets.extend(_Target(issue, variant, len(sources)) for issue in questions for variant in probe_variants(issue))

    for day in days:
        ask(day.after)
        for source in day.sources:
            if source.session_id in scopes:
                scopes[source.session_id].append(len(sources))
            sources.append(source)
        ask(day.before)
    if [target.key for target in targets] != [row["id"] for row in baseline["probes"]]:
        raise ValueError("Source and vector probe order differs")

    embedder = OllamaEmbeddings()
    identity = {**embedder.identity(), "rows": len(sources), "corpus_sha256": baseline["corpus_sha256"]}
    documents = document_vectors(cache, identity, sources, embedder,
                                 lambda done, total: progress({"stage": "encoding", "done": done, "total": total}))
    progress({"stage": "scoring", "probes": len(targets)})
    pending = [target for target in targets if target.issue.probe.kind != "impression"]
    queries = {}
    for start in range(0, len(pending), BATCH_SIZE):
        batch = pending[start:start + BATCH_SIZE]
        texts = [raw_query(t.issue, t.variant).text for t in batch]
        vectors = normalized(embedder.embed(texts, query=True), len(texts))
        queries.update((target.key, vector) for target, vector in zip(batch, vectors))

    counts: dict[str, Counter] = defaultdict(Counter)
    changes: dict[str, list[str]] = {"vector_only": [], "bm25_only": []}
    privacy = []
    rows = []
    for target, row in zip(targets, baseline["probes"]):
        old = row["results"]["source"]
        issue = target.issue
        query = raw_query(issue, target.variant)
        scene = SCENES[issue.probe.scene][0]
        indices = scopes[scene]
        eligible = bisect_left(indices, target.cutoff)
        if eligible != old["eligible_sources"] or query.budget != row["char_budget"]:
            raise ValueError(f"Source and vector search bounds differ at {target.key}")
        ranked = [] if target.key not in queries else _rank(documents, sources, indices, eligible, queries[target.key], query.k)
        new = score_raw(issue, render_raw(ranked, query.budget, eligible), RECALL_K)
        results = {"bm25": old, "vector": new}
        rows.append({**row, "results": results})
        for arm, result in results.items():
            if "privacy_leak" in result["reasons"]:
                privacy.append({"probe": target.key, "arm": arm, "diagnostic": row["diagnostic"]})
        if row["diagnostic"]:
            continue
        for group in ("all", f"difficulty:{row['difficulty']}", f"kind:{row['kind']}", f"theme:{row['theme']}"):
            counts[group].update(f"{arm}_{result['status']}" for arm, result in results.items())
        if old["status"] == "pass" and new["status"] == "fail":
            changes["bm25_only"].append(target.key)
        elif old["status"] == "fail" and new["status"] == "pass":
            changes["vector_only"].append(target.key)

    return {**baseline, "mode": "vector", "model": identity, "numpy": np.__version__, "probes": rows,
            "score": {"expected_probes": baseline["score"]["expected_probes"],
                      "applicable": baseline["score"]["graded_probes"], "counts": dict(counts),
                      "changed": changes, "privacy_violations": privacy,
                      "context_errors": summarize_context_errors(rows)}}
