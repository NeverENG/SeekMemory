"""Same-session private memory control via the real host hook and action port."""

from __future__ import annotations

from dataclasses import replace
import re
import unittest
from unittest.mock import Mock, patch

import test_dialogue_correction_integration as fixture


class SelfManagementTest(unittest.IsolatedAsyncioTestCase):
    session = fixture.DialogueCorrectionTest.session

    async def asyncSetUp(self):
        await fixture.DialogueCorrectionTest.asyncSetUp(self)

    async def send(self, text):
        self.now += 15
        event = fixture.fixture.Event(str(self.now))
        event.created_at = self.now
        event.unified_msg_origin = self.session
        event.message_str = text
        event.stop_event = Mock()
        size = len(self.sent)
        await self.plugin.hooks.buffer_message(event)
        event.stop_event.assert_called_once()
        self.provider.assert_not_awaited()
        self.assertEqual(len(self.sent), size + 1)
        self.assertEqual(self.sent[-1][0], self.session)
        return self.sent[-1][1]

    def add_fact(self, key, text, sources=("old",), scope="private", subject="speaker"):
        art = fixture.make("memory", {"level": "fact", "text": text}, id=key,
                           subject_id=subject, said_by="speaker", scope=scope,
                           lineage=fixture.Lineage(sources=sources))
        self.db.artifacts.commit(art, expected_revision=0, op="create", source_ids=sources)

    async def test_pages_only_count_disclosable_facts_in_this_conversation(self):
        other = fixture.Source("other", "other", "alt:FriendMessage:speaker", "speaker", "user",
                               "不应显示", self.original.at)
        self.db.sources.append_sources([other])
        for i in range(7):
            self.add_fact(f"z{i}", "不应显示", ("other", "old"))
        self.add_fact("shadow", "不应显示", scope="shadow")
        self.add_fact("foreign", "不应显示", subject="stranger")
        self.add_fact("legacy", "不应显示", sources=())
        self.plugin.cache.load()
        page = await self.send("查看我的记忆")
        self.assertIn("林海", page)
        self.assertNotIn("不应显示", page)
        self.assertNotIn("下一页", page)
        for i in range(5):
            self.add_fact(f"q{i}", f"本地事实{i}")
        self.plugin.cache.load()
        first = await self.send("查看我的记忆")
        second = await self.send("查看我的记忆 2")
        self.assertIn("下一页", first)
        self.assertNotIn("下一页", second)
        self.assertEqual(len(set(re.findall(r"#[a-f0-9]{12}", first + second))), 6)

    async def test_private_access_never_bypasses_a_failed_disclosure_policy(self):
        policy = Mock()
        policy.decide.side_effect = RuntimeError("unavailable")
        with patch.object(self.plugin.services.recall_service, "privacy_policy", policy):
            self.assertNotIn("林海", await self.send("查看我的记忆"))
        policy.decide.assert_called_once()

    async def test_policy_and_scope_are_rechecked_even_after_list(self):
        code = re.search(r"#[a-f0-9]{12}", await self.send("查看我的记忆"))[0]
        old = self.db.artifacts.get("profile")
        shadow = replace(old, header=replace(old.header, scope="shadow", revision=2))
        self.db.artifacts.commit(shadow, expected_revision=1, op="revise", source_ids=("old",))
        for command in ("查看记忆来源 ", "查看记忆历史 "):
            reply = await self.send(command + code)
            self.assertIn("不可用", reply)
            self.assertNotIn("林海", reply)

    async def test_forget_and_restore_survive_restart_and_control_real_recall(self):
        async def question():
            return await fixture.DialogueCorrectionTest.send(self, "我叫什么名字？")

        async def restart():
            await self.plugin.stop()
            await self.plugin.start()
            self.plugin.actions.message_factory = str
            self.db = self.plugin.store

        self.assertIn("林海", await question())
        code = re.search(r"#[a-f0-9]{12}", await self.send("查看我的记忆"))[0]
        result = await self.send("确认遗忘 " + code)
        new_code = re.search(r"#[a-f0-9]{12}", result)[0]
        self.assertNotEqual(new_code, code)
        self.assertNotIn("林海", await question())
        await restart()
        self.assertNotIn("林海", await question())
        self.assertIn(new_code, await self.send("查看已遗忘记忆"))
        self.assertIn("不可用", await self.send("确认恢复 " + code))
        self.assertIn("已恢复", await self.send("确认恢复 " + new_code))
        self.assertIn("林海", await question())
        await restart()
        self.assertIn("林海", await question())
        self.assertEqual([v["op"] for v in self.db.artifacts.history("profile")], ["create", "forget", "revise"])
        self.assertEqual(len(self.db.artifacts.get("profile").header.lineage.sources), 3)
        self.assertEqual(self.original.content_hash, self.db.sources.sources_by_ids(["old"])["old"].content_hash)
        self.assertTrue(self.db.ledger.verify())

    async def test_admin_forgotten_memory_not_listed_or_restorable(self):
        art = self.db.artifacts.get("profile")
        retired = replace(art, header=replace(art.header, state="forgotten", revision=2))
        self.db.artifacts.commit(retired, expected_revision=1, op="forget", source_ids=("old",))
        self.assertNotRegex(await self.send("查看已遗忘记忆"), r"#[a-f0-9]{12}")

    async def test_failed_write_has_no_effect_on_cache_or_ledger(self):
        code = re.search(r"#[a-f0-9]{12}", await self.send("查看我的记忆"))[0]
        before = list(self.db.ledger.entries())
        with patch.object(self.db.artifacts, "commit", side_effect=RuntimeError("unavailable")):
            self.assertIn("未能确认", await self.send("确认遗忘 " + code))
        self.assertEqual(before, list(self.db.ledger.entries()))
        self.assertEqual(self.plugin.cache.get("profile").header.revision, 1)

    async def test_delivery_failure_never_marks_an_unread_message_as_delivered(self):
        from unittest.mock import AsyncMock
        event = fixture.fixture.Event("failed")
        event.created_at = self.now
        event.unified_msg_origin = self.session
        event.message_str = "查看我的记忆"
        event.stop_event = Mock()
        with patch.object(self.plugin.actions.context, "send_message", AsyncMock(return_value=False)):
            await self.plugin.hooks.buffer_message(event)
        self.assertEqual(self.plugin.services.runtime.store.get(self.session).unread_count, 1)
        self.provider.assert_not_awaited()

    async def test_failed_cache_publication_reloads_committed_state(self):
        code = re.search(r"#[a-f0-9]{12}", await self.send("查看我的记忆"))[0]
        with patch.object(self.plugin.cache, "remove", side_effect=RuntimeError("unavailable")):
            self.assertIn("已遗忘", await self.send("确认遗忘 " + code))
        self.assertIsNone(self.plugin.cache.get("profile"))
        self.assertEqual(self.db.artifacts.get("profile").header.state, "forgotten")

    async def test_original_codes_and_pages_work_past_one_thousand_newer_facts(self):
        code = re.search(r"#[a-f0-9]{12}", await self.send("查看我的记忆"))[0]
        for i in range(1000):
            self.add_fact(f"z{i:04}", f"新事实{i}")
        self.assertIn(code, await self.send("查看我的记忆 201"))
        self.assertIn("创建", await self.send("查看记忆历史 " + code))
        receipt = await self.send("确认遗忘 " + code)
        restore = re.search(r"#[a-f0-9]{12}", receipt)[0]
        for i in range(1000):
            old = self.db.artifacts.get(f"z{i:04}")
            retired = replace(old, header=replace(old.header, state="forgotten", revision=2))
            self.db.artifacts.commit(retired, expected_revision=1, op="forget", source_ids=("old",))
        result = await self.send("查看已遗忘记忆")
        self.assertIn(restore, result)
        self.assertNotIn("新事实", result)
        self.assertNotIn("林海", result)
        self.assertIn("已恢复", await self.send("确认恢复 " + restore))
        self.assertEqual(self.db.artifacts.get("profile").header.state, "active")
        self.assertIn("不可用", await self.send("确认恢复 " + restore))
        self.assertTrue(self.db.ledger.verify())
