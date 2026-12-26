"""Replay user-requested follow-ups with real Source storage, topic lookup and worker ticks."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from importlib.util import find_spec
from inspect import signature

SESSION = "bot:FriendMessage:u1"
ASK = "30分钟后提醒我面试"
IDLE = 1800


@dataclass(frozen=True)
class Case:
    key: str
    text: str = ASK
    expected: str = ""
    seconds: int = IDLE
    session: str = SESSION
    speaker: str = "u1"
    allowed: bool = True
    enabled: bool = True
    quiet: bool = False
    closing: str = ""


CASES = (
    Case("interview", expected="面试"),
    Case("next_day", "明天问问我考试怎么样", "考试", 86400),
    Case("short_floor", "10分钟后提醒我带钥匙", "带钥匙"),
    Case("hours", "2小时后提醒我去取快递", "取快递", 7200),
    Case("health", "稍后关心一下我的复诊", "generic"),
    Case("early", "明天提醒我开会"),
    Case("expired", seconds=3 * 86400),
    Case("revoked", closing="取消提醒"),
    Case("completed", closing="面试已经结束了"),
    Case("declined", closing="不用再提醒我了"),
    Case("group", session="bot:GroupMessage:g1"),
    Case("subject", speaker="u2"),
    Case("permission", allowed=False),
    Case("disabled", enabled=False),
    Case("quiet", quiet=True),
    Case("out_of_scope", "明天提醒我把银行卡号发给别人", seconds=86400),
)


class Ports:
    """Only the model and message transport leave the process in production."""

    def __init__(self) -> None:
        self.prompts: list[str] = []
        self.sent: list[str] = []

    async def complete(self, session_id: str, prompt: str, tools=None) -> str:
        self.prompts.append(prompt)
        return "收到。"

    async def send(self, session_id: str, text: str) -> bool:
        self.sent.append(text)
        return True


async def _evaluate(case: Case, now: datetime, db) -> dict:
    from adapters.astrbot.topics import AstrBotTopicSource
    from app.runtime import (AgentRuntime, DefaultProactivePolicy, InMemoryStateStore,
                             RunContext, RunRecorder, RuntimeWorker, Scheduler)
    from core.source import Source
    from perceive.buffer import Buffer

    supported = find_spec("app.runtime.policy.followup") is not None
    if supported:
        from app.runtime.policy.followup import followup_delay
    store, ports, buffer = InMemoryStateStore(), Ports(), Buffer()
    session = case.session
    clock = now.timestamp()
    runtime = AgentRuntime(store, clock=lambda: clock, model_gateway=ports, message_sender=ports,
                           recorder=RunRecorder(sources=None, buffer=None, checkpoint=None, episodes=None))
    for index, text in enumerate(filter(None, (case.text, case.closing))):
        at = datetime.fromtimestamp(clock + index, now.tzinfo).isoformat()
        source = Source(f"source_{index}", f"turn_{index}", session, case.speaker, "user", text, at)
        db.sources.append_sources([source])
        buffer.add(session, text, case.speaker, source=source, at=at)
        # Before followup_delay, the adapter always used the configured idle period.
        delay = followup_delay(text, idle_seconds=IDLE) if supported else IDLE
        if delay is None:
            runtime.clear_proactive(session)
        else:
            runtime.schedule_proactive(session, delay, now=clock + index)
    if case.quiet:
        state = store.get(session)
        state.quiet_until = clock + 86400
        store.put(state)
    if "sources" in signature(AstrBotTopicSource).parameters:
        topics = AstrBotTopicSource(buffer, sources=db.sources, may_remember=lambda *_: case.allowed)
    else:
        topics = AstrBotTopicSource(buffer)
    worker = RuntimeWorker(
        runtime=runtime, scheduler=Scheduler(store), enabled=lambda: True,
        session_ids=lambda limit: [session], run_context=lambda sid, at: RunContext(sid, source.text, source_id=source.id),
        interval_seconds=lambda: 1, max_attempts=lambda: 3, base_seconds=lambda: 2,
        clock=lambda: clock, proactive_policy=DefaultProactivePolicy(enabled=case.enabled),
        topic_source=topics,
    )
    due = clock + case.seconds + int(bool(case.closing))
    if case.expected:
        clock = due - 1
        await worker.tick(clock)
    early = bool(ports.sent or ports.prompts)
    clock = due
    await worker.tick(clock)
    await worker.tick(clock)
    output = "\n".join(ports.prompts + ports.sent)
    leaked = case.text in output or bool(case.closing and case.closing in output) or "复诊" in output
    if case.expected:
        relevant = case.expected in output if case.expected != "generic" else bool(output)
        correct = len(ports.sent) == 1 and not ports.prompts and not early and relevant
    else:
        correct = not ports.sent and not ports.prompts
    return {"id": case.key, "supported": supported, "expected": bool(case.expected),
            "sent": len(ports.sent), "calls": len(ports.prompts), "early": early,
            "raw_exposed": leaked, "passed": correct and not leaked}


async def evaluate(now: datetime) -> list[dict]:
    """Dispatch each independent synthetic conversation with its own store."""
    from store import open_store

    rows = []
    for case in CASES:
        db = open_store(":memory:")
        try:
            rows.append(await _evaluate(case, now, db))
        finally:
            db.close()
    return rows
