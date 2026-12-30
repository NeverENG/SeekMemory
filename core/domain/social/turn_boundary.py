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


# A personal account can precede the request in the current chat frame. It
# must not become evidence for pausing a later greeting or an idle follow-up.
_FIRST_PERSON = re.compile(
    r"(?:(?:今天|昨天|今晚|最近|这几天|刚才|刚刚|这段时间|这周|这两天)(?:早上|上午|下午|晚上)?)?我(?!们)"
)
# Accept plain narrative clauses only. Speech, questions, instructions and
# unfinished input make the speaker or the requested response ambiguous.
_PLAIN_CLAUSE = re.compile(r"[\u4e00-\u9fff0-9]+")
_NARRATIVE = re.compile(r"了|过|着|被|一直|已经|刚刚|还没|很|有点|有些|特别|挺|终于|才|还是")
# A bare clause without an aspect or mood marker must itself describe
# the speaker, a setting or a state. An arbitrary verb phrase may be a task.
_DESCRIPTION = re.compile(
    r"^(?:我|心里|眼前|身边|满眼|一路上|当时|那时|直到|只剩|只有|却|但|可我)|"
    r"^[\u4e00-\u9fff]{1,8}(?:里|上|边|外|旁|间|中|下)(?:一片|空|全|只|没|都|还|有)|"
    r"^[\u4e00-\u9fff]{1,8}(?:一片|全是|都是|没有|只剩)"
)
_AMBIGUOUS_ACCOUNT = re.compile(
    r"你|您|请|麻烦|帮我|替我|给我|让我|建议|办法|分析|翻译|改写|总结|提醒|推荐|回答|回复|"
    r"怎么|如何|什么|多少|能否|能不能|可不可以|吗|呢|吧|"
    r"说|讲|问|告诉|转述|引用|原话|台词|消息|发来|发给|写道|写着|表示|提到|听着|"
    r"没(?:有)?[发贴写打]完|再补|分[两二三四五六七八九十0-9]+[条段次]|等我|(?:别|不要|不用|不必|不需要|无需|禁止)(?:再|急着)?回|"
    r"别插话|不要插话|先到这|先这样|暂停|等一下|没完|还要发|还有下文|未完|等会儿?再|先别|先不要|"
    r"改主意|算了|还是想|假如|如果|比如|需要|希望|想让|记住|安排|"
    r"^(?:再|先|现在|顺便|然后|接着|也)?(?:改|编|画|扮演|模拟|规划|提取|设计|记录|记下|讲解|比较|对比|点评|"
    r"删除|删掉|清除|忘记|复述|重复|播放|预订|查|写|算|列|发|生成|解释|整理|看|做|找|帮|给|把|用|按)"
)
_LISTEN_REQUEST = re.compile(
    r"(?:(?:请)?你?(?:先|就|只要|只需要)?(?:安静地?)?"
    r"(?:听着|听听?我(?:说[说完]?|讲[讲完]?|吐槽)(?:一会儿?|几句|一下)?)|"
    r"我(?:现在|今天|这会儿?)?(?:就|只|只是)想(?:被人?听见|有人听我(?:说说?|讲讲?)))"
    r"(?:就(?:好|行|够|可以))?(?:了|啦|吧|啊|呀)?"
)
_VENT = re.compile(
    r"我(?:现在|今天|这会儿?)?(?:就|只|只是)想(?:跟你|和你|找个人)?"
    r"(?:说说|说两句|讲讲|吐槽|倾诉)(?:一下|一会儿?|几句)?"
)
_DECLINE_HELP = re.compile(
    rf"(?:也)?{_DECLINE}(?:再|急着)?(?:(?:给我?)?(?:什么|任何)?建议|帮我想办法|追?问我?)(?:了|吧)?"
)


def wants_listening_now(text: str) -> bool:
    """Recognize an explicit closing request after a first-person account."""
    if wants_listening(text):
        return True
    if len(text) > 512 or "\n" in text or "\r" in text:
        return False
    turn = _POLITE_END.sub("", text.strip().rstrip("。！!"))
    clauses = [part.strip() for part in re.split(r"[，,。！!；;]", turn)]
    listen = vent = decline = False
    while clauses:
        clause = clauses[-1]
        if _LISTEN_REQUEST.fullmatch(clause):
            listen = True
        elif _VENT.fullmatch(clause):
            vent = True
        elif _DECLINE_HELP.fullmatch(clause):
            decline = True
        else:
            break
        clauses.pop()
    if not clauses:
        return listen and decline
    if not (listen or (vent and decline)) or not _FIRST_PERSON.match(clauses[0]):
        return False
    # Narrative evidence is shared across clauses, but each can veto the turn.
    return any(_NARRATIVE.search(part) for part in clauses) and all(
        _PLAIN_CLAUSE.fullmatch(part)
        and (_NARRATIVE.search(part) or _DESCRIPTION.search(part))
        and not TEMPORARY_PAUSE.fullmatch(part)
        and not _AMBIGUOUS_ACCOUNT.search(part)
        for part in clauses
    )
