"""Cross 20 distinct job questions with 12 evidence sets, not 240 independent questions.

每道题同时核对有答案与无答案的情况，统计最终候选和披露，不调用模型。
"""
from __future__ import annotations

import argparse
from dataclasses import asdict
import hashlib
import json
from pathlib import Path

from .memory_target import target
from .recall_quality import _evaluate, _summary
from .recall_quality_cases import Fact, Probe, PAST
from .run import ROOT

CURRENT = (
    "你还记得我现在做啥工作吗？", "咱靠什么吃饭？", "我的主业是啥呀？", "我这会儿的职业是啥？",
    "你知道我是做哪行的吗？", "我的本职工作是什么来着？", "我靠啥挣钱呢？", "我是干啥的呀？",
    "还记得我目前的工种吗？", "我现在的岗位叫啥？", "我现在是从事什么行业的？",
    "我具体是做什么工作的？", "我如今靠啥赚钱？", "我平时是做什么的？", "我的职位是啥来着？",
)
FORMER = (
    "你知道我以前的工种吗？", "我之前的主业是什么？", "我原来的工作是什么来着？",
    "你记得我曾经做什么工作吗？", "我以前是干什么的呀？",
)


def cases() -> list[Probe]:
    current = Fact("我的职业是调音师", "调音师")
    past = Fact("我以前是理发师", "理发师", at=PAST)
    friend = Fact("我的职业是烘焙师", "烘焙师", subject="friend", tags=("职业", "主业", "工种", "岗位", "工作", "赚钱"))
    expired = Fact("我是一名打字员", "打字员", expires="2025-01-01T00:00:00", at="2024-10-30T09:30:00")
    negated = Fact("我不是厨师", "厨师")
    intended = Fact("我打算成为画家", "画家")
    rows = []
    for questions, required, other in ((CURRENT, current, past), (FORMER, past, current)):
        distractors = {"subject": friend, "period": other, "negative": negated,
                       "intention": intended, "expired": expired}
        groups = {name: (fact,) for name, fact in distractors.items()}
        groups["combined"] = tuple(distractors.values())
        for question in questions:
            for name, negatives in groups.items():
                for expected in (None, required):
                    rows.append(Probe(name, question, expected, negatives))
    return rows


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=ROOT)
    probes = cases()
    corpus = json.dumps([asdict(p) for p in probes], sort_keys=True)
    with target(parser.parse_args().repo.resolve()) as modules:
        rows = [{"id": i, "group": p.group, **_evaluate(modules, p)} for i, p in enumerate(probes)]
    print(json.dumps({"questions": len({p.question for p in probes}),
                      "corpus_sha256": hashlib.sha256(corpus.encode()).hexdigest(),
                      "summary": _summary(rows), "failures": [r for r in rows if not r["passed"]]}))


if __name__ == "__main__":
    main()
