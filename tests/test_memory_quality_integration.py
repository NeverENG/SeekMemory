"""Review current facts through the production plugin, including explicit human decisions."""

import re
import unittest
from unittest.mock import Mock, patch

import test_dialogue_correction_integration as fixture


class MemoryQualityTest(unittest.IsolatedAsyncioTestCase):
    session = fixture.DialogueCorrectionTest.session

    async def asyncSetUp(self):
        await fixture.DialogueCorrectionTest.asyncSetUp(self)
        self.plugin.cfg["owner_umo"] = self.session
        self.services = self.plugin.services
        self.manager = self.services.management_service

    def add(self, key, text="他叫林海", *, original="我叫林海", linked=None, subject="speaker"):
        row = fixture.Source(key, key, self.session, "speaker", "user", original, self.original.at)
        self.db.sources.append_sources([row])
        art = fixture.make("memory", {"level": "fact", "text": text}, id=key, subject_id=subject,
                           said_by="speaker", scope="private", lineage=fixture.Lineage(sources=(key,)))
        self.db.artifacts.commit(art, expected_revision=0, op="create", source_ids=linked or (key,))

    def inspect(self):
        before = list(self.db.ledger.entries())
        report = self.manager.memory_quality(self.services.access_service)
        self.assertEqual(list(self.db.ledger.entries()), before)
        self.assertTrue(self.db.ledger.verify())
        self.provider.assert_not_awaited()
        return report

    async def send(self, text, session=""):
        self.now += 30
        event = fixture.fixture.Event(str(self.now))
        event.created_at = self.now
        event.message_str = text
        event.unified_msg_origin = session or self.session
        event.stop_event = Mock()
        before = len(self.sent)
        await self.plugin.hooks.buffer_message(event)
        event.stop_event.assert_called_once()
        self.provider.assert_not_awaited()
        return self.sent[-1][1] if len(self.sent) > before else ""

    async def test_only_explicit_confirmation_can_remove_a_duplicate_and_invalidate_the_code(self):
        self.add("other")
        report = self.inspect()
        self.assertEqual(report["duplicate"], 1)
        issue = report["issues"][0]
        body = await self.send("/sm quality")
        self.assertNotIn("林海", body)
        self.assertEqual(set(re.findall(r"#([0-9a-f]{12})", body)), set(issue["codes"]))
        code = "#" + issue["codes"][0]
        self.assertIn("来源日期", await self.send("查看记忆来源 " + code))
        self.assertEqual(report, self.inspect())
        self.assertIn("已遗忘", await self.send("确认遗忘 " + code))
        self.assertIn("不可用", await self.send("查看记忆来源 " + code))
        self.assertEqual(self.inspect()["issues"], [])

    async def test_identity_and_disclosure_are_checked_before_showing_any_results(self):
        self.add("other")
        denied = await self.send("记忆体检", "alt:FriendMessage:speaker")
        self.assertIn("仅主人", denied)
        self.assertNotIn("重复", denied)
        self.assertNotIn("#", denied)
        policy = Mock()
        policy.decide.side_effect = RuntimeError("confidential")
        with patch.object(self.services.recall_service, "privacy_policy", policy):
            self.assertEqual(await self.send("记忆体检"), "暂时无法核对记忆，请稍后重试。")
        for owner in ("", "x:GroupMessage:speaker", " :FriendMessage:speaker"):
            self.plugin.cfg["owner_umo"] = owner
            self.assertIsNone(self.inspect())

    async def test_missing_links_never_produce_actionable_codes_or_reveal_foreign_claims(self):
        self.add("partial", linked=("old",))
        foreign = fixture.Source("elsewhere", "elsewhere", "x:FriendMessage:speaker",
                                 "speaker", "user", "不应显示", self.original.at)
        self.db.sources.append_sources([foreign])
        self.add("mixed", linked=("mixed", "elsewhere"))
        report = self.inspect()
        self.assertEqual(report["checked"], 2)
        self.assertEqual(report["evidence"], 1)
        self.assertEqual(report["issues"][0]["codes"], [])
        self.assertNotIn("不应显示", str(report))

    async def test_extraction_mismatch_is_not_a_user_conflict(self):
        self.add("mismatch", "用户叫陈林", original="我叫李林")
        report = self.inspect()
        self.assertEqual((report["conflict"], report["evidence"]), (0, 1))
        self.assertIn("抽取偏差", report["issues"][0]["advice"])
        for text in ("陈林", "李林", self.session, "mismatch"):
            self.assertNotIn(text, str(report))

    async def test_historical_or_tentative_evidence_cannot_establish_current_conflict(self):
        self.add("old_name", "用户叫陈林", original="我以前叫陈林")
        self.add("possible", "用户叫李林", original="我可能叫李林")
        self.assertFalse(self.inspect()["issues"])
        self.add("current", "用户叫王秋", original="我叫王秋")
        report = self.inspect()
        self.assertEqual(report["conflict"], 1)
        self.assertEqual(len(report["issues"][0]["codes"]), 2)

    async def test_paraphrase_needs_independent_current_evidence(self):
        self.add("historic", "主人叫林海", original="我以前叫林海")
        self.assertFalse(self.inspect()["issues"])
        self.add("current", "用户叫林海")
        report = self.inspect()
        self.assertEqual(report["duplicate"], 1)
        self.assertEqual(len(report["issues"][0]["codes"]), 2)
        self.assertNotIn("林海", str(report))

    async def test_bounded_window_and_no_uncapped_reads(self):
        for index in range(119):
            self.add(f"item{index}", f"我收藏第{index}枚徽章")
        self.add("zzz", linked=("old", "zzz"), subject="owner")
        with patch.object(self.db.artifacts, "list", side_effect=AssertionError()):
            report = self.inspect()
        self.assertEqual(report["checked"], 119)
        self.assertTrue(report["limited"])
