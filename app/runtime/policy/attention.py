"""Pure attention rules for owner, private, direct and follow-up replies; no I/O or scoring.

主人、私聊、直接关注和后续回复的纯注意力规则，不读写或评分。
"""

from __future__ import annotations

import re

from ..contracts import (
    AttentionDecision,
    AttentionLevel,
    RuntimeInput,
    SessionState,
    WakeAction,
)


PRIVATE_PAUSE_SECONDS = 120

# Only standalone directives and explicit turn boundaries override routing signals.
# 只识别明确的指令和话轮边界，避免把转述或提问当成命令。
_CANCEL_REPLY = re.compile(
    r"(?:@\S+\s+)?(?:请)?(?:你)?"
    r"(?:(?:别|不要)(?:回复|回答|回)(?:我)?(?:了|啦)|"
    r"(?:(?:取消|停止)(?:回复|回答)|"
    r"(?:不用|不必|无需|不要|别)再(?:回复|回答|回))(?:我)?(?:了|啦|哦)?)"
    r"(?:[，,。！!\s]*(?:谢谢|晚安|再见|辛苦了))?[。！!\s]*"
)
_NO_REPLY = re.compile(
    r"(?:^|[，,。！!；;\n])\s*(?:@\S+\s+)?(?:这条(?:消息)?|你)?(?:请)?"
    r"(?:不用|不必|无需|不要|别)(?:再)?(?:回复|回答|回)(?:我|这条)?(?:了|啦|哦)?"
    r"(?:[，,。！!\s]*(?:谢谢|晚安|再见|辛苦了))?[。！!\s]*$"
)
_MORE = re.compile(
    r"(?:^|[，,。！!；;\s])(?:请)?(?:先别(?:分析|回答|回复|打断)|等我(?:发|说|贴|讲)完)"
    r"(?=[，,。！!；;\s]|$)"
    r"|(?:我还没(?:发|说|贴|讲)完|我再补一(?:段|条|句)"
    r"|我[^，。！？\n]{0,8}分[两二三四五六七八九十0-9]{1,3}(?:条|段|次)发(?!给我)"
    r"|等[^，。！？\n]{1,12}(?:发完|说完|贴完)再(?:问|说|答))"
)
_SIDE_TURN = re.compile(
    r"^[小老阿][\u4e00-\u9fff]{1,2}[，,]\s*你"
    r"|我(?:去|跟.{1,8})?私聊"
    r"|(?:各位|大家|大伙)(?:晚安|再见|先散了)"
    r"|(?:以后|下次|回头|改天|晚点|到时候)再(?:聊|说|谈)[。！!\s]*$"
    r"|[，,]\s*你(?:过来|下来|上来|回去|先走|先去)吧[。！!\s]*$"
)


class DefaultAttentionPolicy:
    """Pure owner/private/direct/follow-up reply rules; no scoring or I/O / 纯主人、私聊、直接关注及后续回复规则，不评分或读写。"""

    def __init__(self, followup_rounds: int = 3, owner_always_reply: bool = True) -> None:
        self.followup_rounds = max(0, int(followup_rounds))
        self.owner_always_reply = bool(owner_always_reply)

    def evaluate(
        self, event: RuntimeInput, state: SessionState, now: float
    ) -> AttentionDecision:
        """Return a decision and follow-up patch without mutating state / 返回决策及后续回复变化，不修改状态。"""
        text = str(event.text or "").strip()
        if not text:
            return AttentionDecision(WakeAction.IGNORE, "empty_text")

        direct = event.mentioned or event.reply_to_me or event.addressed
        speaker = str(event.speaker_id or "")
        cancel = event.private and _CANCEL_REPLY.fullmatch(text)
        if cancel or _NO_REPLY.search(text):
            return AttentionDecision(
                WakeAction.IGNORE, "reply_cancelled" if cancel else "no_reply_requested",
                attention=AttentionLevel.PRIVATE if event.private else AttentionLevel.AMBIENT,
                followup_speaker_id=speaker, followup_remaining=0,
            )
        if event.private and event.kind in ("pause_reply", "paused_segment"):
            return AttentionDecision(WakeAction.WAIT, "reply_paused", attention=AttentionLevel.PRIVATE)
        if not text.endswith(("?", "？")) and _MORE.search(text):
            open_followup = direct and not event.private
            return AttentionDecision(
                WakeAction.WAIT, "unfinished_turn",
                attention=AttentionLevel.PRIVATE if event.private else (
                    AttentionLevel.DIRECT if direct else AttentionLevel.AMBIENT
                ),
                followup_speaker_id=speaker if open_followup else "",
                followup_remaining=self.followup_rounds if open_followup else None,
            )
        if (event.scene == "group" and not event.private and not direct
                and not event.is_owner and _SIDE_TURN.search(text)):
            return AttentionDecision(
                WakeAction.IGNORE, "side_conversation",
                followup_speaker_id=speaker, followup_remaining=0,
            )

        if event.is_owner and self.owner_always_reply:
            return AttentionDecision(
                WakeAction.REPLY,
                "owner",
                attention=AttentionLevel.ADDRESSED,
                must_reply=True,
            )

        if event.private:
            return AttentionDecision(
                WakeAction.REPLY,
                "private_message",
                attention=AttentionLevel.PRIVATE,
                must_reply=True,
            )

        if direct:
            return AttentionDecision(
                WakeAction.REPLY,
                "direct_attention",
                attention=AttentionLevel.DIRECT,
                must_reply=True,
                followup_speaker_id=speaker,
                followup_remaining=self.followup_rounds,
            )

        remaining = int(state.followup_by_speaker.get(speaker, 0))
        if remaining > 0:
            return AttentionDecision(
                WakeAction.REPLY,
                "followup",
                attention=AttentionLevel.ADDRESSED,
                followup_speaker_id=speaker,
                followup_remaining=remaining - 1,
            )

        return AttentionDecision(
            WakeAction.OBSERVE,
            "ambient_message",
            attention=AttentionLevel.AMBIENT,
        )
