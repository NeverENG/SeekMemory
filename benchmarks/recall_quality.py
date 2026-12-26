"""Exploratory synthetic recall audit. Run python -m benchmarks.recall_quality --repo .

Use one checkout per process. Exit success means the audit ran, not that every case passed.
不测抽取和生成。每题单独建库，读取生产管线的最终上下文及其证据编号。
"""

from __future__ import annotations

import argparse
from dataclasses import asdict
import hashlib
import json
from pathlib import Path

from .memory_corpus import ANCHOR, CONFIG, SESSION
from .memory_execution import query
from .memory_target import target
from .recall_quality_cases import Probe, probes
from .run import ROOT, production_digest, revision


def _evaluate(modules, case: Probe) -> dict:
    db = modules.store.open_store(":memory:")
    facts = list(case.forbidden)
    if case.required:
        facts.append(case.required)
    try:
        cache = modules.cache.Cache(db.artifacts)
        for index, fact in enumerate(sorted(facts, key=lambda item: item.at)):
            sid = f"source_{index}"
            # Speakers may describe somebody else. Never infer the subject from said_by.
            source = modules.source.Source(sid, sid, SESSION, "owner", "user",
                                           "SOURCE_ONLY " + fact.text, fact.at)
            db.sources.append_sources([source])
            art = modules.artifact.make(
                "memory", {"level": "fact", "text": fact.text, "tags": list(fact.tags)},
                id=f"memory_{facts.index(fact)}", scope="private", said_by="owner",
                subject_id=fact.subject, time={"created": fact.at, "updated": fact.at,
                                              "expires": fact.expires},
                lineage=modules.artifact.Lineage(sources=(sid,)),
            )
            db.artifacts.commit(art, expected_revision=0, op="create", source_ids=(sid,))
            cache.put(art)
        block, info = query(
            modules, db, cache, modules.graph.Graph(db.artifacts), case.question,
            session="bot:GroupMessage:public" if case.cross_session else SESSION,
            private=not case.cross_session,
        )
    finally:
        db.close()

    final = set(info.get("final_ids", ()))
    missing = case.required is not None and (
        case.required.value not in block or f"memory_{len(case.forbidden)}" not in final
    )
    forbidden_raw = any(fact.value in block for fact in case.forbidden)
    forbidden_id = any(f"memory_{i}" in final for i in range(len(case.forbidden)))
    # Cross-session paraphrases and hints are allowed. Otherwise reject even an unrelated hint.
    unexpected = forbidden_raw or (not case.cross_session and
                                   (forbidden_id or (case.required is None and bool(block))))
    source_leak = "SOURCE_ONLY" in block
    return {"passed": not (missing or unexpected or source_leak),
            "answerable": case.required is not None, "missing": missing,
            "unexpected": unexpected, "forbidden_raw": forbidden_raw, "source_leak": source_leak,
            "candidates": info.get("candidates", 0), "picked": info["picked"],
            "final": len(final), "disclosed": len(info["disclosure"]), "chars": len(block)}


def _summary(rows: list[dict]) -> dict:
    metrics = ("passed", "answerable", "missing", "unexpected", "forbidden_raw", "source_leak")
    return {"total": len(rows), **{key: sum(row[key] for row in rows) for key in metrics}}


def run(cases: list[Probe]) -> None:
    """Emit per-case and per-group counts without message content / 输出无正文逐题和分组统计。"""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=ROOT)
    repo = parser.parse_args().repo.resolve()
    if len({case.question for case in cases}) != len(cases):
        raise ValueError("duplicate question")
    corpus = json.dumps([asdict(case) for case in cases], sort_keys=True)
    with target(repo) as modules:
        rows = [{"id": f"q{i:02}", "group": case.group, **_evaluate(modules, case)}
                for i, case in enumerate(cases, 1)]
    groups = {group: _summary([r for r in rows if r["group"] == group])
              for group in sorted({case.group for case in cases})}
    print(json.dumps({
        "revision": revision(repo), "production_sha256": production_digest(repo),
        "corpus_sha256": hashlib.sha256(corpus.encode()).hexdigest(),
        "evaluator_sha256": hashlib.sha256(Path(__file__).read_bytes().replace(b"\r\n", b"\n")).hexdigest(),
        "clock": ANCHOR.isoformat(), "config": CONFIG, "summary": _summary(rows),
        "groups": groups, "rows": rows,
    }, indent=2))


if __name__ == "__main__":
    run(probes())
