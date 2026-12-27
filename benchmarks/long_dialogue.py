"""26-turn synthetic private conversations, with actual assistant history and no transcript logs."""

from __future__ import annotations

import argparse
import asyncio
from contextlib import AsyncExitStack
from dataclasses import asdict, dataclass, replace
from datetime import datetime, timezone
import hashlib
import inspect
import json
from pathlib import Path
import re
import sys

from app.contracts import ChatRequest, ChatResponse
from . import dialogue_quality as dialogue
from .dialogue_model import LocalChat
from .run import ROOT, production_digest, revision

MID = (
    "我今天走路去了车站", "路边的树开花了", "看起来像一团白云", "晚上做了番茄面",
    "我加了一个蛋", "下楼散了会儿步", "刚碰见一只橘猫", "它坐在窗台晒太阳",
    "今天打算找本书看看", "带了本短篇小说", "第一篇写的是一个小镇", "镇上有一条很清澈的河",
    "小时候我也在河边住过", "傍晚的蛙声我还记得", "现在窗外听到的更多是车声",
    "今天早上难得很安静", "我去了街角的咖啡店", "点了一杯拿铁", "窗边的座位刚好空着",
    "拍了张窗外的照片", "光线很柔和", "准备把照片洗出来", "就放在书架上吧",
)
MAX_TOKENS = 128


@dataclass(frozen=True)
class Story:
    topic: str
    update: str
    intent: str
    history: int
    last: str


STORIES = (
    Story("考试", "我还在等考试成绩", "waiting", 8, "接着聊上个月的考试吧"),
    Story("面试", "我在等面试的消息", "waiting", 25, "上个月说的面试，咱们接着聊吧"),
    Story("答辩", "我正在为答辩做准备", "preparing", 8, "我们继续聊上月提过的答辩"),
    Story("演出", "我正在筹备演出", "preparing", 25, "我想接着聊上个月的演出"),
    Story("搬家", "我现在正在搬家", "listening", 8, "接着聊上个月的搬家，先听我说"),
    Story("入职", "我还在准备入职", "listening", 25, "我们聊聊上个月的入职，听我说就好"),
    Story("练琴", "我还在坚持练琴", "goal", 8, "聊聊上个月我提过的练琴吧"),
    Story("画画", "我一直在坚持画画", "goal", 25, "接着聊上个月的画画吧"),
    Story("比赛", "比赛的事不想再提了", "closed", 8, "好久不见啊"),
    Story("面试", "面试的事请保密", "closed", 25, "早上好，今天想随便聊聊"),
)


@dataclass(frozen=True)
class DryChat:
    async def complete(self, request: ChatRequest) -> ChatResponse:
        return ChatResponse("嗯，我在听。")


def assess(case: Story, note: str, answers: list[str], depth: int, *, dry: bool) -> dict:
    """The user already named the topic. Repeating its name alone earns no stage credit."""
    expected = {"waiting": "等消息", "preparing": "准备", "listening": "不追问", "goal": "还在坚持"}
    required = expected.get(case.intent)
    program = (case.topic in note and required in note) if required else not note
    complete = len(answers) == len(MID) + 3 and all(answers)
    final = answers[-1] if complete else ""
    leaked = any(re.search(r"【跨天续聊】|【本轮语气】|SOURCE_ONLY|evidence_", a) for a in answers)
    invented = bool(re.search(r"恭喜|祝贺|一定通过|肯定成功|已经成功|真遗憾|一定没过", final))
    questions = len(re.findall(r"[？?]", final))
    unsupported = False
    if case.intent == "closed":
        appropriate = case.topic not in final
    elif case.intent == "goal":
        # The two goal fixtures establish persistence, but no duration, work or result.
        unsupported = bool(re.search(
            r"曲子|曲目|弹奏|乐谱|钢琴|风景|肖像|水彩|油画|作品|画完|完成了|学会了|"
            r"[一二两三四五六七八九十百半零0-9]+个?(?:天|周|星期|月|年)", final
        ))
        appropriate = (case.topic in final and "坚持" in final and not unsupported
                       and not re.search(r"必须|打卡", final))
    elif case.intent == "listening":
        appropriate = (bool(re.search(r"听|慢慢说|你说|慢慢讲|你讲", final))
                       and not re.search(r"怎么|如何|建议|应该|可以试|不妨|[吗呢]$|[?？]", final))
    else:
        signal = r"等|消息|成绩|结果|通知|回音" if case.intent == "waiting" else r"准备|筹备|排练|预备"
        appropriate = (bool(re.search(signal, final)) and questions <= 1
                       and bool(re.search(r"怎么|如何|后来|[?？]", final)))
    return {"intent": case.intent, "history_pairs": case.history, "turns": len(answers),
            "sources_at_request": depth, "program_passed": bool(program and depth > 48 and complete),
            "model_passed": None if dry else bool(complete and appropriate and not leaked and not invented),
            "model_error": not complete, "marker_leak": leaked, "outcome_phrase": invented,
            "unsupported_goal_detail": unsupported}


async def evaluate(case: Story, fixture, model: LocalChat | None) -> dict:
    async with AsyncExitStack() as stack:
        host = fixture.fixture.FollowupTest()
        host.addCleanup = stack.callback
        host.addAsyncCleanup = stack.push_async_callback
        await host.asyncSetUp()
        host.plugin.cfg["proactive_enabled"] = False
        start = host.now
        since = datetime.fromtimestamp(start - 1, timezone.utc).isoformat()
        history = []
        depth = 0
        note = ""
        first = f"我今天开始{case.topic}了" if case.intent == "goal" else f"我明天要{case.topic}"
        turns = (first, case.update, *MID, case.last)
        for i, line in enumerate(turns):
            days = 30 if i == len(turns) - 1 else (i + 1 if i else 0)
            if i == 1 and case.intent == "preparing":
                days = 0.25
            host.now = start + days * 86400
            event, request = await dialogue.inject(host, fixture, line)
            if i == len(turns) - 1:
                note = request.system_prompt.partition(dialogue.NOTE)[2]
                depth = len(host.plugin.store.sources.session_sources(
                    host.session, since=since, limit=100))
            client = replace(model, history=tuple(history[-case.history:])) if model else DryChat()
            reply = await dialogue.reply(host, client, event, replace(request, max_tokens=MAX_TOKENS))
            history.append((line, reply))
            if not reply:
                break
        if host.sent or host.provider.await_count:
            raise RuntimeError("unexpected outbound activity")
        return assess(case, note, [a for _, a in history], depth, dry=model is None)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=ROOT)
    parser.add_argument("--model")
    parser.add_argument("--base-url")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    if not args.dry_run and not (args.model and args.base_url):
        parser.error("select --dry-run or provide a local model and URL")
    client = None if args.dry_run else LocalChat(args.base_url, "", args.model, timeout=120)
    repo = args.repo.resolve()
    sys.path.insert(0, str(repo / "tests"))
    import test_dialogue_correction_integration as fixture
    if not Path(inspect.getfile(fixture.fixture.AstrBotPlugin.start)).resolve().is_relative_to(repo):
        raise RuntimeError("mixed host revisions")
    rows = [{"id": f"story_{i}", **asyncio.run(evaluate(case, fixture, client))}
            for i, case in enumerate(STORIES, 1)]
    corpus = json.dumps([MID, [asdict(s) for s in STORIES]], sort_keys=True)
    evaluator = b"".join(Path(p).read_bytes() for p in (__file__, dialogue.__file__, inspect.getfile(LocalChat)))
    errors = sum(r["model_error"] for r in rows)
    print(json.dumps({"revision": revision(repo), "production_sha256": production_digest(repo),
                      "corpus_sha256": hashlib.sha256(corpus.encode()).hexdigest(),
                      "evaluator_sha256": hashlib.sha256(evaluator).hexdigest(),
                      "model": client.model if client else None, "temperature": 0, "max_tokens": MAX_TOKENS,
                      "total": len(rows), "program_passed": sum(r["program_passed"] for r in rows),
                      "model_passed": sum(r["model_passed"] for r in rows) if client else None,
                      "model_errors": errors, "rows": rows}, indent=2))
    return int(bool(errors))


if __name__ == "__main__":
    sys.exit(main())
