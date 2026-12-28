"""Narrow assertion grammar for writes. Recall can group related but distinct fields.

写入只认明确的同一属性，召回时相关的字段未必可互相修改。
"""
from __future__ import annotations

import re


_ACTOR = r"(?:用户|主人|本人|我|他|她)(?:自己)?"
_CURRENT = r"(?:(?:目前|现在|如今|当前)的?)?"
_LABEL = r"(?:是|为|[：:])"
_PREFIXES = {
    "occupation": rf"{_ACTOR}{_CURRENT}(?:的?职业{_LABEL}|是|从事|担任|现任)(?:一名|一位|一个)?",
    "origin": rf"{_ACTOR}(?:的?籍贯(?:是|为|在|[：:])|来自)",
    "name": rf"{_ACTOR}{_CURRENT}(?:的?(?:姓名|名字|本名|真名){_LABEL}|叫做?|名叫|名为)",
}
_NAME = re.compile(r"(?:[\u4e00-\u9fff]{1,16}|[A-Za-z]{1,16}|[\u4e00-\u9fffA-Za-z]+(?:·[\u4e00-\u9fffA-Za-z]+)+)")
# In “我叫…”, a two-character addressee followed by an activity is
# indistinguishable from many four-character names. Ask for a labelled name.
_CALL = re.compile(r"[\u4e00-\u9fff]{2,3}")
_ACTION = re.compile(
    r"[来去帮给送拿接喊买找带吃喝做陪等看了他她你我]|联系|出门|说话|走开|"
    r"^..[跑走读唱跳坐站睡说回打停写下上开关]|爸爸|妈妈|爸妈|老师|同学|快递|奶茶|辆车"
)
_TASK = re.compile(r"帮忙|送餐|开门|关门|唱歌|跑步|读书|买菜|接人|上班|回家|起床|下楼|打车|吃饭|起立|坐下|停车|出去|进来")


def safe_value(field: str, value: str, *, bare_call: bool = False) -> bool:
    """Keep explicit labels separate from the ambiguous verb in “我叫…”."""
    if field in ("occupation", "origin"):
        return not re.search(r"以前|原来|曾经|之前|过去|出生|生于|曾任|前任|^位|^一位", value)
    if field != "name":
        return True
    if not _NAME.fullmatch(value) or _TASK.search(value):
        return False
    if bare_call and re.fullmatch(r"[\u4e00-\u9fff]+", value):
        return bool(_CALL.fullmatch(value) and not _ACTION.search(value))
    return True


def asserts_current(text: str, field: str, value: str) -> bool:
    """Require a complete current fact, excluding old jobs, aliases and birthplace."""
    line = text.strip().rstrip("。！!")
    if not safe_value(field, value, bare_call=line.startswith("我叫")):
        return False
    if field == "origin" and re.fullmatch(_ACTOR + "是" + re.escape(value) + "人", line):
        return True
    return bool(re.fullmatch(_PREFIXES[field] + re.escape(value), line))
