"""Multi-day evidence patterns, measured through the owner report and real SQLite."""
from __future__ import annotations

import argparse
import asyncio
from contextlib import AsyncExitStack
from dataclasses import asdict, dataclass
from datetime import date
import hashlib
import inspect
import json
from pathlib import Path
import sys

from .run import ROOT, production_digest, revision


@dataclass(frozen=True)
class Case:
    name: str
    statements: tuple[str, ...]
    kind: str = "preference"
    marker: str = ""
    days: tuple[int, ...] = ()
    hidden: int | None = None
    count: int = 1


def cases() -> list[Case]:
    examples = []
    for i, (verb, a, b, c) in enumerate((
        ("喝", "红茶", "拿铁", "果汁"), ("吃", "米饭", "馄饨", "面条"),
        ("看", "电影", "话剧", "动画"), ("听", "爵士", "民谣", "摇滚"),
        ("玩", "桌游", "围棋", "网游"), ("读", "诗集", "小说", "散文"),
    )):
        yes, other = (f"我喜欢{verb}{v}" for v in (a, b))
        no, reject = (f"我不喜欢{verb}{v}" for v in (a, b))
        again = f"我重新喜欢{verb}{a}了"
        weak = f"我不太喜欢{verb}{a}"
        favorite, alternate = (f"我最喜欢{verb}{v}" for v in (a, b))
        change = f"我现在改{verb}{c}"
        examples.extend([
            Case(f"return_{i}", (yes, no, again), marker="回到"),
            Case(f"attenuated_{i}", (yes, weak, yes), marker="回到"),
            Case(f"repeat_{i}", (no, yes, no, yes, no, yes), marker="反复"),
            Case(f"favorite_{i}", (favorite, alternate, favorite), marker="回到"),
            Case(f"reordered_{i}", (no, yes, again), days=(3, 1, 6), marker="回到"),
            Case(f"tie_{i}", (yes, yes, no), days=(1, 3, 3), marker="同一天"),
            Case(f"parallel_{i}", (yes, other, change), count=0),
            Case(f"distinct_{i}", (yes, other, no, reject), count=2),
            Case(f"same_day_{i}", (yes, no, again), days=(2, 2, 2), count=0),
            Case(f"hidden_{i}", (yes, no, again), hidden=1, count=0),
            Case(f"stable_{i}", (yes, yes, yes), count=0),
            Case(f"single_{i}", (yes, other, no), count=1),
        ])
    for i, (a, b) in enumerate((("我叫林海", "我叫江川"), ("我的职业是教师", "我的职业是医生"),
                                ("我的生日是3月5日", "我的生日是5月8日"))):
        examples.extend([
            Case(f"field_return_{i}", (a, b, a), "conflict", "回到"),
            Case(f"field_tie_{i}", (a, b, a), "conflict", "同一天", (1, 3, 3)),
            Case(f"field_repeat_{i}", (a, b, a, b), "conflict", "反复"),
            Case(f"field_stable_{i}", (a, b, b), "conflict", "多日一致"),
        ])
    return examples


async def evaluate(case: Case, fixture, repo: Path) -> bool:
    async with AsyncExitStack() as stack:
        host = fixture.LifecycleTest()
        host.addCleanup = stack.callback
        host.addAsyncCleanup = stack.push_async_callback
        await host.asyncSetUp()
        days = case.days or tuple(range(1, len(case.statements) + 1))
        for index, (text, day) in enumerate(zip(case.statements, days)):
            host.add(f"raw_{index}", text, day, scope="shadow" if index == case.hidden else "private")
        read = host.manager.memory_lifecycle
        if not Path(inspect.getfile(read)).resolve().is_relative_to(repo):
            raise RuntimeError("mixed service revisions")
        ledger, version = list(host.db.ledger.entries()), host.plugin.cache.version
        report = read(host.services.access_service, today=date(2025, 12, 31))
        if (not report or not host.db.ledger.verify() or host.sent or host.provider.await_count
                or ledger != list(host.db.ledger.entries()) or version != host.plugin.cache.version
                or report["checked"] != len(days) - int(case.hidden is not None)
                or any(t in str(report) for t in (*case.statements, "raw_", "speaker", "FriendMessage"))):
            return False
        rows = report["issues"]
        if len(rows) != case.count or report[case.kind] != case.count:
            return False
        for row in rows:
            dates = [p["date"] for p in row["timeline"]]
            if (case.marker not in row["reason"] or not row["advice"]
                    or not 2 <= len(dates) <= 4 or dates != sorted(dates)):
                return False
        return True


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=ROOT)
    repo = parser.parse_args().repo.resolve()
    sys.path.insert(0, str(repo / "tests"))
    import test_memory_lifecycle_integration as fixture
    samples = cases()
    rows = [{"id": c.name, "passed": asyncio.run(evaluate(c, fixture, repo))} for c in samples]
    corpus = json.dumps([asdict(c) for c in samples], sort_keys=True)
    print(json.dumps({"revision": revision(repo), "production_sha256": production_digest(repo),
                      "corpus_sha256": hashlib.sha256(corpus.encode()).hexdigest(),
                      "evaluator_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                      "total": len(rows), "passed": sum(r["passed"] for r in rows), "rows": rows}, indent=2))


if __name__ == "__main__":
    main()
