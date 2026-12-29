"""Turn-taking regressions through the runtime boundary."""

from __future__ import annotations

import unittest

from app.runtime import AgentRuntime, InMemoryStateStore, RuntimeInput, WakeAction


class AttentionTurnsTest(unittest.TestCase):
    def setUp(self) -> None:
        self.store = InMemoryStateStore()
        self.runtime = AgentRuntime(self.store, wait_seconds=5)

    def turn(self, text: str, now: float = 100, *, private: bool = False,
             speaker: str = "a", **flags: object) -> WakeAction:
        event = RuntimeInput("s", text, speaker_id=speaker, private=private,
                             scene="private" if private else "group", **flags)
        return self.runtime.accept_user(event, now=now).decision.action

    def test_no_reply_overrides_owner_and_cancels_private_wait(self) -> None:
        self.assertEqual(self.turn("请等我发完", private=True), WakeAction.WAIT)
        self.assertEqual(self.store.get("s").wait_until, 105)
        self.assertEqual(self.turn("不用回复了，谢谢！", 101, private=True, role="owner"), WakeAction.IGNORE)
        self.assertEqual(self.store.get("s").wait_until, 0)
        self.assertEqual(self.store.get("s").unread_count, 2)

    def test_no_reply_does_not_erase_retry_or_another_speakers_wait(self) -> None:
        self.turn("群里有人能帮忙吗？")
        self.turn("不用回我", 101, speaker="b")
        self.assertEqual(self.store.get("s").wait_until, 105)
        retry = self.runtime.schedule_retry("s", 102, attempts=1, max_attempts=3)
        self.turn("不必回复", 103, private=True)
        self.assertEqual(self.store.get("s").wait_until, retry.next_retry_at)

    def test_incomplete_direct_turn_preserves_followup_for_next_part(self) -> None:
        self.assertEqual(self.turn("先别回答，等我说完。", mentioned=True), WakeAction.WAIT)
        self.assertEqual(self.turn("我再补一段。", 102), WakeAction.WAIT)
        self.assertEqual(self.store.get("s").wait_until, 107)
        self.assertEqual(self.turn("这就是全部材料，怎么看？", 103), WakeAction.REPLY)

    def test_side_conversation_ends_only_its_speakers_followup(self) -> None:
        self.turn("帮忙", addressed=True)
        self.turn("麻烦你", speaker="b", addressed=True)
        self.assertEqual(self.turn("小陈，你的包忘拿了。"), WakeAction.IGNORE)
        self.assertEqual(self.turn("收到"), WakeAction.OBSERVE)
        self.assertEqual(self.turn("还有呢", speaker="b"), WakeAction.REPLY)

    def test_questions_quotes_and_explicit_bot_requests_still_reply(self) -> None:
        for text in ("不用回复吗？", "为什么他说“不要回复”？", "不用回家，帮我查下地图。",
                     "请把结果分两条发给我。", "先别回答是什么意思？", "等我发完了吗？", "我是说不用回了，能帮忙看看吗？"):
            with self.subTest(text=text):
                self.assertEqual(self.turn(text, private=True), WakeAction.REPLY)
        self.assertEqual(self.turn("小陈，你看下这个问题。", addressed=True), WakeAction.REPLY)

    def test_only_unambiguous_private_cancellation_stops_the_retry(self) -> None:
        for text in ("取消回复", "请停止回答。", "不用再回复了，谢谢！", "别再回我了",
                     "别回了", "请不要回复我了，谢谢！", "你别回答了", "你别再回复了", "别回复啦"):
            with self.subTest(text=text):
                self.runtime.schedule_retry("s", 100, attempts=1)
                self.assertEqual(self.turn(text, 101, private=True, role="owner"), WakeAction.IGNORE)
                state = self.store.get("s")
                self.assertEqual((state.wait_until, state.next_retry_at), (0, 0))

    def test_cancel_lookalikes_and_group_messages_preserve_retry(self) -> None:
        self.runtime.schedule_retry("s", 100, attempts=1)
        for text in ("取消回复吗？", "“取消回复”", "不要取消回复", "怎么取消回复", "这条不用再回复了",
                     "别回了吗？", "他说别回了", "你别回家了", "这条别回了", "不用回复了", "不要回这条了"):
            with self.subTest(text=text):
                self.turn(text, 101, private=True)
                self.assertEqual(self.store.get("s").next_retry_at, 102)
        self.turn("取消回复", 101, speaker="b")
        self.assertEqual(self.store.get("s").next_retry_at, 102)

    def test_explicit_pause_quiets_proactive_and_disarms_retry_without_ack(self):
        self.runtime.schedule_retry("s", 100, attempts=1)
        self.assertEqual(self.turn("暂停回复", 101, private=True, kind="pause_reply"), WakeAction.WAIT)
        self.assertEqual(self.turn("还有一条？", 102, private=True, kind="paused_segment"), WakeAction.WAIT)
        state = self.store.get("s")
        self.assertEqual((state.wait_until, state.next_retry_at), (0, 0))
        self.assertEqual((state.unread_count, state.quiet_until), (2, 222))
        self.assertEqual(self.turn("取消回复", 103, private=True, kind="paused_segment"), WakeAction.IGNORE)
        self.assertEqual(self.store.get("s").last_reason, "reply_cancelled")

    def test_disabled_wait_never_arms_a_timer(self) -> None:
        self.runtime = AgentRuntime(self.store, wait_seconds=0)
        self.assertEqual(self.turn("先别回复，我还没说完。", private=True), WakeAction.WAIT)
        self.assertEqual(self.store.get("s").wait_until, 0)
