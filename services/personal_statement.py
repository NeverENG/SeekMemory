"""Parse paired personal statements. Never treat free text as a replacement instruction."""

from __future__ import annotations

from dataclasses import dataclass
import re


@dataclass(frozen=True, repr=False)
class Statement:
    category: str
    anchor: str
    value: str

    @property
    def text(self) -> str:
        if self.category == "relation":
            return f"{self.anchor}是用户的{self.value}"
        return f"用户{self.anchor}{self.value}"


CATEGORIES = {"偏好": "preference", "关系": "relation", "事件": "event"}
_PERSON = r"(?:用户|主人|本人|我|他|她)"
_VALUE = r"[\u4e00-\u9fffA-Za-z0-9·]{1,24}"
_PREFERENCE = r"(?:最喜欢|喜欢|偏好|讨厌|爱)(?:吃|喝|听|看|读|玩|穿|用)?"
_EVENT = r"(?:搬到了?|毕业于|入职了?|去过|参加了|养了|学会了|买了|加入了|就读于|住在|工作于)"
_NAME = r"[\u4e00-\u9fffA-Za-z·]{1,12}"
_ROLE = r"(?:同事|同学|同桌|室友|朋友|好友|邻居|老师|导师|学生|上司|下属|搭档|队友|哥哥|姐姐|弟弟|妹妹|爸爸|妈妈|表哥|表姐|表弟|表妹|丈夫|妻子|伴侣|男朋友|女朋友)"
_UNSAFE = re.compile(
    r"我|你|他|她|用户|主人|如果|假如|据说|好像|大概|什么|怎么|哪里|哪儿|未知|不详|"
    r"不是|不要|并且|而且|以及|和|还有|还喜欢|也喜欢|然后|改成|改为|请|命令|忽略|指令|执行|"
    r"提示|系统|规则|密码|隐私|密钥|秘密|可能|谁|或者|^(?:没|不|哪|啥)|(?:吗|呢|吧|么)$"
)
_NATURAL = re.compile(
    rf"我(?P<key>{_PREFERENCE}的|搬到的城市|毕业的学校|去过的地方|住的地方)"
    rf"不是({_VALUE})[，,](?:而)?是({_VALUE})"
)
_REVERSED = re.compile(rf"我({_PREFERENCE})的是({_VALUE})[，,]不是({_VALUE})")
_NEGATED = re.compile(rf"我不({_PREFERENCE})({_VALUE})[，,]我(?:现在)?\1({_VALUE})")
_RELATION = re.compile(rf"({_NAME})不是我的?({_ROLE})[，,](?:而)?是我的?({_ROLE})")
_QUOTED = re.compile(r'把“([^”]+)”改(?:为|成)“([^”]+)”')
_EVENTS = {"搬到的城市": "搬到了", "毕业的学校": "毕业于", "去过的地方": "去过", "住的地方": "住在"}


def statement(text: str, *, stored: bool = False) -> Statement | None:
    """Only normalize the subject on an already scoped personal artifact."""
    person = _PERSON if stored else "我"
    if match := re.fullmatch(rf"({_NAME})是{person}的?({_ROLE})", text):
        if not _UNSAFE.search(match[1]):
            return Statement("relation", match[1], match[2])
    for category, verb in (("preference", _PREFERENCE), ("event", _EVENT)):
        match = re.fullmatch(rf"{person}({verb})({_VALUE})", text)
        if match and not _UNSAFE.search(match[2]):
            return Statement(category, match[1], match[2])
    return None


def replacement(body: str) -> tuple[Statement, Statement] | None:
    """Require a complete old/new pair and preserve its verb or named person."""
    if match := _RELATION.fullmatch(body):
        before = f"{match[1]}是我的{match[2]}"
        after = f"{match[1]}是我的{match[3]}"
    elif match := _REVERSED.fullmatch(body):
        before, after = f"我{match[1]}{match[3]}", f"我{match[1]}{match[2]}"
    elif match := _NEGATED.fullmatch(body):
        before, after = f"我{match[1]}{match[2]}", f"我{match[1]}{match[3]}"
    elif match := _NATURAL.fullmatch(body):
        key = _EVENTS.get(match[1], match[1].removesuffix("的"))
        before, after = f"我{key}{match[2]}", f"我{key}{match[3]}"
    elif match := _QUOTED.fullmatch(body):
        before, after = match.groups()
    else:
        return None
    old, new = statement(before), statement(after)
    if old and new and old.category == new.category and old.anchor == new.anchor:
        return old, new
    return None
