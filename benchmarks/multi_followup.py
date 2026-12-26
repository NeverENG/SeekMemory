"""Replay multi-turn schedules against the production plugin with a fake transport."""

from __future__ import annotations

import argparse
import asyncio
from contextlib import AsyncExitStack
from dataclasses import asdict, dataclass
import hashlib
import inspect
import json
from pathlib import Path
import sys

from .run import ROOT, production_digest, revision


@dataclass(frozen=True)
class Case:
    name: str
    inputs: tuple[str, ...]
    expected: tuple[str, ...]
    restart: bool = False


A = "1小时后提醒我面试"
B = "3小时后提醒我考试"
C = "5小时后提醒我开会"
CASES = (
    Case("two", (A, B), ("面试", "考试")),
    Case("reverse", (B, A), ("面试", "考试")),
    Case("three", (A, C, B), ("面试", "考试", "开会"), True),
    Case("chat", (A, "我回来了"), ("面试",)),
    Case("chat_restart", (A, B, "谢谢你"), ("面试", "考试"), True),
    Case("cancel_first", (A, B, "取消面试提醒"), ("考试",)),
    Case("cancel_second", (A, B, "取消考试提醒"), ("面试",), True),
    Case("cancel_middle", (A, B, C, "取消考试提醒"), ("面试", "开会")),
    Case("complete", (A, B, "面试已经结束了"), ("考试",)),
    Case("incomplete", (A, B, "面试还没结束"), ("面试", "考试")),
    Case("unrelated", (A, B, "我已经吃完了"), ("面试", "考试")),
    Case("water", (A, "3小时后提醒我喝水", "我喝完水了"), ("面试",)),
    Case("same_topic", (A, B, "5小时后提醒我面试"), ("考试", "面试"), True),
    Case("repeat", (A, A), ("面试",)),
    Case("stop", (A, B, "取消提醒"), ()),
    Case("stop_all", (C, A, B, "取消全部提醒"), (), True),
    Case("stop_then_new", (A, B, "取消提醒", C), ("开会",)),
    Case("single", (A,), ("面试",), True),
)


async def evaluate(case: Case, fixture: type) -> dict:
    async with AsyncExitStack() as stack:
        host = fixture()
        host.addCleanup = stack.callback
        host.addAsyncCleanup = stack.push_async_callback
        await host.asyncSetUp()
        for text in case.inputs:
            host.now += 10
            await host.accept(text)
        if case.restart:
            await host.plugin.stop()
            await host.plugin.start()
            host.plugin.actions.message_factory = str
        counts = []
        for seconds in (3000, 600, 7200, 7200, 7200):
            host.now += seconds
            await host.plugin.services.runtime_worker.tick(now=host.now)
            counts.append(len(host.sent))
        # Check each deadline independently, including the final duplicate-delivery tick.
        due = {"面试": 5 if case.name == "same_topic" else 1, "考试": 3, "开会": 5}
        expected_counts = [sum(due[topic] <= hour for topic in case.expected) for hour in (0, 1, 3, 5, 7)]
        valid = (counts == expected_counts
                 and not host.provider.await_count and all(
                     session == host.session and topic in message
                     for (session, message), topic in zip(host.sent, case.expected)))
        return {"id": case.name, "passed": valid, "counts": counts,
                "provider_calls": host.provider.await_count}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=ROOT)
    repo = parser.parse_args().repo.resolve()
    sys.path.insert(0, str(repo / "tests"))
    from test_proactive_followup_integration import FollowupTest, AstrBotPlugin
    if not Path(inspect.getfile(AstrBotPlugin.start)).resolve().is_relative_to(repo):
        raise RuntimeError("mixed host revisions")
    rows = [asyncio.run(evaluate(case, FollowupTest)) for case in CASES]
    cases = json.dumps([asdict(c) for c in CASES], sort_keys=True)
    print(json.dumps({"revision": revision(repo), "production_sha256": production_digest(repo),
                      "corpus_sha256": hashlib.sha256(cases.encode()).hexdigest(),
                      "total": len(rows), "passed": sum(row["passed"] for row in rows),
                      "rows": rows}, indent=2))


if __name__ == "__main__":
    main()
