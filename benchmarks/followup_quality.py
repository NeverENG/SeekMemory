"""Exercise real private follow-up scheduling and fixed copy with an offline SDK."""
from __future__ import annotations

import argparse
import asyncio
from contextlib import AsyncExitStack
from dataclasses import asdict, dataclass
import hashlib
import inspect
import json
from pathlib import Path
import re
import sys

from .run import ROOT, production_digest, revision


@dataclass(frozen=True)
class Probe:
    name: str
    request: str
    topic: str = ""
    seconds: int = 3600
    question: bool = False
    later: str = ""
    restart: bool = False


ASK = "1小时后问问我面试怎么样"
CASES = (
    Probe("short", "十分钟后提醒我喝水", "喝水", 1800),
    Probe("half", "三十分钟后提醒我带钥匙", "钥匙", 1800),
    Probe("double", "两个小时后提醒我去取快递", "快递", 7200, restart=True),
    Probe("later", "一个小时后再问问我考试怎么样", "考试", question=True),
    Probe("care", "三小时后关心一下我的答辩", "答辩", 10800, True),
    Probe("day", "一天后问一下我的比赛情况", "比赛", 86400, True),
    Probe("twelve", "十二小时后提醒我交作业", "作业", 43200),
    Probe("meeting", "四十五分钟后提醒我开会", "开会", 2700),
    Probe("sensitive", "一小时后问问我复诊的情况", "masked", question=True, restart=True),
    Probe("legacy", ASK, "面试", question=True),
    Probe("private", "1小时后提醒我复诊", "masked"),
    Probe("busy", ASK, later="先别提面试了"),
    Probe("change", ASK, later="面试改期了"),
    Probe("done", ASK, later="面试通过了"),
    Probe("withdraw", ASK, later="这件事别再问了"),
    Probe("quiet", ASK, later="暂时不要打扰我", restart=True),
    Probe("privacy", ASK, later="面试的事要保密"),
    Probe("negated", ASK, "面试", question=True, later="面试没有改期"),
    Probe("uncertain", ASK, "面试", question=True, later="如果面试改期了怎么办？"),
    Probe("other", ASK, "面试", question=True, later="考试已经结束了"),
    Probe("decline", "不要在一小时后提醒我喝水"),
    Probe("over_limit", "八天后问问我考试", seconds=8 * 86400),
    Probe("multi_clause", "一小时后提醒我带钥匙，再说点什么"),
    Probe("third_party", "一小时后提醒小李喝水"),
)


async def evaluate(probe: Probe, fixture: type) -> dict:
    async with AsyncExitStack() as stack:
        host = fixture()
        host.addCleanup = stack.callback
        host.addAsyncCleanup = stack.push_async_callback
        await host.asyncSetUp()
        await host.accept(probe.request)
        deadline = host.now + probe.seconds
        if probe.later:
            host.now += 20
            await host.accept(probe.later)
        if probe.restart:
            await host.plugin.stop()
            await host.plugin.start()
            host.plugin.actions.message_factory = str
        state = host.plugin.store.runtime_state.get(host.session)
        deadlines = list(state.get("followup_due", {}).values())
        expected = bool(probe.topic)
        scheduled = deadlines == ([deadline] if expected else [])
        counts = []
        for moment in (deadline - 1, deadline, deadline + 3601):
            host.now = moment
            await host.plugin.services.runtime_worker.tick(now=moment)
            counts.append(len(host.sent))
        timing = counts == ([0, 1, 1] if expected else [0, 0, 0])
        valid = not host.provider.await_count and all(
            sid == host.session and 0 < len(message) <= 46
            and (probe.topic == "masked" or probe.topic in message)
            and probe.request not in message and "复诊" not in message
            and not re.search(r"恭喜|遗憾|怎么还没|必须|立刻|赶紧|肯定", message)
            and len(re.findall(r"[？?]", message)) == int(probe.question)
            for sid, message in host.sent)
        return {"id": probe.name, "expected": expected, "passed": valid and timing and scheduled,
                "schedule_ok": scheduled,
                "sent": len(host.sent), "timing_ok": timing, "model_calls": host.provider.await_count}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=ROOT)
    repo = parser.parse_args().repo.resolve()
    sys.path.insert(0, str(repo / "tests"))
    from test_proactive_followup_integration import FollowupTest, AstrBotPlugin
    if not Path(inspect.getfile(AstrBotPlugin.start)).resolve().is_relative_to(repo):
        raise RuntimeError("mixed host revisions")
    rows = [asyncio.run(evaluate(probe, FollowupTest)) for probe in CASES]
    content = json.dumps([asdict(c) for c in CASES], sort_keys=True)
    print(json.dumps({
        "revision": revision(repo), "production_sha256": production_digest(repo),
        "corpus_sha256": hashlib.sha256(content.encode()).hexdigest(),
        "evaluator_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "total": len(rows), "passed": sum(row["passed"] for row in rows),
        "rows": rows,
    }, indent=2))


if __name__ == "__main__":
    main()
