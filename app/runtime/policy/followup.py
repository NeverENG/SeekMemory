"""Recognize explicit, bounded follow-up requests without retaining user text."""

from __future__ import annotations

from dataclasses import dataclass
import re

try:
    from ....core.domain.social.turn_boundary import TEMPORARY_PAUSE
except ImportError:  # Standalone app package
    from core.domain.social.turn_boundary import TEMPORARY_PAUSE


@dataclass(frozen=True)
class Followup:
    delay: float
    message: str
    topic: str
    check_in: bool = False


_REQUEST = re.compile(
    r"^(?:请|麻烦你|帮我)?(?:(?P<count>[1-9][0-9]{0,3}|[一二三四五六七八九两]|"
    r"[二三四五六七八九]?十[一二三四五六七八九]?)(?P<unit>分钟|个?小时|天)后|"
    r"(?P<when>明天|后天|稍后|晚点|一会儿后|半小时后))[，,]?(?:请|记得|帮我)?(?:再)?"
    r"(?P<action>提醒|问问|问一下|关心一下)我(?:的)?(?:去|要)?"
    r"(?P<topic>面试|考试|复诊|带钥匙|取快递|开会|喝水|交作业|答辩|比赛)"
    r"(?:怎么样|结果|情况|的情况|顺不顺利)?(?:吧|哦|呀)?[。！!]*$"
)
_STOP = re.compile(
    r"取消|不用|无需|不要|不必|别再|别提醒|别问|别打扰|不想聊|算了|已完成|完成了|"
    r"已经[^。]{0,32}(?:了|完|结束)|结束了|办完了|处理好了|做完了|搞定了|考完了|面试完了|取到了"
)
# Only idle conversation stops here. Explicit appointments use closed_topics.
_SIGNOFF = re.compile(
    r"(?:晚安|(?:我)?(?:先|要|先去|去)?睡(?:觉)?了(?:[，, ]+晚安)?|再见|拜拜|明天见|回头聊|"
    r"(?:那[，, ]*)?(?:我们|咱们)?(?:今天|今晚)?(?:就)?(?:先)?(?:不聊了|聊到这[里儿]?|到这[里儿]?|到此为止)|"
    r"(?:回头|以后|下次|改天|晚点)再聊)(?:啊|呀|啦|吧|了)?[。！!～~]*"
)
_DIRECTIVE = re.compile(r"提醒|问问我|问一下我|关心一下我")
_UNITS = {"分钟": 60, "小时": 3600, "个小时": 3600, "天": 86400}
_DIGITS = {digit: i for i, digit in enumerate("零一二三四五六七八九")}
_DIGITS["两"] = 2
_WHEN = {"明天": 86400, "后天": 172800, "半小时后": 1800}


# Keep appointment topics fixed. No free-form context is copied into a notification.
_REMIND = {
    "喝水": "有空就喝水歇一下吧。",
    "带钥匙": "出门前记得带钥匙。",
    "取快递": "有空记得去取快递。",
    "交作业": "提醒一下，记得交作业。",
    "开会": "你让我提醒你开会，记得看下时间。",
    "复诊": "按你之前的约定，来提醒你一下。",
}
_CHECK_IN = {
    "面试": "之前提到的面试怎么样了？想聊的话我在。",
    "考试": "考试还顺利吗？有空再聊就好。",
    "比赛": "比赛怎么样了？想说的话我在听。",
    "答辩": "之前说的答辩进展如何？不着急回。",
    "复诊": "你之前说的那件事还顺利吗？想说的话我在。",
}


def _count(value: str) -> int:
    if value.isascii():
        return int(value)
    tens, sep, units = value.partition("十")
    if not sep:
        return _DIGITS[value]
    return 10 * _DIGITS.get(tens, 1) + _DIGITS.get(units, 0)


def requested_followup(text: str) -> Followup | None:
    """Only accept complete requests. Render outgoing text from a closed vocabulary."""
    match = _REQUEST.fullmatch("".join(text.split()))
    if match is None:
        return None
    count = match["count"]
    seconds = _count(count) * _UNITS[match["unit"]] if count else _WHEN.get(match["when"], 0)
    if seconds > 7 * 86400:
        return None
    topic = match["topic"]
    if match["action"] == "提醒":
        message = _REMIND.get(topic, f"你让我提醒你{topic}，记得留好时间。")
    else:
        message = _CHECK_IN.get(topic, f"之前说的{topic}怎么样了？想聊的话我在。")
    return Followup(seconds, message, topic, match["action"] != "提醒")


def followup_delay(text: str, *, idle_seconds: float) -> float | None:
    """Return a delay bounded by the idle floor, or disarm unsupported and closed topics."""
    request = requested_followup(text)
    if request is not None:
        return max(request.delay, idle_seconds)
    line = text.strip()
    if TEMPORARY_PAUSE.fullmatch(line) or _SIGNOFF.fullmatch(line):
        return None
    if _STOP.search(text) or _DIRECTIVE.search(text):
        return None
    return idle_seconds


_ALIASES = {
    "面试": "面试", "考试": "考试|考完", "复诊": "复诊", "带钥匙": "钥匙",
    "取快递": "快递", "开会": "开会|会议|会开完", "喝水": "喝水|喝完水|喝过水|喝了水|水喝",
    "交作业": "作业", "答辩": "答辩", "比赛": "比赛",
}
_CANCEL = re.compile(r"取消|(?:不用|别|不必|无需|不要)再?(?:提醒|问|关心|提起|提(?!交|前|醒))|别打扰|不想再?聊|保密")
_DONE = re.compile(
    r"改期|延期|推迟|通过了|完成了|已完成|结束了|完了|取到了|拿到了|搞定了|喝完水了|喝过水了|喝了水|交了|带了|"
    r"已.{0,10}(?:结束|完成|取|喝|交|带)"
)
_ALL = re.compile(
    r"(?:请|帮我)?(?:取消(?:所有|全部)?的?(?:提醒|问候|关心|预约|约定)?|"
    r"(?:暂时|先)?(?:不要|不用|别|无需|不必)再?(?:提醒|问|关心|打扰)我?了?|不想聊了?)[。！!]*"
)


def declines_one_check_in(text: str) -> bool:
    """A topic-free refusal to discuss one item does not cancel concrete reminders."""
    return bool(re.fullmatch(r"(?:请)?这件事(?:别|不要|不用)再?(?:问|提)了?[。！!]*", "".join(text.split())))


def closed_topics(text: str) -> set[str] | None:
    """None cancels all. Unrelated completion or negated completion preserves other requests."""
    line = "".join(text.split())
    if _ALL.fullmatch(line):
        return None
    if declines_one_check_in(line):
        # The queue narrows these candidates to a single unambiguous check-in.
        return set(_ALIASES)
    closed = set()
    for clause in re.split(r"[，,。；;！!]", line):
        if re.search(r"如果|要是|[?？吗]|(?:别|不|不要|不用|没|没有|未|无需|不必)取消", clause):
            continue
        negated = re.search(r"没|未|还不|不(?:会|用|需|打算)?(?:改期|延期|推迟)", clause)
        if _CANCEL.search(clause) or (_DONE.search(clause) and not negated):
            closed.update(topic for topic, pattern in _ALIASES.items() if re.search(pattern, clause))
    return closed
