"""Named personal goals, derived only from explicit first-person statements."""

from __future__ import annotations

from enum import Enum
import re


GOALS = ("练琴", "画画", "练字", "学车", "学英语", "跑步", "游泳", "读书")


class GoalStep(Enum):
    INTENT = "当时想开始"
    STARTED = "当时刚开始"
    KEEPING = "上次聊到时还在坚持"
    PAUSED = "当时暂停了"
    RESUMED = "当时重新开始了"


# A pause presupposes activity. Only an explicit restart ends a pause.
_NEXT = {
    GoalStep.INTENT: (GoalStep.STARTED, GoalStep.KEEPING),
    GoalStep.STARTED: (GoalStep.KEEPING, GoalStep.PAUSED),
    GoalStep.KEEPING: (GoalStep.KEEPING, GoalStep.PAUSED),
    GoalStep.PAUSED: (GoalStep.RESUMED,),
    GoalStep.RESUMED: (GoalStep.KEEPING, GoalStep.PAUSED),
}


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
    # An emphatic start needs an explicit completed change, not a future plan.
    # “正式开始”也可用于预告，须有本人已经开始的明确语气。
    if re.fullmatch(rf"我(?:今天|这周|最近)?(?:终于|总算|正式)开始{topic}(?:了|啦)[。！!]*", line):
        return GoalStep.STARTED
    # Keep the start alone. A past feeling must not influence a later return.
    # 只提取起步阶段，不把旧感受带到跨周、跨月续聊。
    if re.fullmatch(
        rf"我(?:今天|这周|最近)?(?:刚刚|刚|终于|总算|正式)?开始{topic}(?:了|啦)[，,]"
        r"(?:心里)?(?:有点|有一点|有些|挺|很)(?:紧张|忐忑|开心|期待)(?:的)?[。！!]*", line
    ):
        return GoalStep.STARTED
    # Require an explicit temporary qualifier. Bare “放下” can mean giving up.
    # 单说“放下”也可能是放弃，只接纳明确的临时停顿。
    if re.fullmatch(
        rf"我(?:最近|这周|今天)?(?:(?:暂时|先)把{topic}(?:这件事)?|"
        rf"把{topic}(?:这件事)?(?:暂时|先))(?:放下|搁置)(?:了|啦)[。！!]*", line
    ):
        return GoalStep.PAUSED
    if re.fullmatch(
        rf"我(?:最近|这周|今天)?(?:又|重新)?把{topic}(?:这件事)?(?:重新|又)?捡起来(?:了|啦)[。！!]*", line
    ):
        return GoalStep.RESUMED
    if re.fullmatch(rf"我(?:最近|这段时间|这阵子)(?:每天都在|一直在){topic}{_END}", line):
        return GoalStep.KEEPING
    if re.fullmatch(rf"我(?:最近|这周|今天)?(?:暂时|先)?暂停了?{topic}{_END}", line):
        return GoalStep.PAUSED
    if re.fullmatch(rf"我(?:最近|这周|今天)?(?:重新|又)开始{topic}{_END}", line):
        return GoalStep.RESUMED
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
    if steps[0] not in (GoalStep.INTENT, GoalStep.STARTED):
        return ""
    if any(new not in _NEXT[old] for old, new in zip(steps, steps[1:])):
        return ""
    step = newest_first[0]
    if step == GoalStep.PAUSED:
        # A validated pause has a predecessor. Keep only that adjacent step.
        # 合法暂停一定有前序阶段，只承接相邻的一步。
        example = {
            GoalStep.STARTED: f"上次你说先暂停{topic}，我听你慢慢说。",
            GoalStep.KEEPING: f"我记得你之前在坚持{topic}，后来暂停了。你慢慢讲。",
            GoalStep.RESUMED: f"那时你重新开始{topic}，后来先暂停了。慢慢说，我在听。",
        }[steps[-2]]
        return (f"【跨天续聊】对方想聊{period}的{topic}，当时暂停了。"
                f"按时间顺序轻轻接住，例如“{example}”只用陈述句，不追问原因，不催促恢复，"
                "不评价、不推算时长、不假定现在的状态。")
    if step == GoalStep.RESUMED:
        return (f"【跨天续聊】对方想聊{period}的{topic}，当时重新开始了。"
                f"用一个简短的问句，问对方那时重新开始{topic}的感受。"
                "不追问原因，不假定现状、感受、成果或持续时长。")
    if step == GoalStep.STARTED:
        return (f"【跨天续聊】对方想接着聊{period}的{topic}，当时刚开始{topic}。"
                "从这件事刚起步时的体验聊起。用自然的口语简短问一次，给对方留出讲述的空间。"
                "沿用对方的活动名称，不推断是初学者，不补充细节或成果，不推测目前状态。")
    example = {
        GoalStep.INTENT: f"上次你说想开始{topic}，后来有机会试试吗？",
        GoalStep.KEEPING: f"上次你说还在坚持{topic}，后来怎么样了？",
    }[step]
    return (f"【跨天续聊】对方想接着聊{period}的{topic}，{step.value}{topic}。"
            f"只承接当时的状态，例句：“{example}”"
            "用自己的话简短问一次，不补充感受、作品或成果，不假定现状、推算时长或催促打卡。")
