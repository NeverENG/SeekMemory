"""Closed-vocabulary updates for a single, explicitly named, disclosed private plan."""

from __future__ import annotations

from enum import Enum
import re


class Stage(Enum):
    PREPARING = 1
    ACTIVE = 2
    WAITING = 3


_TOPICS = frozenset(("面试", "考试", "答辩", "比赛", "搬家", "入职", "演出"))
_WHEN = r"(?:现在|目前|最近|今天|这几天|这段时间)?"
_DOING = r"(?:正在|在|还在|一直在|已经开始|开始)"
_WAIT_TOPICS = frozenset(("面试", "考试", "答辩", "比赛"))
_END = r"(?:了|呢)?[。！!]*"


def progress_stage(text: str, topic: str) -> Stage | None:
    """Recognize standalone first-person reports only. An unmatched mention still blocks resumption."""
    if topic not in _TOPICS or len(text) > 40:
        return None
    line = text.strip()
    if re.fullmatch(rf"我{_WHEN}{_DOING}(?:(?:准备|筹备){topic}|为{topic}做准备){_END}", line):
        return Stage.PREPARING
    if re.fullmatch(rf"(?:我{_WHEN}{_DOING}(?:参加|进行)?{topic}|"
                    rf"我的{topic}{_WHEN}(?:正在|还在|在)进行(?:中)?){_END}", line):
        return Stage.ACTIVE
    if topic in _WAIT_TOPICS and re.fullmatch(
        rf"我{_WHEN}{_DOING}等(?:待)?{topic}的?(?:结果|成绩|消息|通知){_END}", line
    ):
        return Stage.WAITING
    return None


_DESCRIPTION = {
    Stage.PREPARING: "对方还在做准备",
    Stage.ACTIVE: "这件事还在进行中",
    Stage.WAITING: "对方还在等消息",
}


def progress_hint(topic: str, period: str, stages: list[Stage]) -> str:
    """Render only the latest stage of an authorized chain, supplied newest first."""
    if not stages or topic not in _TOPICS or period not in ("上周", "上个月"):
        return ""
    if Stage.WAITING in stages and topic not in _WAIT_TOPICS:
        return ""
    if any(new.value < old.value for new, old in zip(stages, stages[1:])):
        return ""
    state = _DESCRIPTION[stages[0]]
    if stages[0] == Stage.PREPARING:
        return (f"【跨天续聊】对方想接着聊{period}提过的{topic}。上次提起时，{state}。"
                f"用“上次你说在准备{topic}”引出一句近况问候。只问后来怎么样了，不猜现在的状态或结果。")
    if stages[0] == Stage.WAITING:
        return (f"【跨天续聊】{period}聊到{topic}时，{state}。"
                f"用一句话先提起当时在等{topic}的消息，再问后来怎么样了。不要假定现状或结果。")
    return (f"【跨天续聊】对方想接着聊{period}提过的{topic}。最后一次提到这件事时，{state}。"
            f"自然提到“{topic}”和当时的进展，简短问一句后来怎么样了。不要假定现状或结果。")
