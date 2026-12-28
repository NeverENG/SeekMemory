"""Measure private cross-vocabulary continuity with the frozen host-level stage evaluator."""

from __future__ import annotations

import argparse
import asyncio
from dataclasses import asdict
import hashlib
import inspect
import json
from pathlib import Path
import sys

from .life_progress import Case, evaluate
from .run import ROOT, production_digest, revision


_SERIES = (
    ("求职", ("我最近在找工作", "我已经投了简历", "我收到了面试邀请", "我还在等面试结果",
            "我拿到了offer", "我还在考虑这个offer"),
     ("投简历", "收到面试邀请", "等面试结果", "拿到 offer", "考虑 offer"), "我已经入职了"),
    ("搬家", ("我最近在准备搬家", "我已经找好了房子", "我在打包行李", "我搬进新家了", "我还在整理新家"),
     ("找到房子", "打包行李", "搬进新家", "整理新家"), "我决定退租了"),
    ("和朋友", ("我和朋友吵架了", "我和朋友道歉了", "我还在等朋友回复", "我和朋友和好了"),
     ("向朋友道歉", "等朋友回复", "和朋友和好"), "我们已经绝交了"),
)
_LABELS = tuple(label for _, _, labels, _ in _SERIES for label in labels)


def cases() -> list[Case]:
    result = []
    chatter = ("早安", "去了公园", "顺路买了杯咖啡", "回家看了书") * 16
    for i, (topic, lines, labels, closure) in enumerate(_SERIES):
        for j, label in enumerate(labels, 1):
            path = lines[:j + 1]
            prefix, last = path[:-1], path[-1]
            key = f"{i}_{j}"
            result.extend((
                Case("week_" + key, topic, path, label, monthly=False),
                Case("restart_" + key, topic, path, label, restart=True),
                Case("dense_" + key, topic, (*prefix, *chatter, last), label),
                Case("group_" + key, topic, path, group=True),
            ))
            for name, invalid in (
                ("quoted", (*prefix, f"他说“{last}”")),
                ("other", (*prefix, "我同事" + last[1:])),
                ("question", (*prefix, last + "吗？")),
                ("conditional", (*prefix, "如果" + last)),
                ("stop", (*prefix, "这事请保密", last)),
                ("repeat", (*path, last)),
                ("closure", (*path, closure)),
                ("reverse", (*path, lines[j - 1])),
                ("no_anchor", path[1:]),
                ("postpone", (*path, "推迟了", *chatter)),
            ):
                result.append(Case(name + "_" + key, topic, invalid))
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=ROOT)
    repo = parser.parse_args().repo.resolve()
    sys.path.insert(0, str(repo / "tests"))
    import test_dialogue_correction_integration as fixture
    if not Path(inspect.getfile(fixture.fixture.AstrBotPlugin.start)).resolve().is_relative_to(repo):
        raise RuntimeError("mixed host revisions")
    corpus = cases()
    digest = hashlib.sha256(json.dumps([asdict(c) for c in corpus], sort_keys=True).encode()).hexdigest()
    rows = [asyncio.run(evaluate(c, fixture, labels=_LABELS)) for c in corpus]
    evaluator = Path(__file__).read_bytes() + Path(inspect.getfile(evaluate)).read_bytes()
    print(json.dumps({"revision": revision(repo), "production_sha256": production_digest(repo),
                      "corpus_sha256": digest, "evaluator_sha256": hashlib.sha256(evaluator).hexdigest(),
                      "total": len(rows), "passed": sum(r["passed"] for r in rows), "rows": rows}, indent=2))


if __name__ == "__main__":
    main()
