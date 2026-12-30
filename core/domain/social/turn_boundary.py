"""Whole-turn conversational pauses shared by return cues and idle scheduling."""

import re


# A standalone pause is a boundary for greetings, not a permanent refusal.
TEMPORARY_PAUSE = re.compile(
    r"(?:那[，, ]*)?(?:我们|咱们)?(?:今天|今晚|这次)?(?:就)?"
    r"(?:先(?:到这|这样|不(?:往下|继续)聊)|"
    r"(?:这(?:件?事|个话题)[，, ]*)?(?:先(?:放一?放|搁一?搁)|(?:以后|回头|晚点|改天)再说))"
    r"(?:了|啦)?(?:吧|啊|呀)?[。！!～~]*\Z"
)


# Only a directly expressed boundary can activate listening. The other clauses
# may explain that boundary, but must never introduce an independent request.
_TOPIC = r"(?:这件?事儿?|这个话题)"
_DECLINE = r"(?:请)?你?(?:先)?(?:别|不要|不用|不必|不需要)"
_LISTEN_ONLY = re.compile(
    rf"{_TOPIC}?(?:"
    rf"{_DECLINE}再?追?问我?|"
    r"(?:我?想|让我)(?:自己)?(?:静静|安?静一?会儿?)|"
    r"我(?:暂时|现在|先)?不想再?(?:聊|说话)|"
    r"我(?:现在|今天)?(?:就|只|只是)想(?:说说|说两句|吐槽|倾诉)(?:一下|一会儿?)?|"
    r"(?:请)?你?(?:就|先)?(?:听着|听我(?:说说?|讲讲?|吐槽))(?:就好|就行)?"
    r")(?:了|啦|吧)?[～~]*"
)
DECLINED_ADVICE = re.compile(rf"{_DECLINE}(?:给我?建议|安慰我|帮我想办法)(?:了|吧)?")
_LISTEN_CONTEXT = re.compile(
    rf"{_TOPIC}|{DECLINED_ADVICE.pattern}|"
    r"我(?:今天|现在)?(?:心里)?(?:有一点|有点|有些|挺|很|特别)"
    r"(?:累|烦|难过|难受|失落|委屈|紧张|焦虑|生气)的?"
)
_POLITE_END = re.compile(r"[，,]?\s*(?:好吗|行吗|可以吗)[？?]?$")


def wants_listening(text: str) -> bool:
    """Accept only complete listening turns, never quotations or mixed tasks."""
    if len(text) > 80:
        return False
    turn = _POLITE_END.sub("", text.strip().rstrip("。！!"))
    listening = False
    for part in re.split(r"[，,。！!；;]+", turn):
        clause = part.strip()
        if _LISTEN_ONLY.fullmatch(clause):
            listening = True
        elif not (_LISTEN_CONTEXT.fullmatch(clause) or TEMPORARY_PAUSE.fullmatch(clause)):
            return False
    return listening
