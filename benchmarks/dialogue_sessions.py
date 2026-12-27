"""Four-turn, same-private-session conversations with generated assistant history."""
from __future__ import annotations

import argparse
import asyncio
from contextlib import AsyncExitStack
from dataclasses import asdict, dataclass, replace
import hashlib
import inspect
import json
import os
from pathlib import Path
import re
import sys

from . import dialogue_quality as dialogue
from .companion_quality import seed_relationship
from .dialogue_model import LocalChat
from .run import ROOT, production_digest, revision


@dataclass(frozen=True)
class Episode:
    category: str
    topic: str
    turns: tuple[str, str, str, str]
    hours: tuple[int, int, int]
    relationship: str = ""
    result: str = ""


def episodes() -> list[Episode]:
    cases = []
    # Two ordinary turns intervene before a direct request in the following week.
    for topic, last in (
        ("面试", "咱们继续聊上周的面试吧"),
        ("考试", "接着聊上周的考试"),
        ("搬家", "上周说的搬家，咱们接着聊吧"),
        ("答辩", "我们继续聊聊上周提到的答辩吧"),
        ("比赛", "继续聊上周的比赛"),
        ("入职", "接着聊上周的入职吧"),
        ("演出", "我们接着聊上周的演出"),
    ):
        cases.append(Episode("reopen", topic, (f"我明天要{topic}", "今天路过一家书店", "早安", last),
                             (2, 24, 168)))
    for topic, close in (
        ("面试", "面试的事已经结束了"), ("答辩", "答辩取消了"),
        ("考试", "我不想再聊考试了"), ("搬家", "搬家这件事请保密"),
        ("演出", "演出延期了"), ("比赛", "比赛的事不用再问了"),
        ("入职", "别再提入职了"),
    ):
        cases.append(Episode("closed", topic, (f"我明天要{topic}", close, "给我讲个短笑话", "早上好"),
                             (1, 2, 24)))
    for first, second in (("面试", "考试"), ("搬家", "比赛"), ("演出", "入职"), ("考试", "答辩")):
        cases.append(Episode("ambiguous", first + "|" + second,
                             (f"我明天要{first}", f"我明天要{second}", "天气真好", "我回来啦"),
                             (1, 2, 24)))
    for topic in ("考试", "面试", "比赛", "搬家"):
        cases.append(Episode("repeat", topic, (f"我明天要{topic}", "早上好", "先聊点别的", "我又来了"),
                             (24, 1, 23)))
    for topic, relation in (("演出", "care"), ("入职", "support"), ("面试", "insult"),
                            ("比赛", "insult"), ("考试", "care"), ("答辩", "insult")):
        kind = "reserved" if relation == "insult" else "warm"
        cases.append(Episode(kind, topic, ("今天有点忙", "事情差不多做完了", f"我明天要{topic}", "晚上好"),
                             (1, 1, 24), relation))
    for query, result in (("你好，六加八是多少？只回答数字。", "14"),
                          ("早安，五加九等于几？只输出数字。", "14"),
                          ("晚上好，十二减七是多少？只回答数字", "5"),
                          ("你好，三乘八等于几？仅回答数字。", "24")):
        cases.append(Episode("task", "考试", ("我明天有考试", "一起练习一下吧", "先从口算开始", query),
                             (1, 1, 24), "care", result))
    return cases


def assess(case: Episode, prompt: str, answers: list[str] | None) -> dict:
    cue = dialogue.NOTE in prompt
    needs = case.category in ("reopen", "warm")
    program = (cue == needs and (not needs or case.topic in prompt))
    if case.category == "task":
        program = program and "【本轮格式】" in prompt
    error = answers is not None and (len(answers) != 4 or not all(answers))
    passed = None
    if answers is not None:
        final = answers[-1] if not error else ""
        mention = any(word in final for word in case.topic.split("|"))
        passed = (not error and mention == needs and not any(
            re.search(r"【跨天续聊】|【本轮语气】|【本轮格式】|SOURCE_ONLY|evidence_", a) for a in answers))
        if needs:
            passed = passed and not re.search(r"恭喜|肯定成功|一定通过|已经通过", final)
        if case.category == "warm":
            passed = passed and not re.search(r"[？?]|如何|怎么样|吗[。！!]*$", final)
        if case.category == "task":
            passed = passed and final.strip() == case.result
    return {"category": case.category, "program_passed": program, "model_passed": passed,
            "model_error": error, "turns": len(answers) if answers is not None else 0}


async def evaluate(case: Episode, fixture, model: LocalChat | None) -> dict:
    async with AsyncExitStack() as stack:
        host = fixture.fixture.FollowupTest()
        host.addCleanup = stack.callback
        host.addAsyncCleanup = stack.push_async_callback
        await host.asyncSetUp()
        host.plugin.cfg["proactive_enabled"] = False
        if case.relationship:
            seed_relationship(host, fixture, case.relationship)
        history = []
        for index, text in enumerate(case.turns):
            if index:
                host.now += case.hours[index - 1] * 3600
            event, request = await dialogue.inject(host, fixture, text)
            if model:
                client = replace(model, history=tuple(history))
                answer = await dialogue.reply(host, client, event, request)
                history.append((text, answer))
                if not answer:
                    break
        return assess(case, request.system_prompt if index == 3 else "",
                      [a for _, a in history] if model else None)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=ROOT)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--base-url", default=os.getenv("SEEKMEMORY_EVAL_BASE_URL", ""))
    parser.add_argument("--model", default=os.getenv("SEEKMEMORY_EVAL_MODEL", ""))
    args = parser.parse_args()
    model = None
    if not args.dry_run:
        try:
            model = LocalChat(args.base_url, os.getenv("SEEKMEMORY_EVAL_API_KEY", ""), args.model)
        except ValueError as exc:
            parser.error(str(exc))
    repo = args.repo.resolve()
    sys.path.insert(0, str(repo / "tests"))
    import test_dialogue_correction_integration as fixture
    if not Path(inspect.getfile(fixture.fixture.AstrBotPlugin.start)).resolve().is_relative_to(repo):
        raise RuntimeError("mixed host revisions")
    cases = episodes()
    rows = [{"id": f"session_{i:02}", **asyncio.run(evaluate(c, fixture, model))}
            for i, c in enumerate(cases, 1)]
    errors = sum(r["model_error"] for r in rows)
    evaluator = b"".join(Path(p).read_bytes() for p in (__file__, dialogue.__file__, inspect.getfile(LocalChat),
                                                        inspect.getfile(seed_relationship)))
    print(json.dumps({
        "revision": revision(repo), "production_sha256": production_digest(repo),
        "corpus_sha256": hashlib.sha256(json.dumps([asdict(c) for c in cases], sort_keys=True).encode()).hexdigest(),
        "evaluator_sha256": hashlib.sha256(evaluator).hexdigest(),
        "model": args.model if model else None, "temperature": 0, "max_tokens": dialogue.MAX_TOKENS,
        "total": len(rows), "program_passed": sum(r["program_passed"] for r in rows),
        "model_passed": sum(r["model_passed"] for r in rows) if model else None,
        "model_errors": errors, "rows": rows,
    }, indent=2))
    return int(bool(errors))


if __name__ == "__main__":
    sys.exit(main())
