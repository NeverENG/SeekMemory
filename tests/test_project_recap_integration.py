"""Requested calendar windows, role direction and privacy across host restarts."""

from contextlib import AsyncExitStack
import unittest

import test_continuity_integration as fixture


class ProjectRecapTest(unittest.IsolatedAsyncioTestCase):
    async def recap(self, *updates, question="上个月的短篇，聊到哪了？", days=20):
        async with AsyncExitStack() as stack:
            host = fixture.ContinuityTest()
            host.addCleanup = stack.callback
            host.addAsyncCleanup = stack.push_async_callback
            await host.asyncSetUp()
            start = host.now  # Friday January 15, 2027.
            for offset, line in ((0, "我开始写短篇"), *updates):
                host.now = start + offset * 86400
                await fixture.fixture.FollowupTest.accept(host, line)
            await host.plugin.stop()
            await host.plugin.start()
            prompt = await host.return_prompt(question, seconds=start + days * 86400 - host.now)
            return prompt.partition("【跨天续聊】")[2]

    async def test_recap_is_as_of_requested_calendar_window(self):
        half = (1, "我的短篇已经准备了一半")
        submitted = "我的短篇已经提交了"
        for question, days, after in (("上个月的短篇，聊到哪了？", 20, 18), ("上周的短篇，聊到哪了？", 7, 5)):
            with self.subTest(question=question):
                cue = await self.recap(half, (after, submitted), question=question, days=days)
                self.assertIn("一半", cue)
                self.assertNotIn("提交", cue)
                self.assertFalse(await self.recap((after, submitted), question=question, days=days))
        self.assertIn("提交", await self.recap(half, (2, submitted)))

    async def test_denied_feedback_is_not_asked_twice(self):
        wait = (1, "我的短篇还在等反馈")
        cue = await self.recap(wait, (18, "我还没收到反馈呀"), question="继续聊上个月的短篇吧")
        self.assertIn("不要再问结果", cue)
        self.assertNotIn("后来收到反馈了吗", cue)
        for line in ("麻烦清空前面讲的事情", "姐姐回复了意见", "我已经收到了几条建议"):
            self.assertFalse(await self.recap(wait, (18, line)))

    async def test_current_stop_still_suppresses_past_month(self):
        for line in ("不准再问了", "请勿再次提及", "我不准你再提", "请清空刚才的记忆",
                     "停止追问", "我是说禁止你以后再提", "请勿再向任何人提起", "麻烦你把刚刚说的话从记忆里抹掉",
                     "室友拿到了反馈，但请勿再聊", "不准再问我这个话题", "暂时不要再追问"):
            with self.subTest(line=line):
                self.assertFalse(await self.recap((1, "我的短篇还在等反馈"), (19, line)))

    async def test_only_a_distinct_recipient_or_subject_preserves_the_wait(self):
        for line in ("我的绘本已经终止了", "我的小说已经结束了", "我还没有收到反馈呢", "朋友收到了老师给的反馈",
                     "我的另一份稿子已经撤稿了", "室友收到了答复啦"):
            with self.subTest(line=line):
                self.assertIn("等待反馈", await self.recap((1, "我的短篇还在等反馈"), (2, line)))
        for line in ("朋友给出了反馈", "朋友也给了意见", "我的项目已经终止了", "朋友给我发来反馈",
                     "我还没收到反馈呢，不过已经撤稿了", "我的这件事已经结束了"):
            with self.subTest(line=line):
                self.assertFalse(await self.recap((1, "我的短篇还在等反馈"), (2, line)))
