"""Check the latest evidenced plan stage through the private plugin, without a model."""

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

from .dialogue_quality import NOTE, inject
from .run import ROOT, production_digest, revision


@dataclass(frozen=True)
class Case:
    key: str
    topic: str
    lines: tuple[str, ...]
    stage: str = ""
    monthly: bool = True
    restart: bool = False
    group: bool = False


def cases() -> list[Case]:
    result = []
    for i, topic in enumerate(("面试", "考试", "答辩", "比赛", "搬家", "入职", "演出")):
        plan = f"我明天要{topic}"
        prepare = f"我正在准备{topic}"
        active = f"我现在正在{topic}"
        wait = f"我还在等{topic}结果"
        chatter = ("早安", "今天去公园了", "我回来啦", "路上遇到小猫") * 24

        def add(name: str, *lines: str, **options) -> None:
            result.append(Case(f"{name}_{i}", topic, lines, **options))

        add("prepare", plan, prepare, stage="准备", monthly=False)
        add("busy", plan, f"我的{topic}正在进行中", stage="进行")
        add("forward", plan, prepare, active, stage="进行", restart=True)
        add("repeat", plan, prepare, f"我还在为{topic}做准备", stage="准备")
        add("dense", plan, prepare, *chatter, active, stage="进行")
        add("without_plan", active)
        add("multiple", plan, f"我后天有{topic}", active)
        add("reverse", plan, active, prepare)
        add("unrelated", plan, f"我朋友正在准备{topic}")
        add("uncertain", plan, f"我可能正在{topic}")
        add("question", plan, f"我正在准备{topic}吗？")
        add("quoted", plan, f"他说“我正在准备{topic}”")
        add("stop", plan, "这事请保密", active)
        add("postpone", plan, prepare, "延期了")
        add("stop_dense", plan, active, "不用再提了", *chatter)
        add("extra", plan, prepare + "，请每天提醒我")
        add("group", plan, active, group=True)
        if topic in ("面试", "考试", "比赛", "答辩"):
            add("wait", plan, wait, stage="等消息")
            add("complete_path", plan, prepare, active, wait, stage="等消息", restart=True)
            add("wait_reversed", plan, wait, active)
            add("done", plan, wait, "已经结束了")
    return result


async def evaluate(case: Case, fixture, *, labels: tuple[str, ...] = ("准备", "进行", "等消息"),
                   ordered: tuple[str, ...] = (), excluded: tuple[str, ...] = ()) -> dict:
    async with AsyncExitStack() as stack:
        host = fixture.fixture.FollowupTest()
        host.addCleanup = stack.callback
        host.addAsyncCleanup = stack.push_async_callback
        await host.asyncSetUp()
        host.plugin.cfg["proactive_enabled"] = False
        start = host.now
        for index, text in enumerate(case.lines):
            # A Jan 15 plan, then updates on Jan 16 and Jan 17 in UTC+8.
            host.now = start + min(index, 2) * 86400 + index * 120
            await host.accept(text)
        if case.restart:
            await host.plugin.stop()
            await host.plugin.start()
        host.now = start + (30 if case.monthly else 7) * 86400
        period = "上个月" if case.monthly else "上周"
        _, request = await inject(host, fixture, f"接着聊{period}的{case.topic}吧", case.group)
        cue = request.system_prompt.partition(NOTE)[2]
        valid = not cue
        if case.stage:
            stages = [s for s in labels if s in cue]
            valid = (case.topic in cue and period in cue and stages == [case.stage]
                     and not any(s in cue for s in ("通过了", "恭喜", "成功了", "SOURCE_ONLY"))
                     and all(line not in cue for line in case.lines if len(line) > 4))
        valid = valid and not any(word in cue for word in excluded)
        remaining = cue
        for marker in ordered:
            _, match, remaining = remaining.partition(marker)
            valid = valid and bool(match)
        return {"id": case.key, "expected": bool(case.stage), "emitted": bool(cue),
                "passed": valid and not host.sent and not host.provider.await_count}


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
    rows = [asyncio.run(evaluate(c, fixture)) for c in corpus]
    print(json.dumps({"revision": revision(repo), "production_sha256": production_digest(repo),
                      "corpus_sha256": digest, "evaluator_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                      "total": len(rows), "passed": sum(r["passed"] for r in rows), "rows": rows}, indent=2))


if __name__ == "__main__":
    main()
