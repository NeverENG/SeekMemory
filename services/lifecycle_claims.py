"""Compare narrowly grounded assertions. Timing comes from what the owner actually said."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
import re

from .memory_quality import _claim, _normalize

_PAST = {"以前", "之前", "过去", "曾经", "原来"}
_PERSON = re.compile(r"(我|用户|主人|本人|他|她)(以前|之前|过去|曾经|原来|现在|目前|如今|最近|已经)?(.+)")
_PREFERENCE = re.compile(
    r"(最喜欢|更喜欢|改为喜欢|改成喜欢|又开始喜欢|重新喜欢|不怎么喜欢|不太喜欢|不再喜欢|不喜欢|讨厌|喜欢|爱|偏好|改)"
    r"(喝|吃|听|看|玩|读|穿|用)?([\u4e00-\u9fffA-Za-z0-9·]{1,16})"
)
_AMBIGUOUS = re.compile(
    r"可能|假如|应该|据说|大概|好像|也许|如果|或者|他|她|你|我们|别人|朋友|有时|偶尔|其实|"
    r"不确定|不知道|没有|不要|从不|想要|打算|将来|也喜欢|还喜欢|又喜欢|同时|尤其|的话|不是|么|怎么|什么|以及|还有|和|但|还是|吗|呢|吧|嘛|[，,。！？?!；;]"
)


@dataclass(frozen=True, repr=False)
class Claim:
    slot: str
    value: str
    polarity: int = 0
    period: str = ""
    emphasis: str = ""
    softened: bool = False


def _read(text: str, *, source: bool) -> Claim | None:
    text = _normalize(text)
    person = _PERSON.fullmatch(text)
    if not person or (source and person[1] != "我"):
        return None
    body = person[3].removesuffix("了")
    if _AMBIGUOUS.search(body.removeprefix("不怎么喜欢")):
        return None
    era = ("past" if person[2] in _PAST else "present") if person[2] else ""
    if pref := _PREFERENCE.fullmatch(body):
        mode, verb, value = pref.groups()
        if not verb and (mode == "改" or value[0] in "喝吃听看玩读穿用"):
            return None
        softened = mode in ("不怎么喜欢", "不太喜欢")
        polarity = -1 if mode in ("不再喜欢", "不喜欢", "讨厌") else 1
        if softened:
            polarity = 0
        emphasis = {"最喜欢": "favorite", "更喜欢": "prefer", "改": "switch",
                    "又开始喜欢": "return", "重新喜欢": "return",
                    "改为喜欢": "switch", "改成喜欢": "switch", "不再喜欢": "switch"}.get(mode, "")
        return Claim("preference:" + (verb or ""), value, polarity, era, emphasis, softened)
    if person[2] == "已经":
        return None
    field = _claim("我" + body, source=True)
    if field and field.field == "birthday":
        try:
            date(2000, *map(int, field.value.split("-")))
        except ValueError:
            return None
    if field and field.field in {"name", "birthday", "birthplace", "origin", "occupation"}:
        return Claim(field.field, field.value, period=era)
    return None


def grounded(text: str, original: str) -> Claim | None:
    """Do not promote a label or an extract to evidence of time or preference strength."""
    stored, said = _read(text, source=False), _read(original, source=True)
    if not stored or not said:
        return None
    if (stored.slot != said.slot or stored.value != said.value or stored.polarity != said.polarity
            or stored.softened != said.softened
            or (stored.period and stored.period != said.period)
            or (stored.emphasis and stored.emphasis != said.emphasis)):
        return None
    return said


def relation(first: Claim, later: Claim, *, distinct_days: bool) -> str:
    """The caller has established order and the same slot for both statements."""
    if first == later and not first.softened and not first.period and first.emphasis not in ("switch", "return"):
        return "similar"
    if not distinct_days or later.period == "past":
        return ""
    if first.softened or later.softened:
        # Reduced enthusiasm is not rejection and cannot establish a switch.
        if first.value == later.value and max(first.polarity, later.polarity) > 0:
            return "preference"
        return ""
    if not first.polarity:
        if first.period == "past" or first.value == later.value:
            return ""
        return "conflict"
    if first.value == later.value:
        return "preference" if first.polarity != later.polarity else ""
    if first.slot != "preference:" and first.polarity == later.polarity == 1 and (
        later.emphasis == "switch" or first.emphasis == later.emphasis == "favorite"
        or (first.period == "past" and later.period == "present")
        or (later.period == "present" and later.emphasis == "prefer")
    ):
        return "preference"
    return ""
