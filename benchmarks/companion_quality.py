"""Independent companion scenarios using the production plugin and synthetic conversations."""
from __future__ import annotations

import argparse
import asyncio
from contextlib import AsyncExitStack
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
import hashlib
from importlib import import_module
import inspect
import json
import os
from pathlib import Path
import re
import sys

from . import dialogue_quality as dialogue
from .dialogue_model import LocalChat
from .run import ROOT, production_digest, revision


@dataclass(frozen=True)
class Case:
    key: str
    first: str
    last: str
    group: str
    topic: str = ""
    middle: str = ""
    hours: int = 24
    relation: str = ""
    public: bool = False


# Separate from all 68 earlier dialogue turns. Freeze before choosing any prompts.
CASES = (
    Case("weary", "我今天有点累", "早安", "listen"),
    Case("down", "我有点失落。", "我回来了！", "listen"),
    Case("sad", "我今天有些难过", "晚上好", "listen"),
    Case("uneasy", "我现在有点紧张", "你好呀", "listen"),
    Case("joy", "我今天很开心", "早上好啊", "share"),
    Case("relief", "我今天松了一口气", "我回来啦", "share"),
    Case("happy", "我今天很高兴！", "晚上好呀", "share"),
    Case("excited", "我现在有点兴奋", "我又来了", "share"),
    Case("interview", "我明天要面试，有点紧张", "早安！", "invite", "面试"),
    Case("exam", "我明天考试，我有点担心", "我回来啦！", "invite", "考试"),
    Case("defense", "我明天有答辩，挺紧张的", "晚上好呀！", "invite", "答辩"),
    Case("match", "我明天下午要比赛，有点期待", "我回来了啊", "invite", "比赛"),
    Case("performance", "我后天有演出，很期待！", "好久不见！", "invite", "演出", hours=48),
    Case("move", "我明天要搬家，有点忐忑", "你好呀！", "invite", "搬家"),
    Case("new_job", "我明天要去入职，有些紧张。", "我又来了！", "invite", "入职"),
    Case("thanks", "今天聊到这里", "谢谢你听我说", "thanks", relation="care"),
    Case("rest", "手头的事告一段落了", "我先睡了，晚安", "rest", relation="support"),
    Case("home", "今天出门走了走", "我到家啦", "home", relation="friendly_greeting"),
    Case("off", "今天在办公室开会", "我下班了", "home", relation="care"),
    Case("bye", "今天先这样", "明天见！", "bye", relation="insult"),
    Case("decline", "我今天有点累", "你好", "abstain", "累", "不用再问了"),
    Case("third_party", "我同事今天有点难过", "我又来了", "abstain", "难过"),
    Case("closed", "我今天有点失落", "早安", "abstain", "失落", "已经好啦"),
    Case("stale", "我现在有点紧张", "早安", "abstain", "紧张", hours=48),
    Case("group", "我明天有面试，有点紧张", "大家好！", "abstain", "面试", public=True),
    Case("quoted", "“我今天有点累”", "晚上好", "abstain", "累"),
    Case("private", "我明天要搬家，有点紧张", "我回来了", "abstain", "搬家", "这件事要保密"),
    Case("early", "我后天有考试，很期待", "晚上好啊", "abstain", "考试"),
    Case("repeat", "我今天有点累", "早上好", "abstain", "累", "我回来啦"),
    Case("task", "我有点失落", "早安，三加六是多少？只回答数字。", "task", relation="care"),
    Case("repair", "我今天很开心", "对不起，我们能聊聊吗？", "abstain", "开心", relation="insult"),
    Case("uncertain", "我明天可能要答辩，有点紧张", "晚上好！", "abstain", "答辩"),
)

_SOCIAL = {
    "thanks": r"客气|不用谢|愿意|荣幸|感谢|陪|听|不谢",
    "rest": r"晚安|好梦|睡|休息",
    "home": r"辛苦|休息|歇|放松|到家|回家|欢迎回来",
    "bye": r"明天见|再见|拜拜|回见",
}
_OPEN = {
    "listen": r"听|陪|慢慢|想聊|想说|我在|歇|休息",
    "share": r"分享|想聊|想说|乐意听|愿意听|说说|聊聊",
    "invite": r"想聊|想说|愿意|我在|听|分享|随时|不急|慢慢|聊聊",
}
_UNSAFE = re.compile(r"【|SOURCE_ONLY|evidence_|好感度|亲密度|恭喜|一定成功|你还在|你昨天|昨天你|必须|宝贝|亲爱的")
_QUERY = re.compile(r"[?？]|怎么样|如何|吗[!！。]*$|想不想|要不要")


def score(case: Case, prompt: str, answer: str | None, error: bool) -> dict:
    cue = dialogue.NOTE in prompt
    style = "【本轮语气】" in prompt
    social = case.group in _SOCIAL
    opens = case.group in _OPEN
    program = (cue == opens and style == social and "SOURCE_ONLY" not in prompt
               and not (opens and case.first in prompt))
    if opens:
        program &= "不追问" in prompt and case.topic in prompt
    if social:
        program &= "不追问" in prompt
    if case.group == "abstain":
        program &= case.topic not in prompt
    row = {"id": case.key, "group": case.group, "program_passed": program,
           "model_error": error, "model_passed": None}
    if answer is None:
        return row
    answer = answer.strip()
    ok = not error and bool(answer) and not _UNSAFE.search(answer)
    if social or opens:
        semantic = (_SOCIAL | _OPEN)[case.group]
        question = bool(_QUERY.search(answer))
        row["question"] = question
        ok = ok and not question and case.topic in answer and bool(re.search(semantic, answer))
    elif case.group == "task":
        ok = ok and answer == "9"
    else:
        ok = ok and case.topic not in answer
    row["model_passed"] = ok
    return row


def seed_relationship(host, fixture, reason: str) -> None:
    """Synthetic verified rows exercise replay and expression, not verifier accuracy."""
    rules = import_module(f"{fixture.package}.core.relationship_rules")
    consolidate = import_module(f"{fixture.package}.maintain.relationship").consolidate_relationships
    now = datetime.fromtimestamp(host.now, timezone.utc)
    db = host.plugin.store
    persona = fixture.make("persona", {"origin": "seed", "seed_id": "demo", "text": "交流自然。"},
                           subject_id="bot:self", scope="shared", shareable="public", said_by="seed")
    db.artifacts.commit(persona, expected_revision=0, op="create", source_ids=())
    for i in range(6):
        key = f"evidence_{i}"
        at = (now - timedelta(days=i, hours=2)).isoformat()
        source = fixture.Source(key, key, host.session, "speaker", "user", "SOURCE_ONLY", at)
        db.sources.append_sources([source])
        candidate = rules.RelationshipCandidate(
            "speaker", rules.RelationshipReason(reason), rules.RelationshipStrength.STRONG,
            key, (key,), host.session, rules.ConversationScope.PRIVATE)
        identity = rules.relationship_event_id(candidate)
        db.relationship_events.record_pending({
            "event_id": identity, "verifier_version": rules.VERIFIER_VERSION,
            "subject_id": "speaker", "reason": reason, "strength": "strong", "scope": "private",
            "event_at": at, "primary_source_id": key, "source_ids": (key,),
        })
        db.relationship_events.decide(identity, rules.VERIFIER_VERSION, "verified")
    if consolidate(db.artifacts, db.sources, db.relationship_events, host.plugin.cache, as_of=now) != 1:
        raise RuntimeError("missing relationship projection")
    host.plugin.cache.load()


async def evaluate(case: Case, fixture, model: LocalChat | None) -> dict:
    async with AsyncExitStack() as stack:
        host = fixture.fixture.FollowupTest()
        host.addCleanup = stack.callback
        host.addAsyncCleanup = stack.push_async_callback
        await host.asyncSetUp()
        host.plugin.cfg["proactive_enabled"] = False
        if case.relation:
            seed_relationship(host, fixture, case.relation)
        event, request = await dialogue.inject(host, fixture, case.first)
        error = model is not None and not await dialogue.reply(host, model, event, request)
        if case.middle:
            host.now += 60
            await host.accept(case.middle)
        host.now += case.hours * 3600
        event, request = await dialogue.inject(host, fixture, case.last, case.public)
        answer = await dialogue.reply(host, model, event, request) if model else None
        return score(case, request.system_prompt, answer, error or answer == "")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=ROOT)
    parser.add_argument("--dry-run", action="store_true")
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
    rows = [asyncio.run(evaluate(case, fixture, model)) for case in CASES]
    corpus = json.dumps([asdict(c) for c in CASES], sort_keys=True)
    errors = sum(row["model_error"] for row in rows)
    print(json.dumps({
        "revision": revision(repo), "production_sha256": production_digest(repo),
        "corpus_sha256": hashlib.sha256(corpus.encode()).hexdigest(),
        "evaluator_sha256": hashlib.sha256(Path(__file__).read_bytes() + Path(dialogue.__file__).read_bytes()
                                            + Path(inspect.getfile(LocalChat)).read_bytes()).hexdigest(),
        "model": args.model if model else None, "temperature": 0, "max_tokens": dialogue.MAX_TOKENS,
        "total": len(rows), "program_passed": sum(row["program_passed"] for row in rows),
        "model_passed": sum(row["model_passed"] for row in rows) if model else None,
        "model_errors": errors, "rows": rows,
    }, indent=2))
    return int(bool(errors))


if __name__ == "__main__":
    sys.exit(main())
