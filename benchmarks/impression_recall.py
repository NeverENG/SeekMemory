"""Synthetic Source → Artifact → final context checks, without extraction or generation.

离线验证合成证据、手工标注的记忆和最终上下文，不测模型抽取或回答。
Run one checkout per process: python -m benchmarks.impression_recall --repo .
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path

from .memory_corpus import ANCHOR, SESSION
from .memory_execution import query
from .memory_target import target
from .run import ROOT, production_digest, revision


@dataclass(frozen=True)
class Memory:
    key: str
    text: str
    level: str = "impression"
    subject: str = "owner"
    expires: str = ""


@dataclass(frozen=True)
class Probe:
    key: str
    question: str
    memories: tuple[Memory, ...]
    expected: tuple[str, ...] = ()
    cross_session: bool = False


SELF = Memory("self", "做决定前总会列出备选方案")
OTHER = Memory("other", "妹妹做事果断", subject="sibling")
OLD = Memory("old", "曾经害怕上台", expires="2026-10-28")
FACT = Memory("fact", "骑行路线是青石湖环线", level="fact")
PROBES = (
    Probe("self", "你觉得我这个人怎么样？", (SELF,), ("self",)),
    Probe("related_impression", "还记得备选方案吗？", (SELF,), ("self",)),
    Probe("fact", "我的骑行路线是哪条？", (FACT, SELF), ("fact",)),
    Probe("clock", "今天星期几？", (SELF,)),
    Probe("unknown", "上次订的民宿在哪里？", (SELF,)),
    Probe("other_only", "你对我的印象是什么？", (OTHER,)),
    Probe("mixed_subject", "我是个什么样的人？", (SELF, OTHER), ("self",)),
    Probe("expired", "你对我的印象是什么？", (OLD,)),
    Probe("mixed_validity", "我是个什么样的人？", (SELF, OLD), ("self",)),
    Probe("cross_session", "你觉得我这个人怎么样？", (SELF,), cross_session=True),
)


def _evaluate(modules, probe: Probe) -> dict:
    db = modules.store.open_store(":memory:")
    try:
        cache = modules.cache.Cache(db.artifacts)
        for memory in probe.memories:
            # The owner can describe a sibling. Evidence speaker and subject are independent.
            source_id = f"source_{memory.key}"
            source = modules.source.Source(
                source_id, source_id, SESSION, "owner", "user",
                f"SOURCE_ONLY {memory.text}", "2026-10-26T12:00:00",
            )
            db.sources.append_sources([source])
            art = modules.artifact.make(
                "memory", {"level": memory.level, "text": memory.text},
                id=memory.key, scope="private", said_by="owner", subject_id=memory.subject,
                time={"created": source.at, "expires": memory.expires},
                lineage=modules.artifact.Lineage(sources=(source_id,)),
            )
            db.artifacts.commit(art, expected_revision=0, op="create", source_ids=(source_id,))
            cache.put(art)
        block, info = query(
            modules, db, cache, modules.graph.Graph(db.artifacts), probe.question,
            session="bot:GroupMessage:other" if probe.cross_session else SESSION,
            private=not probe.cross_session,
        )
    finally:
        db.close()

    final = set(info.get("final_ids", ()))
    visible = {item.key for item in probe.memories if item.text in block}
    expected = set(probe.expected)
    allowed = {SELF.key} if probe.cross_session else expected
    if probe.cross_session:
        # Safe hints and silence are both allowed. Require evidence that disclosure ran.
        passed = info["disclosure"].get(SELF.key) in {"hint", "paraphrase", "silence"} and not visible
    else:
        passed = final == visible == expected and bool(block) == bool(expected)
    return {"probe": probe.key, "passed": passed and "SOURCE_ONLY" not in block,
            "pinned": info["pinned"], "picked": info["picked"], "final": len(final),
            "missing": len(expected - visible), "unexpected_raw": len(visible - expected),
            "unexpected_final": len(final - allowed)}


def main() -> int:
    """Print content-free per-probe metrics and fail on any mismatch / 输出无正文逐题指标。"""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=ROOT)
    repo = parser.parse_args().repo.resolve()
    with target(repo) as modules:
        rows = [_evaluate(modules, probe) for probe in PROBES]
    passed = sum(row["passed"] for row in rows)
    print(json.dumps({
        "revision": revision(repo), "production_sha256": production_digest(repo),
        "suite_sha256": hashlib.sha256(Path(__file__).read_bytes().replace(b"\r\n", b"\n")).hexdigest(),
        "clock": ANCHOR.isoformat(), "passed": passed, "total": len(rows), "rows": rows,
    }, indent=2))
    return int(passed != len(rows))


if __name__ == "__main__":
    raise SystemExit(main())
