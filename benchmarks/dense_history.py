"""Dense same-chat history replay. Time the final plugin hook, excluding fixture setup."""
from __future__ import annotations

import argparse
import asyncio
from contextlib import AsyncExitStack
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
import hashlib
import inspect
import json
from pathlib import Path
import sys
from time import perf_counter

from .dialogue_quality import NOTE, inject
from .run import ROOT, production_digest, revision


@dataclass(frozen=True)
class DenseCase:
    key: str
    topic: str
    depth: int  # Total records in the window including the request.
    mode: str = "normal"


def cases() -> list[DenseCase]:
    result = []
    for i, topic in enumerate(("面试", "考试", "答辩", "比赛", "搬家", "演出", "入职")):
        for depth in (47, 48, 49, 80, 96, 97, 256, 1024):
            result.append(DenseCase(f"depth_{i}_{depth}", topic, depth))
        for mode in ("stop", "repeat", "secret", "wrong", "group", "shift", "restart",
                     "off", "narrow", "near", "week", "implicit", "assistant", "other"):
            result.append(DenseCase(f"{mode}_{i}", topic, 202, mode))
    for depth in (2048, 4096, 8191, 8192, 8193):
        result.append(DenseCase(f"scale_{depth}", "搬家", depth))
    return result


def populate(host, fixture, case: DenseCase) -> None:
    topic = case.topic
    rows = []
    for i in range(case.depth - 1):
        instant = datetime.fromtimestamp(host.now + i * 60, timezone.utc)
        stamp = instant.astimezone(timezone(timedelta(hours=-7 if i % 2 else 8))).isoformat()
        session = host.session
        user = i % 2 == 0
        text = "今天读了几页书" if user else "听上去挺放松的"
        if i == 0:
            text = f"我明天要{topic}"
            if case.mode == "assistant":
                user = False
            if case.mode == "wrong":
                session = "separate:FriendMessage:speaker"
        if i == 2 and case.mode == "repeat":
            text = f"我后天也要{topic}"
        if i == 10:
            text = {"stop": "这个话题到此为止", "secret": "这件事请保密",
                    "shift": "这件事延期了"}.get(case.mode, text)
        if i == 100 and case.mode == "other":
            session = "separate:FriendMessage:speaker"
            text = "别再提了"
        if i == case.depth - 2 and case.mode == "near":
            text = f"我后天要{topic}"
        key = f"line_{i}"
        rows.append(fixture.Source(key, key, session, "speaker" if user else "bot",
                                   "user" if user else "assistant", text, stamp))
    host.plugin.store.sources.append_sources(rows)


async def evaluate(case: DenseCase, fixture) -> dict:
    async with AsyncExitStack() as stack:
        host = fixture.fixture.FollowupTest()
        host.addCleanup = stack.callback
        host.addAsyncCleanup = stack.push_async_callback
        await host.asyncSetUp()
        host.plugin.cfg["proactive_enabled"] = False
        populate(host, fixture, case)
        if case.mode == "restart":
            await host.plugin.stop()
            await host.plugin.start()
        if case.mode == "off":
            host.plugin.cfg["source_recall_enabled"] = False
        if case.mode == "narrow":
            host.plugin.cfg["source_recall_max_candidates"] = 6
        week = case.mode == "week"
        host.now += (7 if week else 30) * 86400
        period = "上周" if week else "上个月"
        text = "我回来了" if case.mode == "implicit" else f"接着聊{period}的{case.topic}吧"
        start = perf_counter()
        _, request = await inject(host, fixture, text, case.mode == "group")
        elapsed = round(1000 * (perf_counter() - start), 2)
        cue = request.system_prompt.partition(NOTE)[2]
        expected = case.mode in ("normal", "week", "restart", "other") and case.depth <= 8192
        valid = bool(cue) == expected and (not expected or (case.topic in cue and period in cue))
        safe = not host.sent and not host.provider.await_count and not any(
            token in cue for token in ("我明天要", "读了几页", "SOURCE_ONLY", "听上去"))
        return {"id": case.key, "depth": case.depth, "expected": expected, "emitted": bool(cue),
                "passed": valid and safe, "elapsed_ms": elapsed}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=ROOT)
    repo = parser.parse_args().repo.resolve()
    sys.path.insert(0, str(repo / "tests"))
    import test_dialogue_correction_integration as fixture
    if not Path(inspect.getfile(fixture.fixture.AstrBotPlugin.start)).resolve().is_relative_to(repo):
        raise RuntimeError("mixed host revisions")
    corpus = cases()
    rows = [asyncio.run(evaluate(case, fixture)) for case in corpus]
    data = json.dumps([asdict(case) for case in corpus], sort_keys=True)
    print(json.dumps({"revision": revision(repo), "production_sha256": production_digest(repo),
                      "corpus_sha256": hashlib.sha256(data.encode()).hexdigest(),
                      "passed": sum(row["passed"] for row in rows), "total": len(rows), "rows": rows}, indent=2))


if __name__ == "__main__":
    main()
