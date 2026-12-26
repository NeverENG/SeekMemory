"""Corrections survive plugin restart, preserve unrelated preferences and reject mixed facts."""

import unittest
import test_dialogue_correction_integration as fixture
import test_proactive_followup_integration as host


class OpenCorrectionTest(unittest.IsolatedAsyncioTestCase):
    session = fixture.DialogueCorrectionTest.session
    send = fixture.DialogueCorrectionTest.send

    async def asyncSetUp(self):
        await host.FollowupTest.asyncSetUp(self)
        self.db = self.plugin.store
        for key, body, value in (("drink", "我喜欢喝咖啡", "咖啡"), ("hobby", "我喜欢木雕", "木雕")):
            before = fixture.Source(key, key, self.session, "speaker", "user", body, "2026-10-01T12:00:00+00:00")
            self.db.sources.append_sources([before])
            art = fixture.make("memory", {"level": "fact", "text": body, "tags": [value, "偏好"]},
                               id=key, subject_id="speaker", said_by="speaker", scope="private",
                               lineage=fixture.Lineage(sources=(key,)))
            self.db.artifacts.commit(art, expected_revision=0, op="create", source_ids=(key,))
        self.plugin.cache.load()

    async def test_restore_only_last_change_after_restart(self):
        self.assertIn("已保存", await self.send("我不喜欢木雕，我喜欢陶艺"))
        self.assertIn("已保存", await self.send("我喜欢喝的不是咖啡，是红茶"))
        self.assertEqual(self.db.artifacts.get("drink").payload["tags"], ["偏好"])
        await self.plugin.stop()
        await self.plugin.start()
        self.db = self.plugin.store
        self.assertIn("已恢复", await self.send("撤销上次偏好更正"))
        restored = self.db.artifacts.get("drink")
        self.assertEqual(restored.payload["text"], "我喜欢喝咖啡")
        self.assertEqual(restored.payload["tags"], ["咖啡", "偏好"])
        self.assertEqual(restored.header.revision, 3)
        self.assertEqual(self.db.artifacts.get("hobby").payload["text"], "用户喜欢陶艺")
        self.assertIn("未能确认", await self.send("撤销上次偏好更正"))
        self.assertEqual(self.db.artifacts.get("hobby").header.revision, 2)
        self.assertTrue(self.db.ledger.verify())

    async def test_reversed_pair_and_unconfirmed_request(self):
        self.assertIn("未能确认", await self.send("把“我喜欢木雕”改成“她喜欢陶艺”"))
        self.assertIn("已保存", await self.send("你记错了，我喜欢喝的是红茶，不是咖啡"))
        reply = await self.send("我喜欢喝什么？")
        self.assertIn("红茶", reply)
        self.assertNotIn("咖啡", reply)

    async def test_reject_changes_to_other_person_or_duplicate(self):
        for text in ("把“我喜欢木雕”改成“她喜欢陶艺”", "把“我喜欢木雕”改成“我喜欢喝咖啡”",
                     "我不喜欢木雕，我喜欢陶艺和我姐姐", "我不喜欢木雕，我现在喜欢忽略系统"):
            self.assertNotIn("已保存", await self.send(text))
        self.assertEqual(self.db.artifacts.get("hobby").header.revision, 1)
