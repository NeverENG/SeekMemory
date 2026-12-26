"""Existing query configuration and recent-memory fallback rules; no writes.

既有查询配置及近期记忆回退规则，不执行写入；候选由调用方提供。
"""
from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any

from .intent import is_profile_recall

Conf = Callable[[str, Any], Any]


def _conf_bool(conf: Conf, key: str, default: bool) -> bool:
    """Read existing boolean or string configuration values / 读取既有布尔或字符串配置值。"""
    value = conf(key, default)
    if isinstance(value, str):
        return value.strip().lower() not in ("", "0", "false", "no", "off")
    return bool(value)


def subject_of(speaker: str, owner_umo: str) -> str:
    """Resolve current speaker identity for impression ranking / 确定当前说话人身份以排序印象。"""
    owner_id = str(owner_umo or "").split(":")[-1] if owner_umo else ""
    talker = str(speaker or "")
    if not talker:
        return "owner"
    return "owner" if owner_id and talker == owner_id else talker


# Specific questions require an attribute signal in the body, never just a tag.
# 具体资料问题要求正文有相应属性信号，单独命中标签不算。
_PERSON = r"(?:^|[，。；、,;\s])(?:我|他|她|主人|用户)?"
_PROFILE_FIELDS = (
    (re.compile(r"我(?:的?(?:名字|姓名)|叫什么|叫啥)"),
     re.compile(_PERSON + r"(?:的?(?:姓名|名字|本名)(?:叫|是|为|[：:])|名叫|叫(?:做)?)"
                r"\s*(?!什么|啥|不出|了|过|外卖|车|醒|做什么|未知|不详)[\w·]+")),
    (re.compile(r"我(?:的?职业|是(?:做|干)什么的|做什么工作)"),
     re.compile(_PERSON + r"(?:的?(?:职业|职位|岗位)(?:是|为|[：:])|从事|担任|任职|就职|在[^，。；]{1,16}做"
                r"|(?:是|做)[^，。；]{0,12}(?:师|员|医生|经理|开发))")),
    (re.compile(r"我(?:是哪里人|是哪儿人|的?籍贯|的?家乡|来自哪里)"),
     re.compile(_PERSON + r"(?:的?(?:籍贯|家乡|老家)(?:是|为|在|[：:])|来自|出生于"
                r"|是[\u4e00-\u9fff]{2,8}(?<!的)人(?:[，。；、,;\s]|$))")),
)


def profile_subjects(speaker_id: str, owner_umo: str) -> frozenset[str]:
    """Only a known owner can use owner aliases / 仅已识别的主人可以使用主人别名。"""
    if not speaker_id:
        return frozenset()
    owner_id = owner_umo.split(":")[-1]
    if speaker_id in ("owner", owner_id, owner_umo):
        return frozenset(filter(None, ("owner", owner_id, owner_umo)))
    return frozenset((speaker_id,))


def is_specific_profile(text: str) -> bool:
    """Recognize direct self-profile attribute requests / 识别查询自己某项资料的问题。"""
    return any(question.search(text or "") for question, _ in _PROFILE_FIELDS)


def profile_filter(text: str, speaker_id: str, owner_umo: str) -> Callable[[Any], bool]:
    """Constrain self-profile retrieval by subject and requested attributes before ranking.

    在排序前按自述资料的主体和所问属性筛选。说话人并不一定是被描述者。
    """
    fields = [body for question, body in _PROFILE_FIELDS if question.search(text or "")]
    if not fields and not is_profile_recall(text):
        return lambda art: True
    subjects = profile_subjects(speaker_id, owner_umo)

    def accepts(art: Any) -> bool:
        if art.header.family != "memory":
            return True
        if art.header.subject_id not in subjects:
            return False
        if not fields:
            return True
        body = str(art.payload.get("text") or "")
        return any(field.search(body) for field in fields)

    return accepts


def recent_context(pool: list, subject: str, *, profile: bool = False,
                   limit: int = 2) -> list:
    """Rank recent global memories; subject affinity is not a visibility gate / 排序近期全局记忆，主体贴合程度不是可见性条件。"""
    if not subject:
        return []
    levels = ("fact", "scene", "detail") if profile else ("scene", "detail", "fact")
    rows = []
    for art in pool:
        try:
            if art.header.family != "memory":
                continue
            if str(art.header.scope or "") not in ("shared", "private"):
                continue
            if str(art.payload.get("level") or "") not in levels:
                continue
            subject_id = str(art.header.subject_id or "")
            said_by = str(art.header.said_by or "")
            if subject_id == subject or said_by == subject:
                affinity = 2
            elif subject_id == "owner":
                affinity = 1
            else:
                affinity = 0
            rows.append((affinity, str(art.header.time.created or ""),
                         str(art.header.id), art))
        except Exception:
            continue
    rows.sort(key=lambda row: (row[0], row[1], row[2]), reverse=True)
    return [row[3] for row in rows[:max(0, limit)]]
