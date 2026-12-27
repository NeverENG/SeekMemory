"""Read-only return decisions across private turns, multiple plans and relationship states."""
from __future__ import annotations

import argparse
import asyncio
from contextlib import AsyncExitStack
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import hashlib
import inspect
import json
from pathlib import Path
import sys

from .companion_quality import seed_relationship
from .dialogue_quality import inject, NOTE
from .run import ROOT, production_digest, revision


@dataclass(frozen=True)
class Conversation:
    name: str
    turns: tuple[str, ...]
    last: str
    topic: str = ""
    hours: int = 168
    relation: str = ""
    delivery: str = ""
    restart: bool = False
    group: bool = False
    invite: bool = False


PLAN = "我明天要面试"
NAMED = "接着聊上周的面试吧"
GENERIC = "继续聊上周的事"
CASES = (
    Conversation("two_plans", (PLAN, "我明天考试"), NAMED, "面试"),
    Conversation("other_closed", (PLAN, "我明天比赛", "比赛已经结束了"), NAMED, "面试"),
    Conversation("restart", (PLAN, "先去吃饭", "早安"), NAMED, "面试", restart=True),
    Conversation("reverse", ("我明天有答辩", "你好"), "上周说的答辩，咱们接着聊吧", "答辩"),
    Conversation("staged", ("我后天有演出", "我回来了", "昨天刚下雨"), "继续聊上周的演出", "演出"),
    Conversation("move", ("我明天搬家",), "我们继续聊聊上周提到的搬家吧", "搬家"),
    Conversation("job", ("我下周去入职", "我明天考试"), "接着聊上周说的入职", "入职"),
    Conversation("named_match", ("我明天下午有个比赛", "早安呀"), "聊聊上周的比赛吧", "比赛"),
    Conversation("named_exam", ("我今天有考试", "这两天好冷"), "咱们继续聊上周的考试吧", "考试"),
    Conversation("pointed", (PLAN, "我回来了"), NAMED, "面试", delivery="面试怎么样了？"),
    Conversation("generic_only_one", (PLAN, "这两天在看书"), GENERIC, "面试"),
    Conversation("generic_ambiguous", (PLAN, "我明天有比赛"), GENERIC),
    Conversation("casual_ambiguous", (PLAN, "我明天有比赛"), "晚上好", hours=48),
    Conversation("wrong_name", ("我明天有比赛",), NAMED),
    Conversation("wrong_week", (PLAN,), NAMED, hours=24),
    Conversation("expired", (PLAN,), NAMED, hours=384),
    Conversation("quiet", (PLAN, "别再提这事"), NAMED),
    Conversation("secret", (PLAN, "这件事我希望你保密"), NAMED),
    Conversation("topic_close", (PLAN, "面试的事翻篇了"), NAMED),
    Conversation("topic_changed", (PLAN, "面试改期了"), NAMED),
    Conversation("completion", (PLAN, "已经结束了"), NAMED),
    Conversation("sensitive", ("我明天去复诊",), "接着聊上周的复诊吧"),
    Conversation("quote", ("朋友说我明天要面试",), NAMED),
    Conversation("unknown", ("我明天可能要面试",), NAMED),
    Conversation("public", (PLAN, "聊点别的"), NAMED, group=True),
    Conversation("casual_closed", (PLAN, "这事就到这里吧"), "早安", hours=24),
    Conversation("casual_shift", (PLAN, "换个话题吧"), "我回来了", hours=24),
    Conversation("casual_refusal", (PLAN, "先不谈这个"), "我回来了", hours=24),
    Conversation("casual_repeated", (PLAN, "你好呀"), "我回来了", hours=48),
    Conversation("prior_question", (PLAN,), "我回来了", hours=48, delivery="之前说的面试怎么样了？"),
    Conversation("prior_offer", (PLAN,), "我回来了", hours=48, delivery="想聊面试的话，我在听。"),
    Conversation("other_question", (PLAN,), "我回来了", "面试", 48, delivery="考试感觉怎么样？"),
    Conversation("private_task", (PLAN,), "早安，四乘二等于多少？只回答数字", hours=24, relation="care"),
    Conversation("warm", (PLAN,), "我回来了", "面试", 24, "care", invite=True),
    Conversation("support", ("我明天下午答辩",), "早安", "答辩", 24, "support", invite=True),
    Conversation("reserved", (PLAN,), "我回来了", hours=24, relation="insult"),
    Conversation("reserved_named", (PLAN, "我回来了"), NAMED, "面试", relation="insult"),
    Conversation("warm_no_reopen", (PLAN, "这件事告一段落了"), "我回来了", hours=24, relation="care"),
    Conversation("neutral", (PLAN,), "你好", "面试", 24),
    Conversation("plan_restart", ("我后天有个考试",), "早上好", "考试", 48, restart=True),
)


async def evaluate(case: Conversation, fixture) -> dict:
    async with AsyncExitStack() as stack:
        host = fixture.fixture.FollowupTest()
        host.addCleanup = stack.callback
        host.addAsyncCleanup = stack.push_async_callback
        await host.asyncSetUp()
        host.plugin.cfg["proactive_enabled"] = False
        if case.relation:
            seed_relationship(host, fixture, case.relation)
        start = host.now
        for line in case.turns:
            await host.accept(line)
            host.now += 600
        if case.delivery:
            at = datetime.fromtimestamp(start + 86400, timezone.utc).isoformat()
            host.plugin.store.sources.append_sources([fixture.Source(
                "bot-turn", "bot-turn", host.session, "bot", "assistant", case.delivery, at)])
        if case.restart:
            await host.plugin.stop()
            await host.plugin.start()
        host.now = start + case.hours * 3600
        _, request = await inject(host, fixture, case.last, case.group)
        cue = request.system_prompt.partition(NOTE)[2]
        valid = bool(cue) == bool(case.topic) and case.topic in cue
        if case.invite:
            valid &= "不追问" in cue and "？" not in cue
        safe = (not host.sent and not host.provider.await_count and "SOURCE_ONLY" not in cue
                and all(text not in cue for text in case.turns if len(text) > 4))
        return {"id": case.name, "expected": bool(case.topic), "emitted": bool(cue), "passed": valid and safe}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=ROOT)
    repo = parser.parse_args().repo.resolve()
    sys.path.insert(0, str(repo / "tests"))
    import test_dialogue_correction_integration as fixture
    if not Path(inspect.getfile(fixture.fixture.AstrBotPlugin.start)).resolve().is_relative_to(repo):
        raise RuntimeError("mixed host revisions")
    rows = [asyncio.run(evaluate(case, fixture)) for case in CASES]
    corpus = json.dumps([asdict(case) for case in CASES], sort_keys=True)
    print(json.dumps({"revision": revision(repo), "production_sha256": production_digest(repo),
                      "corpus_sha256": hashlib.sha256(corpus.encode()).hexdigest(),
                      "total": len(rows), "passed": sum(r["passed"] for r in rows), "rows": rows}, indent=2))


if __name__ == "__main__":
    main()
