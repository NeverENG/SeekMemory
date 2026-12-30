"""Classify existing recall intent from supplied text without model calls.

按给定文本判断既有召回意图，不调用模型。
"""

from __future__ import annotations

import re

_RETURN = re.compile(
    r"(?:我回来[了啦]|我又来了|早[上]?好|早安|晚上好|你好|好久不见|"
    r"(?:我们|咱们)?(?:继续|接着)聊(?:聊)?(?:昨天|上次|之前|上周)?(?:的事|的话题)?)"
    r"(?:呀|啊|吧|啦)?[。！!～~]*"
)
# Keep polite questions confined to explicit requests about yesterday.
_SPEAKERS = r"(?:我们|咱们|咱俩|我俩|我跟你|我和你|跟你|和你|我)"
_YESTERDAY = (
    r"昨天(?:的?(?:那件事儿?|那个话题|那事儿?|事儿?|话题)|"
    rf"{_SPEAKERS}?(?:说过?|聊过?|聊到|提到|提过|没聊完|没说完|聊了一半|聊到一半)的"
    r"(?:那件事儿?|那个话题|那事儿?|事儿?|话题|内容)?)"
)
_CONTINUE = (
    r"(?:我们|咱们|咱俩|我俩|我)?(?:今天|现在)?(?:还想|想|可以|能不能|能|能否|可不可以)?"
    r"再?(?:继续|接着)聊(?:聊|一下|一聊)?"
)
_YESTERDAY_RETURN = re.compile(
    rf"(?:{_CONTINUE}{_YESTERDAY}|{_YESTERDAY}[，, ]?{_CONTINUE}(?:下去)?)"
    r"(?:呀|啊|吧|啦|吗|么|[，,]?(?:好吗|好不好|可以吗|行吗|行不行|怎么样))?[。！!？?～~]*"
)
CLOCK = re.compile(
    r"^(今天|现在|此刻)?(几号|多少号|星期几|周几|几点|什么时候了|什么日子)", re.I
)
GREET = re.compile(
    r"^(在吗|在不在|在么|早|早安|早上好|中午好|下午好|晚上好|晚安|睡了|睡了吗|"
    r"吃了吗|吃了没|干嘛呢|在干嘛|你好|哈喽|嗨|嗯+|哦+|啊+|哈+)[\s。！？!?~～]*$"
)
OPERATE = re.compile(
    r"(帮我|给我|帮我写|写个|写一个|翻译|查一下|搜一下|算一下|计算|怎么用|怎么配置|"
    r"报错|异常|堆栈|正则|代码|函数|接口|命令|部署|安装|卸载|升级)"
)
RECALL = re.compile(
    r"(还记得|记不记得|上次|上回|之前|以前|那天|当时|我说过|我提过|我跟你说过|"
    r"我叫什么|我的名字|我是干什么的|我是哪里人|你最了解我|你觉得我这个人|群聊里|群里.*聊|聊了啥|聊过什么|说过什么|基础信息|你了解我|知道我是谁)"
)
NEGATIVE = ("累", "烦", "难过", "委屈", "生气", "难受", "哭", "焦虑", "压力", "孤单", "怕")
MOOD = re.compile(
    r"(累|难过|崩溃|烦|焦虑|压力|委屈|想哭|不开心|心情|睡不好|失眠|难受|撑不住)"
)


TOPIC_RECALL = re.compile(
    r"(记得我们|我们.*聊|聊了啥|聊过什么|说过什么|群聊里.*聊|群里的.*聊|之前.*聊)"
)
PROFILE_RECALL = re.compile(
    r"(基础信息|我的信息|我是谁|我的名字|我是做什么的|我是哪里人|你了解我|知道我是谁)"
)


SELF_IMPRESSION = re.compile(
    r"^(?:请问|你能不能|你能|能不能|能否|可以|请|想知道|我想知道)?(?:说说|讲讲|聊聊|说一下)?[，,\s]*"
    r"(?:你(?:觉得|认为)我(?:这个人|这人)?(?:怎么样|如何|咋样|有(?:什么|哪些)(?:特点|优点|缺点))"
    r"|你(?:怎么(?:看待|评价)|如何评价)我(?:这个人)?"
    r"|我(?:是|算是)(?:一?个)?(?:什么样|怎样|怎么样)的人"
    r"|你?对我的印象(?:是(?:什么|怎样的)|如何|怎么样)?"
    r"|(?:评价|描述)一下我(?:这个人)?|我的性格(?:怎么样|如何|是什么样的))"
    r"(?:呢|呀|啊|吗|吧)?[？?。！!～~\s]*$"
)


def asks_self_impression(text: str) -> bool:
    """Only broad self-assessment requests justify unsolicited impression context."""
    return bool(SELF_IMPRESSION.fullmatch(str(text or "").strip()))


def is_topic_recall(text: str) -> bool:
    """Recognize an explicit conversation-memory question / 识别明确的聊天回忆问题。"""
    return bool(TOPIC_RECALL.search(str(text or "")))


def is_profile_recall(text: str) -> bool:
    """Recognize an explicit personal-profile question / 识别明确的个人基础信息问题。"""
    return bool(PROFILE_RECALL.search(str(text or "")))


def is_continuity_return(text: str) -> bool:
    """Recognize an unnamed return handled by evidence-based continuity."""
    if _RETURN.fullmatch(text):
        return True
    if not _YESTERDAY_RETURN.fullmatch(text):
        return False
    # Asking whether someone wants to resume is not a request to do so.
    return not ("想" in text and re.search(r"[吗么?？]", text))


def intent_of(text: str) -> str:
    """Return the existing none/strict/loose recall mode / 返回既有 none、strict 或 loose 召回模式。"""
    line = str(text or "").strip()
    if not line:
        return "strict"
    if CLOCK.search(line) or GREET.match(line):
        return "none"
    if RECALL.search(line) or PROFILE_RECALL.search(line):
        return "loose"
    if MOOD.search(line):
        return "loose"
    if OPERATE.search(line) and len(line) <= 40:
        return "none"
    return "strict"
