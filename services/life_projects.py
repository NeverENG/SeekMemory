"""Open project names, closed progress vocabulary. Never place user labels in instructions.

项目名只用来匹配同一私聊中的本人陈述，提示只带已核实的进度。
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import IntEnum
import re


class _Step(IntEnum):
    START = 0
    HALF = 1
    DRAFT = 2
    TEST = 3
    SUBMIT = 4
    FEEDBACK = 5
    BLOCK = 6


# Replace only the exact current topic with a sentinel before parsing. No topic
# is interpolated into regexes, cached as a pattern or repeated in the prompt.
_PROGRESS = (
    (_Step.START, r"(?:开始|正在|在|开始了|刚开始)(?:准备|筹备|做|写|开发|制作|设计|策划|创作|搭建)@"),
    (_Step.HALF, r"(?:的@(?:已经)?(?:准备|做|写|画|开发|完成)(?:了|到)一半|(?:已经)?把@(?:做|写|画)到一半)"),
    (_Step.DRAFT, r"(?:把@的初稿(?:写|画|做)好|的@初稿(?:已经)?(?:写好|画好|做好|出炉))"),
    (_Step.TEST, r"的@(?:已经)?(?:进入了?测试阶段|开始测试|正在测试)"),
    (_Step.SUBMIT, r"(?:的@(?:已经|刚刚|刚)提交|(?:已经|刚刚|刚)?提交了@|把@提交了)"),
    (_Step.FEEDBACK, r"(?:的@(?:还在|正在|在)等待?反馈|(?:还在|正在|在)等待?@的反馈)"),
    (_Step.BLOCK, r"(?:的@(?:最近)?(?:遇到(?:了)?瓶颈|卡住了)|(?:做|写|准备|开发)@时遇到了瓶颈)"),
)
_QUESTIONS = {
    _Step.HALF: "上次说进度到了一半，后来怎么样了？",
    _Step.DRAFT: "初稿出来后有什么新进展吗？",
    _Step.TEST: "后来测试得怎么样了？",
    _Step.SUBMIT: "提交之后有新消息吗？",
    _Step.FEEDBACK: "后来收到反馈了吗？",
    _Step.BLOCK: "上次说有点卡住，后来怎么样了？",
}


# For an unnamed later update we can only withhold a stale cue. Never
# assign the result to a specific project or mutate any stored evidence.
_WITHDRAWAL = re.compile(
    r"当.{0,4}没说|忘了(?:它|这件事|那件事|刚才|刚刚|前面|上面)|"
    r"(?:请|麻烦|你就|刚才|刚刚|刚说|前面|上面|这件事|那件事|这段|那段|把).{0,18}忘了(?:吧|啦|啊|好吗)?[。！？!?～~]*$"
)
_CLOSED = re.compile(
    r"终止|中止|撤稿|停办|停工|结项|叫停|完结|收尾|被砍|散伙|不继续|"
    r"(?:项目|这事|这件事|那件事).{0,8}退出|退出.{0,4}项目"
)
_RESPONSE = re.compile(
    r"(?:收到|拿到|得到|等到|给出|发来|给了|发了).{0,16}(?:反馈|意见|回复|答复|评价|修改建议)|"
    r"(?:反馈|意见|答复|回复|评语).{0,8}(?:到了|来了|出来了|到手|发过来|收到了|等到)|"
    r"(?:编辑|老师|评审|评委|对方|那边).{0,8}(?:回信|回了|回复了|给.{0,4}反馈)"
)


def supersedes_project(line: str) -> bool:
    """An explicit withdrawal, closure or result can invalidate a previous milestone."""
    return any(rule.search(line) for rule in (_WITHDRAWAL, _CLOSED, _RESPONSE))


@dataclass(frozen=True)
class Project:
    topic: str
    # Unqualified cancellations may refer to the project, even without its name.
    mentions = re.compile(
        r"放弃|作废|暂停|搁置|放下了|不做了|不办了|不写了|停了|停掉|黄了|没戏了|撤回|改名|"
        r"(?:收到|拿到|得到)了?反馈|反馈(?:来了|到了|出来了)|交完了|不弄了|不干了|放一放|暂缓|告吹"
    )

    def step(self, line: str) -> int | None:
        if self.topic in {"项目", "这件事", "那件事", "这个", "那个", "事情", "话题", "计划", "工作"}:
            return None
        if len(line) > 48 or "@" in line or line.count(self.topic) != 1:
            return None
        masked = line.replace(self.topic, "@")
        for step, pattern in _PROGRESS:
            if re.fullmatch(rf"我(?:最近|现在|今天|这周|目前)?{pattern}(?:了|啦|呢)?[。！!]*", masked):
                return step
        return None

    def hint(self, target: str, period: str, updates: list[int]) -> str:
        """Accept chronological progress. A blocker is a detour, never proof of recovery."""
        path = [step for step in updates if step != _Step.BLOCK]
        if (not updates or len(set(updates)) != len(updates)
                or any(a <= b for a, b in zip(path, path[1:]))):
            return ""
        question = _QUESTIONS[_Step(updates[0])]
        return (f"【跨天续聊】对方想接着聊{period}提过的这件事。只承接当时的进度，"
                f"用口语轻轻问一句，例如“{question}”不要猜测当前状态、结果或感受，不催促、不给建议。")
