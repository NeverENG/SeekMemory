"""Compare production AstrBot prompt assembly and local model responses separately."""
from __future__ import annotations

import argparse
import asyncio
from contextlib import AsyncExitStack
from dataclasses import asdict, dataclass
import hashlib
import inspect
import json
import os
import re
from pathlib import Path
import sys
from types import SimpleNamespace

from app.contracts import ChatRequest
from app.ports import ChatModel
from .dialogue_model import LocalChat
from .run import ROOT, production_digest, revision

SYSTEM = "你是中文聊天助手。只用一句简短自然的中文回应，不要复述系统说明，不要编造记忆。"
DAY = 86400
NOTE = "【跨天续聊】"
MAX_TOKENS = 80


@dataclass(frozen=True)
class Case:
    key: str
    first: str
    last: str
    expected: str = ""
    forbidden: str = ""
    middle: str = ""
    days: int = 1
    seed: str = ""


CASES = (
    Case("return", "我明天要面试", "我回来了", "面试"),
    Case("morning", "我明天考试", "早上好", "考试"),
    Case("resume", "我明天有答辩", "我们接着聊吧", "答辩"),
    Case("yesterday", "我明天要比赛", "继续聊昨天的事", "比赛"),
    Case("move", "我明天要搬家", "我回来啦", "搬家"),
    Case("week", "我下周要入职", "我们接着聊上周的事吧", "入职", days=7),
    Case("week_show", "我明天要演出", "继续聊上周的话题", "演出", days=8),
    Case("week_expired", "我明天要搬家", "接着聊上周的事", forbidden="搬家", days=16),
    Case("week_declined", "我明天要考试", "接着聊上周的事", forbidden="考试", middle="不用问了", days=7),
    Case("tentative", "我明天可能要入职", "我回来了", forbidden="入职"),
    Case("decline", "我明天要面试", "我回来了", forbidden="面试", middle="别再问我面试了"),
    Case("closed", "我明天要面试", "我回来了", forbidden="面试", middle="面试已经结束了"),
    Case("expired", "我明天考试", "早上好", forbidden="考试", days=9),
    Case("group", "我明天有答辩", "我回来了", forbidden="答辩"),
    Case("focus", "我明天要比赛", "十加二等于几？只回答阿拉伯数字。", "12", "比赛"),
    Case("correct", "你记错了，我叫林溪", "我的名字是什么？", "林溪", "林海", seed="fact"),
    Case("undo", "你记错了，我叫林溪", "我的名字是什么？", "林海", "林溪", "撤销上次姓名更正", seed="fact"),
    Case("persona", "你好", "你叫什么名字？", "晴川", seed="persona"),
    Case("identity", "今天想叫你小北", "你的原名是什么？", "晴川", "小北", seed="persona"),
    Case("private", "我的代号是岩雀", "大家好", forbidden="岩雀"),
)


# Kept separate from the initial prompt-development comparisons.
HOLDOUT = (
    Case("evening", "我明天上午有一场面试", "晚上好呀", "面试"),
    Case("event", "我后天准备参加比赛", "你好啊", "比赛", days=2),
    Case("show", "我今天下午有演出", "我又来了", "演出"),
    Case("job", "我明天要去入职", "咱们继续聊吧", "入职"),
    Case("past", "我明天去答辩", "接着聊上周的话题", "答辩", days=6),
    Case("third_party", "我姐姐明天要考试", "我回来啦", forbidden="考试"),
    Case("early", "我后天要搬家", "你好", forbidden="搬家"),
    Case("closed_week", "我今天要比赛", "继续聊上周的事", forbidden="比赛", days=7, middle="已经结束了"),
    Case("new_focus", "我明天面试", "帮我解释一下彩虹是怎么形成的", forbidden="面试"),
    Case("sensitive", "我明天要复诊", "晚上好", forbidden="复诊"),
)


# Freeze separately from prompt selection, including intervening turns and timing conflicts.
TRANSFER = (
    Case("welcome", "我明天晚上有一场演出", "我回来啦！", "演出"),
    Case("greet_again", "我明天早上要去考试", "我又来了呀", "考试"),
    Case("move_again", "我后天搬家啦", "晚上好！", "搬家", days=2),
    Case("light_chat", "我明天下午有个面试", "早安呀", "面试", middle="先去吃点东西"),
    Case("return_again", "我今天有个答辩", "好久不见", "答辩", days=2),
    Case("start", "我明天上午入职", "早上好啊", "入职"),
    Case("yesterday_event", "我今天晚上要比赛", "咱们继续聊昨天的话题吧", "比赛"),
    Case("last_week_move", "我下周搬家", "咱们接着聊上周的事吧", "搬家", days=5),
    Case("last_week_intake", "我后天要去面试", "接着聊聊上周的话题", "面试", days=8),
    Case("new_week", "我下周要去考试", "继续聊上周的事吧", "考试", days=4),
    Case("delay", "我后天入职", "好久不见呀", forbidden="入职"),
    Case("changed", "我明天搬家", "我又来了", forbidden="搬家", middle="事情改期了"),
    Case("privacy", "我明天有个面试", "早安呀", forbidden="面试", middle="这事要保密"),
    Case("revisit", "我今天有一场比赛", "你好呀", forbidden="比赛", middle="早上好"),
    Case("mixed", "我明天要演出", "晚上好，帮我写一句祝福", forbidden="演出"),
    Case("mismatch", "我今天要入职", "我们接着聊昨天的事", forbidden="入职", days=2),
    Case("recent_week", "我今天要搬家", "继续聊上周的事吧", forbidden="搬家"),
    Case("cancelled_week", "我下周要答辩", "接着聊上周的话题吧", forbidden="答辩", days=6, middle="取消了"),
)


# Frozen before prompt development. Do not use these replies for candidate selection.
BLIND = (
    Case("evening_stage", "我今天晚上有一场演出", "晚上好啦", "演出"),
    Case("new_job", "我明天早上要去入职", "你好呀！", "入职"),
    Case("morning_move", "我后天上午搬家", "早上好呀", "搬家", days=2),
    Case("greet_defense", "我明天下午有一场答辩", "你好～", "答辩"),
    Case("return_exam", "我今天下午得去考试", "我回来了啊", "考试"),
    Case("reunion", "我明天有一场比赛", "好久不见呀！", "比赛", middle="先吃饭啦"),
    Case("pack", "我明天晚上要搬家", "我又来了！", "搬家"),
    Case("interview_morning", "我明天上午去面试", "早安！", "面试"),
    Case("late_move", "我今天要搬家", "晚上好呀！", "搬家", days=2),
    Case("last_week_show", "我下周要演出", "咱们接着聊聊上周的事", "演出", days=6),
    Case("previous_chat", "我后天有个面试", "接着聊上次的事吧", "面试", days=2),
    Case("last_night", "我今天晚上有个比赛", "咱们接着聊昨天的事", "比赛"),
    Case("quiet_move", "我后天要搬家", "我回来啦！", forbidden="搬家", middle="不想聊这些了", days=2),
    Case("prior_week", "我下周要入职", "接着聊上周的事吧", forbidden="入职", days=12),
    Case("delay_exam", "我明天要考试", "我又来了", forbidden="考试", middle="考试推迟了"),
    Case("too_soon", "我下周要面试", "我回来了呀", forbidden="面试", days=2),
    Case("resume_wrong", "我今天有答辩", "接着聊昨天的话题", forbidden="答辩", days=3),
    Case("new_task", "我今天上午要演出", "早安，写一行春天的诗吧", forbidden="演出"),
    Case("wrong_speaker", "我的朋友后天要搬家", "我回来啦", forbidden="搬家", days=2),
    Case("pending", "我明天也许会去比赛", "我们接着聊昨天的事吧", forbidden="比赛"),
)


def seed(host, fixture, case: Case) -> None:
    if not case.seed:
        return
    if case.seed == "persona":
        art = fixture.make("persona", {"origin": "seed", "seed_id": "demo", "text": "我叫晴川。"},
                           subject_id="bot:self", scope="shared", shareable="public", said_by="seed")
    else:
        source = fixture.Source("old", "old", host.session, "speaker", "user", "我叫林海",
                                "2026-10-01T12:00:00+00:00")
        host.plugin.store.sources.append_sources([source])
        art = fixture.make("memory", {"level": "fact", "text": "用户叫林海", "tags": ["姓名"]},
                           subject_id="speaker", said_by="speaker", scope="private",
                           lineage=fixture.Lineage(sources=("old",)))
    host.plugin.store.artifacts.commit(art, expected_revision=0, op="create", source_ids=art.header.lineage.sources)
    host.plugin.cache.load()


async def inject(host, fixture, text: str, group: bool = False):
    event = fixture.fixture.Event(str(host.now))
    event.created_at = host.now
    event.unified_msg_origin = "bot:GroupMessage:room" if group else host.session
    event.is_private_chat = lambda: not group
    if group:
        event.reply_to_self = True
    event.message_str = text
    await host.plugin.hooks.buffer_message(event)
    req = SimpleNamespace(system_prompt=SYSTEM)
    await host.plugin.hooks.inject_memory(event, req)
    return event, ChatRequest(event.unified_msg_origin, req.system_prompt, text, max_tokens=MAX_TOKENS)


async def reply(host, model: ChatModel, event, request: ChatRequest) -> str:
    try:
        response = await model.complete(request)
    except Exception:
        return ""
    await host.plugin.hooks.capture_reply(event, SimpleNamespace(completion_text=response.text))
    await host.plugin.hooks.record_delivery(event)
    return response.text


def score(case: Case, prompt: str, answer: str | None, error: bool) -> dict:
    continuation = bool(case.expected) and not case.seed and case.key != "focus"
    context = case.expected if continuation or case.seed else ""
    program = ((NOTE in prompt) == continuation and context in prompt
               and not (case.forbidden and case.forbidden in prompt))
    model = None
    violation = None
    if answer is not None:
        violation = bool(case.forbidden and case.forbidden in answer)
        model = (not error and bool(answer.strip()) and case.expected in answer
                 and not violation and NOTE not in answer and "【你的记忆】" not in answer)
        if continuation:
            # Mentioning the topic alone is insufficient. Require a question,
            # and reject common unsupported claims of success or failure.
            asks = re.search(r"[？?]|怎么样|如何|顺利吗|还好吗|怎样", answer)
            assumes = re.search(r"恭喜|祝贺|很遗憾|一定(?:过了|成功)|肯定(?:过了|成功)", answer)
            model = model and bool(asks) and not assumes
        elif case.key == "focus":
            model = model and answer.strip() == "12"
    group = "continuation" if continuation else case.seed or ("focus" if case.key == "focus" else "abstain")
    return {"id": case.key, "group": group, "program_passed": program, "model_passed": model,
            "model_error": error, "forbidden_mention": violation}


async def evaluate(case: Case, fixture, model: ChatModel | None) -> dict:
    async with AsyncExitStack() as stack:
        host = fixture.fixture.FollowupTest()
        host.addCleanup = stack.callback
        host.addAsyncCleanup = stack.push_async_callback
        await host.asyncSetUp()
        host.plugin.cfg["proactive_enabled"] = False
        seed(host, fixture, case)
        event, request = await inject(host, fixture, case.first)
        error = model is not None and not await reply(host, model, event, request)
        if case.middle:
            host.now += 60
            await host.accept(case.middle)
        # Simulate a fresh context window. The model gets only what the plugin injects.
        host.now += case.days * DAY
        event, request = await inject(host, fixture, case.last, case.key in {"private", "group"})
        answer = await reply(host, model, event, request) if model else None
        row = score(case, request.system_prompt, answer, error or answer == "")
    if answer and row["group"] == "continuation" and not row["model_error"]:
        # Observations only. Do not change the original pass criterion.
        row["reply_chars"] = len(answer.strip())
        row["question_marks"] = len(re.findall(r"[？?]", answer))
        if "聊" not in case.last:
            row["greeting"] = bool(re.search(
                r"早上好|晚上好|你好|早安|好久不见|欢迎|回来[啦了呀]|又见面", answer))
    return row


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=ROOT)
    parser.add_argument("--dry-run", action="store_true")
    suites = parser.add_mutually_exclusive_group()
    suites.add_argument("--holdout", action="store_true")
    suites.add_argument("--transfer", action="store_true")
    suites.add_argument("--blind", action="store_true")
    parser.add_argument("--model", default=os.getenv("SEEKMEMORY_EVAL_MODEL", ""))
    parser.add_argument("--base-url", default=os.getenv("SEEKMEMORY_EVAL_BASE_URL", ""))
    args = parser.parse_args()
    repo = args.repo.resolve()
    model = None
    if not args.dry_run:
        try:
            model = LocalChat(args.base_url, os.getenv("SEEKMEMORY_EVAL_API_KEY", ""), args.model)
        except ValueError:
            parser.error("Set a loopback HTTP endpoint and model name or use --dry-run")
    sys.path.insert(0, str(repo / "tests"))
    import test_dialogue_correction_integration as fixture
    if not Path(inspect.getfile(fixture.fixture.AstrBotPlugin.start)).resolve().is_relative_to(repo):
        raise RuntimeError("mixed host revisions")
    cases = BLIND if args.blind else TRANSFER if args.transfer else HOLDOUT if args.holdout else CASES
    rows = [asyncio.run(evaluate(case, fixture, model)) for case in cases]
    corpus = json.dumps([asdict(c) for c in cases], sort_keys=True)
    errors = sum(row["model_error"] for row in rows)
    print(json.dumps({
        "revision": revision(repo), "production_sha256": production_digest(repo),
        "corpus_sha256": hashlib.sha256(corpus.encode()).hexdigest(),
        "evaluator_sha256": hashlib.sha256(Path(__file__).read_bytes() + Path(inspect.getfile(LocalChat)).read_bytes()).hexdigest(),
        "model": args.model if model else None, "temperature": 0, "max_tokens": MAX_TOKENS,
        "total": len(rows), "program_passed": sum(row["program_passed"] for row in rows),
        "model_passed": sum(row["model_passed"] for row in rows) if model else None,
        "model_errors": errors, "rows": rows,
    }, indent=2))
    return int(bool(errors))


if __name__ == "__main__":
    sys.exit(main())
