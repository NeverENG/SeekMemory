"""Follow a plan once after a private return without reviving private or forgotten memories."""

from importlib import import_module
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

with patch.dict(sys.modules):
    import test_proactive_followup_integration as fixture
    package = Path(__file__).resolve().parents[1].name
    artifact = import_module(f"{package}.core.artifact")
    Source = import_module(f"{package}.core.source").Source


class ContinuityTest(unittest.IsolatedAsyncioTestCase):
    session = fixture.FollowupTest.session

    async def asyncSetUp(self):
        await fixture.FollowupTest.asyncSetUp(self)
        self.plugin.cfg["proactive_enabled"] = False

    async def return_prompt(self, text: str = "我回来啦"):
        self.now += 86400
        event = fixture.Event(str(self.now))
        event.created_at = self.now
        event.unified_msg_origin = self.session
        event.message_str = text
        await self.plugin.hooks.buffer_message(event)
        request = SimpleNamespace(system_prompt="BASE")
        before = list(self.plugin.store.ledger.entries())
        await self.plugin.hooks.inject_memory(event, request)
        self.assertEqual(list(self.plugin.store.ledger.entries()), before)
        self.assertFalse(self.sent)
        self.provider.assert_not_awaited()
        return request.system_prompt

    async def test_first_return_only_and_no_verbatim_input(self):
        await fixture.FollowupTest.accept(self, "我明天上午准备参加面试")
        prompt = await self.return_prompt()
        self.assertIn("【跨天续聊】", prompt)
        self.assertIn("面试", prompt)
        self.assertIn("问候", prompt)
        self.assertNotIn("上午准备参加", prompt)
        self.assertNotIn("【跨天续聊】", await self.return_prompt())

    async def test_evening_greeting_keeps_the_plan_without_assuming_an_outcome(self):
        await fixture.FollowupTest.accept(self, "我明天上午要搬家")
        prompt = await self.return_prompt("晚上好呀！")
        self.assertIn("问候", prompt)
        self.assertIn("之前说的搬家怎么样了？", prompt)
        self.assertNotIn("上午要搬家", prompt)

    async def test_postponement_without_topic_stops_the_cue(self):
        await fixture.FollowupTest.accept(self, "我明天有演出")
        self.now += 5
        await fixture.FollowupTest.accept(self, "延期了")
        self.assertNotIn("【跨天续聊】", await self.return_prompt())

    async def test_explicit_resume_does_not_require_an_extra_greeting(self):
        await fixture.FollowupTest.accept(self, "我明天要搬家")
        prompt = await self.return_prompt("咱们接着聊昨天的话题吧")
        self.assertIn("搬家", prompt)
        self.assertNotIn("问候", prompt)

    async def test_forgotten_plan_cannot_reappear_from_immutable_evidence(self):
        await fixture.FollowupTest.accept(self, "我明天要答辩")
        db = self.plugin.store
        source = db.sources.latest_user_source(self.session)["id"]
        art = artifact.make("memory", {"level": "fact", "text": "用户明天答辩", "tags": []},
                            id="plan", subject_id="speaker", said_by="speaker", scope="private",
                            lineage=artifact.Lineage(sources=(source,)))
        db.artifacts.commit(art, expected_revision=0, op="create", source_ids=(source,))
        db.artifacts.commit(artifact.revise(art, state="forgotten"), expected_revision=1,
                            op="forget", source_ids=(source,))
        self.plugin.cache.load()
        self.assertNotIn("答辩", await self.return_prompt())

    async def test_wrong_speaker_and_other_private_session_never_supply_topic(self):
        from datetime import datetime, timezone
        at = datetime.fromtimestamp(self.now, timezone.utc).isoformat()
        self.plugin.store.sources.append_sources([
            Source("wrong", "wrong", self.session, "other", "user", "我明天比赛", at),
            Source("other", "other", "bot2:FriendMessage:speaker", "speaker", "user", "我明天考试", at),
        ])
        self.assertNotIn("【跨天续聊】", await self.return_prompt())

    async def test_unavailable_source_history_keeps_original_prompt(self):
        await fixture.FollowupTest.accept(self, "我明天要考试")
        with patch.object(self.plugin.store.sources, "session_sources", side_effect=RuntimeError):
            self.assertEqual(await self.return_prompt(), "BASE")
