"""Named personal goals, derived only from explicit first-person statements."""

from __future__ import annotations

from enum import Enum
import re


GOALS = ("练琴", "画画", "练字", "学车", "学英语", "跑步", "游泳", "读书")


class GoalStep(Enum):
    INTENT = "当时想开始"
    STARTED = "当时刚开始"
    KEEPING = "上次聊到时还在坚持"


_PERIOD = r"(?:[一二两三四五六七八九十]{1,2}|[1-9][0-9]?)(?:天|周|个月)"
_END = r"(?:了|啦)?[。！!]*"


def goal_step(line: str, topic: str) -> GoalStep | None:
    """Neither a duration nor today's status can be inferred from an old turn."""
    if topic not in GOALS or len(line) > 40:
        return None
    if re.fullmatch(rf"我(?:决定|想|打算|准备|计划)开始(?:坚持)?{topic}{_END}", line):
        return GoalStep.INTENT
    if re.fullmatch(rf"我(?:今天|这周|最近)?(?:刚刚|刚)?开始{topic}{_END}", line):
        return GoalStep.STARTED
    if re.fullmatch(
        rf"我(?:(?:最近|现在)?(?:还在坚持|一直在坚持){topic}|"
        rf"(?:已经)?坚持{topic}(?:了)?{_PERIOD}|{topic}坚持了{_PERIOD}){_END}", line
    ):
        return GoalStep.KEEPING
    return None


def goal_hint(topic: str, period: str, newest_first: list[GoalStep]) -> str:
    """Require one beginning and a consistent sequence, never two competing starts."""
    if topic not in GOALS or period not in ("上周", "上个月") or not newest_first:
        return ""
    steps = list(reversed(newest_first))
    if steps[0] == GoalStep.KEEPING:
        return ""
    rest = steps[1:]
    if steps[0] == GoalStep.INTENT and rest and rest[0] == GoalStep.STARTED:
        rest = rest[1:]
    if any(step != GoalStep.KEEPING for step in rest):
        return ""
    step = newest_first[0]
    example = {
        GoalStep.INTENT: f"上次你说想开始{topic}，后来有机会试试吗？",
        GoalStep.STARTED: f"上次你刚开始{topic}，后来感觉怎么样？",
        GoalStep.KEEPING: f"上次你说还在坚持{topic}，后来怎么样了？",
    }[step]
    return (f"【跨天续聊】对方想接着聊{period}的{topic}，{step.value}{topic}。"
            f"只承接当时的状态，例句：“{example}”"
            "用自己的话简短问一次，不补充感受、作品或成果，不假定现状、推算时长或催促打卡。")
