"""Recognize explicit Chinese self-profile questions and affirmative body evidence.

只读判断本人资料问题及正文中的肯定属性，不用标签、热度或发言人代替主体。
"""
from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any

from .attributes import attribute_value, requested_attributes

# Keep attribute questions separate from unrelated conversations about third parties.
_QUERY = {
    "name": re.compile(
        r"我(?:的?(?:名字|姓名|姓氏|本名|真名|昵称|外号|小名|网名|称呼)|叫(?:什么|啥)(?!车|外卖|东西)|怎么称呼)"
        r"|(?:怎么|咋|如何)(?:叫|称呼|喊)我(?=$|[吗呢呀啊吧?？。！!~～,，]|比较|才|来着)|(?:叫|喊|称呼)我(?:什么|啥)|(?:管|把)我(?:叫|称)(?:作|为)?(?:什么|啥)"
    ),
    "occupation": re.compile(
        r"(?:我|咱)靠(?:什么|啥)(?:谋生|吃饭|挣钱|赚钱|养活自己)"
        r"|我(?:的?(?:职业|工作岗位|工作职位|岗位|职位|行业|工种|主业|本职工作)(?!规划|生涯|资格|发展|要求|培训|选择|的)"
        r"|的?(?:全职|兼职)?工作(?:是|叫|干|做)(?!几|从|在|星期|哪天)|(?:是|有)(?:什么|啥)(?:职业|工作|工种|职位)"
        r"|(?:做|干)的是(?:什么|啥)(?:活儿?|工作|职业|行业)"
        r"|(?:转职|转岗|换岗|转行|改行)(?:后)?(?:在|去|是|到|做|干|当|从事|成了|成为){0,2}(?:哪|什么|啥)"
        r"|(?:在|进入|投身)(?:哪|什么|啥)(?:个|一)?(?:行业|领域)|是?(?:做|干|从事)(?:什么|啥|哪一?行|哪种|哪方面的?)"
        r"(?:工作|职业|行业|的)|是?(?:干|做|从事)(?:哪一?行|哪一?种职业)|是?哪一?行的)"
    ),
    "origin": re.compile(
        r"我(?:的?(?:籍贯|老家|家乡|故乡|出生地)(?!的|旅游|天气|特产)|是?哪(?:里|儿|个地方|个城市|个省|国)的?人"
        r"|是?从哪(?:里|儿)?来|来自哪|出生在哪)"
    ),
}
_CLAUSES = re.compile(r"[，,；;。！!\n]")
_FORMER = re.compile(
    r"(?:以前|之前|原来|曾经)(?:我|主人|用户|本人|他|她)?的?"
    r"(?:是|做|干|当|从事|担任|负责|在|靠|职业|工作|岗位|职位|行业|工种|主业|本职)"
)
_WORK_QUESTION = re.compile(
    r"(?:你?(?:还记得|记得|知道))?我(?:目前|现在|当前|如今)?是?(?:做|干)(?:啥|什么)"
    r"(?:的|工作)(?:来着|吗|呢|呀|啊)?[?？。！!]*"
)
_PROJECT = re.compile(
    r"(?:我|用户|本人|主人)(?:现在|目前|当前)?(?:正?在做|(?:正?在)?负责)(?!过|完|了|的|什么|哪个)"
    r"[\w+#.-]{2,24}项目[。！!]?"
)


def asks_current_work(text: str) -> bool:
    """Allow project context only for a broad, unqualified self question."""
    return bool(_WORK_QUESTION.fullmatch(text.strip()))


def current_project(art: Any) -> bool:
    """Require an affirmative fact about ongoing work, never a tag or a goal."""
    body = str(art.payload.get("text", "")).strip()
    return (art.header.family == "memory" and art.payload.get("level") == "fact"
            and bool(_PROJECT.fullmatch(body)) and not _UNCERTAIN.search(body))


_SELF_PREFERENCE = re.compile(
    r"我(?:最|平时|通常|一般|一直|比较|最常|特别)?(?:喜欢|爱吃|爱喝|偏好|讨厌|常吃|常喝|常用)"
    r"[^，。！？!?]{0,12}(?:什么|哪|啥|吗|么|[？?])"
)
_PREFERENCE_FOCUS = re.compile(
    r"(吃|喝|听|看|读|玩|穿|用)(?:什么|啥|哪(?:种|款|类|本|部|首|个)?)"
    r"([^，。！？!?吗呢呀啊吧]{0,8})"
)
_GENERAL = re.compile(r"我(?:的?(?:基础信息|个人资料|基本资料|基本信息)|的信息|是谁)|你了解我(?=$|[什多少吗呢呀啊吧?？。！!~～,，])")
_MODIFIERS = re.compile(r"(?:现在|当前|目前|如今|以前|之前|曾经|平时|到底|当时|原来|本来|一般|通常|最新|唯一的?|这会儿|此刻|具体)")


def requested_fields(text: str) -> frozenset[str]:
    """Return explicit self-profile attributes requested by a query / 识别明确询问的本人属性。"""
    line = _MODIFIERS.sub("", re.sub(r"\s+", "", str(text or "")))
    return frozenset(field for field, pattern in _QUERY.items() if pattern.search(line)) | requested_attributes(line)


_FACT_QUESTION = re.compile(
    r"(?:请问)?(?:你知道)?(?:你?还?记得|你?记不记得)?(?:我|咱)[^，,。！？?!：:“”「」\n]{0,36}"
    r"(?:什么|哪|谁|啥|几|多少|怎么|吗|么)[^，,。！？?!：:“”「」\n]{0,12}[?？。]?"
)
_RECALL_QUESTION = re.compile(
    r"(?:你?还记得|你?记不记得)(?!我吗)[^，,。！？?!：:“”「」\n]{3,32}(?:吗|么|什么|哪[个天里]|几号|是谁)[?？。]?"
)


def asks_personal_fact(text: str) -> bool:
    """Restrict answer guidance to direct, single-question recall turns / 仅对单独的事实回忆提问提供指引。"""
    if _FACT_QUESTION.fullmatch(text) and requested_fields(text):
        return True
    return bool(_RECALL_QUESTION.fullmatch(text)
                and re.search(r"我|咱|上次|上回|当时|之前|说过|约好|聊过|计划|约定|安排", text))


def is_specific_profile(text: str) -> bool:
    """Recognize an attribute request / 是否查询具体属性。"""
    return bool(requested_fields(text))


def is_profile_recall(text: str) -> bool:
    """Identify a general self-profile request / 是否询问本人概况。"""
    return bool(_GENERAL.search(str(text or "")))


# Match whole clauses to avoid treating a pet's name or a relative's job as the user's.
_PREFIX = re.compile(r"^(?:更正|纠正|更新|修正|补充)(?:一下)?[：:]?\s*")
_PERSON = re.compile(r"^(?:用户|主人|本人|我|他|她)(?:自己)?")
_CURRENT = re.compile(r"^(?:(?:其实|目前|现在|如今|曾经|已经|已|最近|后来|最新|真实|正式|本来|原来|以前|之前)的?)+")
_UNCERTAIN = re.compile(
    r"[?？]|什么|哪里|哪儿|怎么|未知|不详|不明|不清楚|不确定|不知道|不叫|不是|不再|"
    r"尚未|没有|暂无|忘了|不记得|记不清|未透露|保密|待定|并非|可能|好像|大概|据说|如果|假如|(?:想|打算|希望)(?:当|成为|做)|(?:吗|么|呢|吧|嘛|来着)$"
)
_LABEL = r"(?:叫做?|是|为|改成|改为|[：:])"
_NAME = re.compile(
    rf"(?:的?(?:(?:常用|惯用)的?)?(?:姓名|名字|本名|真名|昵称|外号|小名|网名|称呼){_LABEL}|名叫|名为|改叫|改名(?:为|叫|成)?"
    r"|(?:希望|喜欢|习惯)?被(?:称为|叫作|叫做|叫)|(?:请|你可以|可以|以后)?(?:叫|称呼|喊)我|叫做?)"
    r"([\w·. -]{1,30}?)(?:就好|就行|即可)?$"
)
_CALLERS = r"(?:朋友|好友|同事|亲友|同学|家人|伙伴|熟人|大家|别人|人们|身边的人)们?"
_ADDRESSEE = r"(?:我|他|她|主人|用户)"
_ALIAS = re.compile(
    rf"(?:的?{_CALLERS}(?:平时|平常|一般|通常|常常|经常|一直|私下)?都?(?:习惯|喜欢|爱|常)?"
    rf"(?:(?:叫|喊|称呼|称)({_ADDRESSEE})(?:为|作)?|(?:管|把)({_ADDRESSEE})(?:叫|称)(?:作|为)?)"
    rf"|(?:平时|平常|一般|通常|常常|经常|习惯)?被{_CALLERS}(?:称为|称作|叫作|叫做|叫|喊))"
    r"[“「『\"]?([\w·. -]{1,16})[”」』\"]?$"
)
_NOT_NAME = re.compile(
    r"^(?:啥|我|他|她|人|了|过|外卖|车|醒|朋友|同事|大家|帮|去|吃|拿|服务员|一辆|一份|一个|做啥)"
)
_JOB = re.compile(
    rf"(?:的?(?:唯一的?)?(?:全职|兼职)?(?:职业|行业|工作|职位|岗位|工种|主业|本职工作){_LABEL}"
    r"|从事|担任|现任|就任|转为|改做|转做|改当|转当"
    r"|(?:转行|转职|转岗|换岗|改行|跳槽)(?:后|去|了)?(?:成为|担任|从事|改做|改当|做|当|为|到|成|是)了?)"
    r"(?:一名|一位)?([\w+#. -]{1,30}?)(?:的?工作)?$"
)
_SECTOR = re.compile(r"(?:在|进入|投身|转入)([\w+#. -]{1,18}(?:行业|领域|产业))(?:工作|任职|上班)?$")
_WORK = re.compile(r"(?:是?做|负责|从事)([\w+#. -]{1,18}?)的?工作$")
_ROLE = re.compile(
    r"(?:在[^，。；]{0,16})?(?:是|做|当|做的是|当的是|成了|成为)(?:一名|一位|一个|个)?"
    r"([\w+#. -]{0,18}?(?:师|员|医生|兽医|牙医|中医|护士|保安|护工|技工|裁缝|导游|模特|经理|店长|校长|院长|馆长|厂长|组长|队长|主管|总监|开发|程序猿|产品|设计|运营|销售|"
    r"前端|后端|测试|运维|会计|律师|学生|教授|作家|司机|厨师|技工|工人|电工|木匠|学徒|主编|采购|美工|自由职业者|翻译|警察|记者|编辑|导演|画家|歌手|"
    r"电商|电气工程|市场营销|客服|人事|财务|文案|文秘))(?:的)?$"
)
_HOME = re.compile(
    r"(?:的?(?:籍贯|老家|家乡|故乡|出生地)(?:是|为|在|[：:])|来自|出生于|出生在|生于)([\w· -]{2,20})$"
)
_NATIVE = re.compile(r"是([\u4e00-\u9fff]{2,8})(?<!的)人$")


def fact_values(text: str) -> dict[str, str]:
    """Parse asserted field values locally for comparison. Never log the values.

    只在内存中比较属性值，不记录到日志。同属性有多个肯定陈述时取最后一项。
    """
    values = {}
    for index, part in enumerate(_CLAUSES.split(str(text or ""))):
        clause = _CURRENT.sub("", _PREFIX.sub("", part.strip())).strip()
        if not clause or _UNCERTAIN.search(clause):
            continue
        person = _PERSON.match(clause)
        clause = _CURRENT.sub("", _PERSON.sub("", clause)).strip().removesuffix("了")
        if not person and index and clause.startswith(("叫", "名叫")):
            continue
        extra = attribute_value(clause)
        if extra:
            values.update(extra)
            continue
        for key, pattern in (("name", _NAME), ("name", _ALIAS), ("occupation", _JOB),
                             ("occupation", _ROLE), ("occupation", _SECTOR), ("occupation", _WORK),
                             ("origin", _HOME), ("origin", _NATIVE)):
            match = pattern.fullmatch(clause)
            if not match:
                continue
            if pattern is _ALIAS and person:
                addressee = match[1] or match[2]
                if addressee and person[0][0] in "我他她" and person[0][0] != addressee:
                    break
            value = match[3 if pattern is _ALIAS else 1].strip()
            if not value or value in {"无", "空"} or value.startswith(("不", "没", "啥", "哪")):
                break
            if key == "name" and (_NOT_NAME.match(value) or (person and clause.startswith("叫我"))):
                break
            if pattern is _ALIAS and value.startswith(("的", "妹妹", "姐姐", "哥哥", "弟弟", "妈妈", "爸爸", "来", "做")):
                break
            if pattern is _NATIVE and (value in {"机器", "陌生", "普通", "成年", "年轻", "善良"} or value.startswith("个")):
                break
            values[key] = value
            break
    return values


def fact_fields(text: str) -> frozenset[str]:
    """Classify attributes with affirmative body evidence / 识别正文肯定陈述的属性。"""
    return frozenset(fact_values(text))


def profile_subjects(speaker_id: str, owner_umo: str) -> frozenset[str]:
    """Only a known owner can use owner aliases / 仅已识别的主人可以使用主人别名。"""
    if not speaker_id:
        return frozenset()
    owner_id = owner_umo.split(":")[-1]
    if speaker_id in ("owner", owner_id, owner_umo):
        return frozenset(filter(None, ("owner", owner_id, owner_umo)))
    return frozenset((speaker_id,))


def profile_filter(text: str, speaker_id: str, owner_umo: str) -> Callable[[Any], bool]:
    """Match the interpreted subject and requested fields before any retrieval route."""
    fields = requested_fields(text)
    work = asks_current_work(text)
    former = "occupation" in fields and bool(_FORMER.search(re.sub(r"\s+", "", text)))
    preference = _SELF_PREFERENCE.search(str(text or ""))
    focus = _PREFERENCE_FOCUS.search(text, preference.start()) if preference else None
    if not fields and not is_profile_recall(text) and not preference:
        return lambda art: True
    subjects = profile_subjects(speaker_id, owner_umo)

    def accepts(art: Any) -> bool:
        if art.header.family != "memory":
            return True
        if art.header.subject_id not in subjects:
            return False
        body = str(art.payload.get("text", ""))
        if focus:
            action, topic = focus.groups()
            if action not in body and not (topic and topic in body):
                return False
        if not fields or (work and current_project(art)):
            return True
        if fields == {"occupation"}:
            # Match the last affirmative job clause, as fact_values does for conflicts.
            # 时态只看最后一个肯定职业分句，避免把前文的旧经历套到现职上。
            for clause in reversed(_CLAUSES.split(body)):
                if "occupation" in fact_fields(clause):
                    return former == bool(_FORMER.search(clause))
            return False
        return not fields.isdisjoint(fact_fields(body))

    return accepts
