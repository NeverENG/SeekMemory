"""Replay real attention decisions with a fixed clock and no host or model.

以固定时钟重放实际注意力决策，不接入宿主或模型。
"""

from __future__ import annotations

from app.runtime import AgentRuntime, InMemoryStateStore, RuntimeInput, WakeAction

from .cases import ACTIONS, Suite, TimingCase

_START = 1_700_000_000.0
_PROFILES = (("always_reply", None), ("runtime_no_wait", 0), ("runtime_wait_4s", 4))


def _replay(case: TimingCase, wait_seconds: int) -> tuple[str, str]:
    store = InMemoryStateStore()
    runtime = AgentRuntime(store, wait_seconds=wait_seconds)
    session = "synthetic-conversation"
    for index, turn in enumerate(case.turns, 1):
        now = _START + index
        receipt = runtime.accept_user(RuntimeInput(
            session_id=session, text=turn.text, speaker_id=turn.speaker,
            event_time=now, received_at=now, private=case.scene == "private",
            scene=case.scene, addressed=turn.addressed, role="owner" if turn.owner else "member",
        ), now=now)
        if index < len(case.turns):
            if receipt.decision.action is WakeAction.REPLY:
                # Acknowledge earlier immediate replies; only the final turn is scored.
                # 确认前文中即时回复已交付；仅计分最后一条消息。
                runtime.mark_delivered(session, now, read_through_seq=receipt.read_through_seq)
            continue
        decision = receipt.decision
        if decision.action is WakeAction.REPLY:
            return "reply", decision.reason
        if decision.action in (WakeAction.WAIT, WakeAction.OBSERVE) and store.get(session).wait_until > now:
            return "wait", decision.reason
        return "quiet", decision.reason
    raise ValueError("a timing case needs a probe")


def _run_profile(suite: Suite, name: str, wait_seconds: int | None) -> dict:
    rows = []
    confusion = {expected: dict.fromkeys(ACTIONS, 0) for expected in ACTIONS}
    for case in suite.timing:
        action, reason = ("reply", "control") if wait_seconds is None else _replay(case, wait_seconds)
        confusion[case.expected][action] += 1
        rows.append({
            "id": case.id, "scene": case.scene, "expected": case.expected, "rubric": case.rubric,
            "action": action, "reason": reason, "correct": action == case.expected,
        })
    return {
        "profile": name, "wait_seconds": wait_seconds,
        "passed": sum(row["correct"] for row in rows), "total": len(rows), "confusion": confusion,
        "missed_replies": confusion["reply"]["quiet"] + confusion["reply"]["wait"],
        "unwanted_immediate": confusion["wait"]["reply"] + confusion["quiet"]["reply"],
        "unwanted_scheduled": confusion["quiet"]["wait"],
        "cases": rows,
    }


def run_timing(suite: Suite) -> dict:
    """Compare the same fixed cases under three profiles / 用三种配置比较同一批固定场景。"""
    return {
        "suite": suite.name, "suite_digest": suite.digest, "track": "timing",
        "profiles": [_run_profile(suite, *profile) for profile in _PROFILES],
    }
