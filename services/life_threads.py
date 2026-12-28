"""Conservative first-person milestones for a single named private conversation."""

from __future__ import annotations

from dataclasses import dataclass
import re


# Constrain the follow-up to what was actually reported, even if other
# possessions, places or people occur in the host's recent chat window.
_FOLLOW_UP = {
    "提到投简历": "投出去的简历后来有回音吗？",
    "收到面试邀请": "那次面试邀请后来怎么样了？",
    "在等面试结果": "面试结果后来有消息了吗？",
    "拿到 offer": "那份 offer 后来怎么样了？",
    "在考虑 offer": "那份 offer 你后来是怎么考虑的？",
    "找到房子": "找到房子后，搬家的事进展怎么样了？",
    "在打包行李": "行李打包得怎么样了？",
    "搬进新家": "新家住得还习惯吗？",
    "在整理新家": "新家后来整理得怎么样了？",
    "向朋友道歉": "道歉之后，你们怎么样了？",
    "在等朋友回复": "朋友后来回你了吗？",
    "和朋友和好": "和好之后，你们相处得怎么样？",
}


@dataclass(frozen=True)
class Thread:
    mentions: re.Pattern[str]
    milestones: tuple[tuple[str, str], ...]

    def step(self, line: str) -> int | None:
        """Index zero anchors a thread. Recognize whole reports, never quoted substrings."""
        if len(line) <= 48:
            for index, (pattern, _) in enumerate(self.milestones):
                if re.fullmatch(rf"我(?:最近|现在|目前|今天|这几天)?(?:{pattern})(?:了|啦|呢)?[。！!]*",
                                line, re.IGNORECASE):
                    return index
        return None

    def hint(self, target: str, period: str, updates: list[int]) -> str:
        # Sources arrive newest first. Reversals and duplicate milestones can indicate parallel events.
        if not updates or any(a <= b for a, b in zip(updates, updates[1:])):
            return ""
        latest = self.milestones[updates[0]][1]
        return (f"【跨天续聊】对方想接着聊{period}提过的事（{target}）。对方当时{latest}。"
                f"只问这个进展，不串入其他闲聊细节，不猜结果。可自然地问：“{_FOLLOW_UP[latest]}”")


_JOB = Thread(re.compile(r"不找了|不去了|拒绝了|拒了|放弃|不考虑了|不投了|找工作|换工作|求职|应聘|简历|面试|offer|入职|录用|离职|上班了|拒信|没戏了", re.I), (
    (r"(?:开始|正在|还在|在|打算|准备)(?:找工作|求职)", ""),
    (r"(?:已经|开始|在|正在)?投(?:递)?(?:了)?简历", "提到投简历"),
    (r"(?:已经)?收到(?:了)?面试邀请", "收到面试邀请"),
    (r"(?:正在|还在|在)等(?:待)?面试的?(?:结果|消息)", "在等面试结果"),
    (r"(?:已经)?(?:拿到|收到)(?:了)? *offer", "拿到 offer"),
    (r"(?:正在|还在|在)考虑(?:这份|这个|那份)? *offer", "在考虑 offer"),
))
_MOVE = Thread(re.compile(r"不搬|搬不了|搬不成|不租|搬家|搬进|搬走|搬完|搬到|搬出|新家|房子|找房|租房|打包|行李|退租|签约"), (
    (r"(?:在|正在|开始|还在)准备搬家", ""),
    (r"(?:已经)?(?:找好|找到|租好)(?:了)?房子", "找到房子"),
    (r"(?:正在|还在|在|开始)打包行李", "在打包行李"),
    (r"(?:已经)?搬进(?:了)?新家", "搬进新家"),
    (r"(?:正在|还在|在|开始)整理新家", "在整理新家"),
))
_FRIEND = Thread(re.compile(r"没事了|不联系|不理|朋友|吵架|道歉|和好|和解|回复|回我|绝交|闹翻|拉黑|断联"), (
    (r"(?:跟|和)朋友(?:吵架|吵了(?:一)?架|闹矛盾)", ""),
    (r"(?:已经)?(?:跟|向|和)朋友(?:道歉|道了歉)", "向朋友道歉"),
    (r"(?:正在|还在|在)等朋友(?:的)?回复", "在等朋友回复"),
    (r"(?:已经)?(?:和|跟)朋友和好", "和朋友和好"),
))
THREADS = {"求职": _JOB, "找工作": _JOB, "搬家": _MOVE,
           "和朋友": _FRIEND, "跟朋友": _FRIEND}
