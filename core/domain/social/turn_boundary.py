"""Whole-turn conversational pauses shared by return cues and idle scheduling."""

import re


# A standalone pause is a boundary for greetings, not a permanent refusal.
TEMPORARY_PAUSE = re.compile(
    r"(?:那[，, ]*)?(?:我们|咱们)?(?:今天|今晚|这次)?(?:就)?"
    r"(?:先(?:到这|这样|不(?:往下|继续)聊)|"
    r"(?:这(?:件?事|个话题)[，, ]*)?(?:先(?:放一?放|搁一?搁)|(?:以后|回头|晚点|改天)再说))"
    r"(?:了|啦)?(?:吧|啊|呀)?[。！!～~]*\Z"
)
