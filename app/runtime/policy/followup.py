"""Recognize explicit, bounded follow-up requests without retaining user text."""

from __future__ import annotations

from dataclasses import dataclass
import re


@dataclass(frozen=True)
class Followup:
    delay: float
    message: str


_REQUEST = re.compile(
    r"^(?:请|麻烦你|帮我)?(?:(?P<count>[1-9][0-9]{0,3})(?P<unit>分钟|小时|天)后|"
    r"(?P<when>明天|后天|稍后|晚点|一会儿后|半小时后))[，,]?(?:请|记得|帮我)?"
    r"(?P<action>提醒|问问|问一下|关心一下)我(?:的)?(?:去|要)?"
    r"(?P<topic>面试|考试|复诊|带钥匙|取快递|开会|喝水|交作业|答辩|比赛)"
    r"(?:怎么样|结果|情况|的情况|顺不顺利)?(?:吧|哦|呀)?[。！!]*$"
)
_STOP = re.compile(
    r"取消|不用|无需|不要|不必|别再|别提醒|别问|别打扰|不想聊|算了|已完成|完成了|"
    r"已经[^。]{0,32}(?:了|完|结束)|结束了|办完了|处理好了|做完了|搞定了|考完了|面试完了|取到了"
)
_DIRECTIVE = re.compile(r"提醒|问问我|问一下我|关心一下我")
_UNITS = {"分钟": 60, "小时": 3600, "天": 86400}
_WHEN = {"明天": 86400, "后天": 172800, "半小时后": 1800}


def requested_followup(text: str) -> Followup | None:
    """Only accept complete requests. Render outgoing text from a closed vocabulary."""
    match = _REQUEST.fullmatch("".join(text.split()))
    if match is None:
        return None
    count = match["count"]
    seconds = int(count) * _UNITS[match["unit"]] if count else _WHEN.get(match["when"], 0)
    if seconds > 7 * 86400:
        return None
    topic = match["topic"]
    if topic == "复诊":
        message = ("按你之前的约定，来提醒你一下。" if match["action"] == "提醒"
                   else "你之前说的那件事还顺利吗？想说的话我在。")
    elif match["action"] == "提醒":
        message = f"按你之前的约定，提醒你一下，别忘了{topic}。"
    else:
        message = f"之前说的{topic}怎么样了？想聊的话我在。"
    return Followup(seconds, message)


def followup_delay(text: str, *, idle_seconds: float) -> float | None:
    """Return a delay bounded by the idle floor, or disarm unsupported and closed topics."""
    request = requested_followup(text)
    if request is not None:
        return max(request.delay, idle_seconds)
    if _STOP.search(text) or _DIRECTIVE.search(text):
        return None
    return idle_seconds
