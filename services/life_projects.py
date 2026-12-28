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
    r"禁止(?:再)?(?:提|聊|说|问)|(?:刚才|刚刚|上次|这件事|那件事).{0,18}清除|"
    r"当.{0,4}没(?:说|发生)|忘了(?:上次|它|这件事|那件事|刚才|刚刚|前面|上面)|"
    r"(?:请|麻烦|你就|刚才|刚刚|刚说|前面|上面|这件事|那件事|这段|那段|把).{0,18}忘了(?:吧|啦|啊|好吗)?[。！？!?～~]*$"
)
_CLOSED = re.compile(
    r"退稿|没选上|过审了|未入选|终止|中止|撤稿|停办|停工|结项|叫停|完结|收尾|被砍|散伙|不继续|"
    r"(?:项目|这事|这件事|那件事).{0,8}退出|退出.{0,4}项目"
)
_RESPONSE = re.compile(
    r"批注|(?:评审|主编|编辑|老师).{0,8}(?:建议|回信|意见)|"
    r"(?:要求|让).{0,12}(?:交第.{1,2}版|修改.{0,8}交|交修改稿)|"
    r"(?:收到|拿到|得到|等到|给出|发来|给了|发了|提供了|提出了|递交了|回复了|给我).{0,16}(?:反馈|意见|回复|答复|评价|建议)|"
    r"(?:反馈|意见|答复|回复|评语).{0,8}(?:到了|来了|出来了|到手|发过来|收到了|等到)|"
    r"(?:编辑|老师|评审|评委|对方|那边).{0,8}(?:回信|回了|回复了|给.{0,4}反馈)"
)


def supersedes_project(line: str) -> bool:
    """An explicit withdrawal, closure or result can invalidate a previous milestone."""
    return any(rule.search(line) for rule in (_WITHDRAWAL, _CLOSED, _RESPONSE))


# Exempt only an entire unrelated or non-factual turn. An extra clause
# about a real result, a privacy boundary or an ambiguous subject wins.
_PERSON = r"(?:班上|我的?|我们班的?)?(?:室友|同事|朋友|同学|同桌|姐姐|妹妹|哥哥|弟弟|邻居|同伴|同事们|同学们)"
_END = r"(?:撤稿|停工|结项|终止|叫停|不继续|结束|取消|被砍)了?"
_DETAIL = r"[^，,。！!？?；;我]{0,16}"
_RECEIVED = rf"(?:收到|拿到|得到|等到|接到){_DETAIL}(?:回复|意见|反馈|答复|建议)了?"
_WAIT = r"(?:[，,]我(?:这边)?(?:还没(?:有)?(?:动静|消息)?|还在等|还得继续等))?"
_OTHER = re.compile(
    # A friend who *gives* feedback may be reviewing this user's work.
    # Require that the other person actually received it or ended their work.
    rf"(?:{_PERSON}{_DETAIL}(?:{_RECEIVED}|{_END})"
    rf"|(?:(?:我的?)?(?:另外?(?:那|这)?|别的|其他)(?:一?[份篇个项本])?(?:稿子?|文章|项目|作品|计划)"
    rf"|(?![我这那咱他她你]|之前|现在|昨天|今天|关于|其实|后来)[\u4e00-\u9fffA-Za-z0-9]{{2,16}}这个项目)"
    rf"{_DETAIL}(?:回复|意见|反馈|答复|{_END}))" + _WAIT
)
_NAMED_END = re.compile(
    rf"我的(?P<name>[\u4e00-\u9fffA-Za-z][\u4e00-\u9fffA-Za-z0-9]{{1,15}}?)"
    rf"(?:这个项目)?(?:昨天|今天|上周|已经|刚刚|终于|正式|被|已){{0,3}}{_END}"
)
_GENERIC = re.compile(r"项目|方案|计划|工作|事情|这件|那件|任务|作品|稿子|这个|那个|这次|那次|活动|进度|申请")
_EVENTUAL = re.compile(
    r"(?:(?:要是|如果|假如|万一)[^，,。！？；;]{0,18}(?:[，,](?:那)?我?(?:可能)?就?)?"
    r"|我?(?:也许|可能|打算|考虑|在考虑)(?:会|要不要|就)?)"
    r"(?:我|这个项目)?(?:被砍|撤稿|停工|终止|不继续|取消)(?:了)?(?:怎么办|会怎样|呢)?"
)
_NEGATED = re.compile(
    r"(?:我|这个项目|项目)?(?:目前|暂时|还|并)?没(?:有)?"
    r"(?:(?:收到|拿到|等到)(?:对方|他们|老师|主编)?的?(?:意见|回复|答复|反馈)|撤稿|终止|停工|取消)"
)


def unrelated_update(line: str) -> bool:
    """Recognize limited counterevidence, never opt out of an explicit stop."""
    text = line.rstrip("。！？!?～~…").rstrip("呢啊呀啦哦吧嘛哈哟").rstrip("，,")
    if len(text) > 64 or _WITHDRAWAL.search(text):
        return False
    if re.search(r"转达|转告|告诉|(?<!小)说|(?<!要)不要|别再|保密|忘记|不提|不聊|删|打住|隐私|不再|不想", text):
        return False
    if _OTHER.fullmatch(text) or _EVENTUAL.fullmatch(text) or _NEGATED.fullmatch(text):
        return True
    # The caller has already excluded any mention of the current title.
    named = _NAMED_END.fullmatch(text)
    return bool(named and not _GENERIC.search(named["name"]))


_RECAP = {
    _Step.HALF: "进度到了一半", _Step.DRAFT: "初稿已经完成", _Step.TEST: "进入了测试阶段",
    _Step.SUBMIT: "已经提交", _Step.FEEDBACK: "还在等待反馈", _Step.BLOCK: "遇到了瓶颈",
}


@dataclass(frozen=True)
class Project:
    topic: str
    # Unqualified cancellations may refer to the project, even without its name.
    mentions = re.compile(
        r"放弃|作废|暂停|搁置|放下了|不做了|不办了|不写了|停了|停掉|黄了|没戏了|撤回|改名|"
        r"(?:收到|拿到|得到)了?反馈|反馈(?:来了|到了|出来了)|交完了|不弄了|不干了|放一放|暂缓|告吹"
    )

    @staticmethod
    def denies_result(line: str) -> bool:
        """Do not re-ask for a result the speaker already said was missing."""
        return bool(re.search(r"没(?:有)?(?:收到|拿到|等到)", line))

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

    def hint(self, target: str, period: str, updates: list[int], *, recap: bool = False,
             avoid_repeat: bool = False) -> str:
        """Accept chronological progress. A blocker is a detour, never proof of recovery."""
        path = [step for step in updates if step != _Step.BLOCK]
        if (not updates or len(set(updates)) != len(updates)
                or any(a <= b for a, b in zip(path, path[1:]))):
            return ""
        if recap:
            return (f"【跨天续聊】对方问之前聊到哪里。只用过去时简短回答：{period}你说{_RECAP[_Step(updates[0])]}。"
                    "不编造作品内容或之后的进展，不追问。")
        if avoid_repeat and updates[0] == _Step.FEEDBACK:
            return (f"【跨天续聊】{period}这件事还在等反馈。不要再问结果，也不要猜测新进度。"
                    "只轻轻接住这个话题，比如“嗯，那次还在等消息，你接着说。”")
        question = _QUESTIONS[_Step(updates[0])]
        return (f"【跨天续聊】对方想接着聊{period}提过的这件事。只承接当时的进度，"
                f"用口语轻轻问一句，例如“{question}”不要猜测当前状态、结果或感受，不催促、不给建议。")
