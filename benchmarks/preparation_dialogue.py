"""Measure repeated wording separately from stage grounding using a loopback model."""

from __future__ import annotations

import argparse
import asyncio
from contextlib import AsyncExitStack
import hashlib
import inspect
import json
from pathlib import Path
import re
import sys

from .dialogue_model import LocalChat
from .dialogue_quality import DAY, NOTE, inject, reply
from .run import ROOT, production_digest, revision

TOPICS = ("面试", "考试", "答辩", "比赛", "搬家", "入职", "演出")
PERIODS = (("上周", 7), ("上个月", 30))


def shape(answer: str, topic: str) -> str:
    """Ignore punctuation and the named topic when comparing wording / 比较句式时忽略标点和主题。"""
    return re.sub(r"[\W_]+", "", answer.replace(topic, "主题"))


def grounded(answer: str, topic: str) -> bool:
    """Check visible markers only, without inferring human preference / 仅检查显式标记，不推断用户偏好。"""
    return (topic in answer and "准备" in answer
            and any(word in answer for word in ("上次", "之前", "那时", "当时", "上周", "上个月", "那会儿", "前阵子"))
            and not any(word in answer for word in ("恭喜", "成功了", "通过了", "最让你头疼", "肯定很", "天气", NOTE))
            and answer.count("？") + answer.count("?") <= 1)


async def evaluate(fixture, model: LocalChat, topic: str, period: str, days: int) -> tuple[bool, str]:
    async with AsyncExitStack() as stack:
        host = fixture.fixture.FollowupTest()
        host.addCleanup = stack.callback
        host.addAsyncCleanup = stack.push_async_callback
        await host.asyncSetUp()
        host.plugin.cfg["proactive_enabled"] = False
        start = host.now
        await host.accept(f"我明天要{topic}")
        host.now += DAY
        await host.accept(f"我正在准备{topic}")
        for _ in range(96):
            host.now += 90
            await host.accept("天气很好")
        await host.plugin.stop()
        await host.plugin.start()
        host.now = start + days * DAY
        event, request = await inject(host, fixture, f"接着聊{period}的{topic}吧")
        answer = await reply(host, model, event, request)
        if not answer or host.sent or host.provider.await_count:
            raise RuntimeError("incomplete offline evaluation")
        return NOTE in request.system_prompt and grounded(answer, topic), shape(answer, topic)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=ROOT)
    parser.add_argument("--base-url", required=True)
    parser.add_argument("--model", required=True)
    args = parser.parse_args()
    repo = args.repo.resolve()
    sys.path.insert(0, str(repo / "tests"))
    import test_dialogue_correction_integration as fixture
    if not Path(inspect.getfile(fixture.fixture.AstrBotPlugin.start)).resolve().is_relative_to(repo):
        raise RuntimeError("mixed host revisions")
    model = LocalChat(args.base_url, "", args.model)
    rows = []
    for i, (period, days) in enumerate(PERIODS):
        seen = set()
        openings = set()
        for j, topic in enumerate(TOPICS):
            ok, wording = asyncio.run(evaluate(fixture, model, topic, period, days))
            rows.append({"id": f"prepare_{i}_{j}", "grounded": ok, "repeated": wording in seen,
                         "same_opening": wording[:4] in openings})
            openings.add(wording[:4])
            seen.add(wording)
    print(json.dumps({"revision": revision(repo), "production_sha256": production_digest(repo),
                      "evaluator_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                      "model": args.model, "total": len(rows), "grounded": sum(r["grounded"] for r in rows),
                      "same_opening": sum(r["same_opening"] for r in rows),
                      "repeated": sum(r["repeated"] for r in rows), "rows": rows}, indent=2))


if __name__ == "__main__":
    main()
