"""Production owner timeline, visibility and governance separation over SQLite."""

from datetime import date, datetime, timezone
import re
import unittest
from unittest.mock import Mock, patch

from services.memory_lifecycle import lifecycle
import test_memory_quality_integration as fixture

DAY = date(2025, 12, 31)


class LifecycleTest(unittest.IsolatedAsyncioTestCase):
    session = fixture.MemoryQualityTest.session
    send = fixture.MemoryQualityTest.send

    async def asyncSetUp(self):
        await fixture.fixture.fixture.FollowupTest.asyncSetUp(self)
        self.plugin.cfg["owner_umo"] = self.session
        self.db = self.plugin.store
        self.services = self.plugin.services
        self.manager = self.services.management_service

    def add(self, key, text, day, *, source=None, scope="private", expires=None, links=()):
        row = fixture.fixture.Source(key, key, self.session, "speaker", "user",
                                     source or text, f"2025-05-{day:02d}T10:00:00+08:00")
        self.db.sources.append_sources([row])
        art = fixture.fixture.make("memory", {"level": "fact", "text": text}, id=key, scope=scope,
                                   subject_id="speaker", said_by="speaker", time={"expires": expires},
                                   lineage=fixture.fixture.Lineage(sources=(key, *links)))
        self.db.artifacts.commit(art, expected_revision=0, op="create", source_ids=art.header.lineage.sources)

    def read(self):
        before = list(self.db.ledger.entries())
        version = self.plugin.cache.version
        report = self.manager.memory_lifecycle(self.services.access_service, today=DAY)
        self.assertEqual(list(self.db.ledger.entries()), before)
        self.assertEqual(self.plugin.cache.version, version)
        self.provider.assert_not_awaited()
        return report

    async def test_expiry_never_returns_text_codes_or_commands(self):
        self.add("expired", "我收到秘密邀请", 1, expires="2025-05-30")
        self.add("hidden", "影子记录", 2, expires="2025-05-29", scope="shadow")
        report = self.read()
        self.assertEqual((report["checked"], report["expired"]), (1, 1))
        self.assertEqual(report["issues"][0]["timeline"], [
            {"date": "2025-05-01", "event": "statement", "code": None},
            {"date": "2025-05-30", "event": "expiry", "code": None},
        ])
        response = await self.send("/sm timeline")
        self.assertIn("2025-05-30", response)
        for text in ("秘密邀请", "影子记录", "2025-05-29", "确认遗忘", "预览去重"):
            self.assertNotIn(text, response)
        self.assertEqual(self.manager.memory_quality(self.services.access_service)["checked"], 0)
        self.assertEqual(self.db.artifacts.get("expired").header.state, "active")

    async def test_near_match_and_preference_shift_are_not_new_write_authorizations(self):
        self.add("coffee", "我爱喝咖啡", 1)
        self.add("coffee_again", "我喜欢喝咖啡", 2)
        self.add("tea", "我现在改喝红茶", 3)
        report = self.read()
        self.assertEqual((report["similar"], report["preference"]), (1, 1))
        for item in report["issues"]:
            codes = " ".join("#" + p["code"] for p in item["timeline"])
            for command in ("预览去重 ", "预览裁决 "):
                self.assertIn("未执行", await self.send(command + codes))
        self.assertEqual(self.read(), report)

    async def test_genuine_conflict_restoration_uses_original_dates(self):
        self.add("a", "我叫林海", 1)
        self.add("b", "我叫林溪", 4)
        report = self.read()
        self.assertEqual(report["conflict"], 1)
        first, last = report["issues"][0]["timeline"]
        await self.send(f"预览裁决 #{last['code']} #{first['code']}")
        await self.send("核实记忆 #" + last["code"])
        ready = await self.send("核实记忆 #" + first["code"])
        result = await self.send(re.search(r"确认治理 [0-9]{8}", ready)[0])
        self.assertFalse(self.read()["issues"])
        await self.send("确认恢复 " + re.search(r"恢复编号 (#[0-9a-f]{12})", result)[1])
        restored = self.read()["issues"][0]["timeline"]
        self.assertNotEqual(restored[0]["code"], first["code"])
        self.assertEqual([p["date"] for p in restored], ["2025-05-01", "2025-05-04"])

    async def test_unknown_evidence_policy_and_cross_chat_fail_closed(self):
        self.add("a", "我叫林海", 1)
        self.add("b", "我叫林溪", 4, links=("missing",))
        self.assertEqual(self.read()["checked"], 1)
        policy = Mock()
        policy.decide.side_effect = RuntimeError("CONFIDENTIAL")
        with patch.object(self.services.recall_service, "privacy_policy", policy):
            self.assertEqual(await self.send("记忆变迁"), "暂时无法核对记忆变迁，请稍后重试。")
        with patch.object(self.services.access_service, "may_recall", return_value=False):
            self.assertIsNone(self.read())
        self.assertIn("仅主人", await self.send("记忆变迁", "alt:FriendMessage:speaker"))

    async def test_temporal_qualifiers_in_source_survive_terse_extractions(self):
        self.add("past", "用户喜欢喝咖啡", 1, source="我以前喜欢喝咖啡")
        self.add("present", "用户喜欢喝红茶", 3, source="我现在喜欢喝红茶")
        self.add("other", "用户喜欢喝汽水", 4, source="我朋友喜欢喝汽水")
        result = self.read()
        self.assertEqual(result["preference"], 1)
        self.assertEqual(len(result["issues"][0]["timeline"]), 2)
        self.assertNotIn("咖啡", str(result))

    async def test_display_limits_preserve_a_distinct_comparison_and_recent_points(self):
        self.add("first", "我叫林海", 1)
        for day in range(2, 9):
            self.add(str(day), "我叫林溪", day)
        result = self.read()
        self.assertTrue(result["limited"])
        self.assertEqual([p["date"] for p in result["issues"][0]["timeline"]],
                         ["2025-05-01", "2025-05-02", "2025-05-07", "2025-05-08"])
        for day in range(10, 23):
            self.add(f"gone{day}", "临时事项", day, expires="2025-05-30")
        result = self.read()
        self.assertEqual((result["expired"], result["conflict"]), (13, 1))
        self.assertEqual(len(result["issues"]), 12)

    async def test_beijing_midnight_does_not_advance_host_expiry_or_hide_a_new_statement(self):
        # The host is on UTC. A statement at 16:01 UTC is on the next Beijing day.
        self.add("due", "仅今日有效", 1, expires="2025-05-02")
        self.add("past", "我叫林海", 1)
        for key, when, name in (("now", "16:01", "林溪"), ("future", "16:03", "林云")):
            row = fixture.fixture.Source(key, key, self.session, "speaker", "user",
                                         "我叫" + name, f"2025-05-02T{when}:00Z")
            self.db.sources.append_sources([row])
            art = fixture.fixture.make("memory", {"level": "fact", "text": row.text}, id=key,
                subject_id="speaker", said_by="speaker", scope="private",
                lineage=fixture.fixture.Lineage(sources=(key,)))
            self.db.artifacts.commit(art, expected_revision=0, op="create", source_ids=(key,))
        with patch("services.memory_lifecycle._local_clock") as clock:
            clock.return_value = datetime(2025, 5, 2, 16, 2, tzinfo=timezone.utc)
            report = lifecycle(self.manager.private_memories(), self.services.access_service)
            self.assertEqual((report["checked"], report["expired"], report["conflict"]), (3, 0, 1))
            self.assertEqual(report["issues"][0]["timeline"][-1]["date"], "2025-05-03")
            clock.return_value = datetime(2025, 5, 3, 0, 0, tzinfo=timezone.utc)
            report = lifecycle(self.manager.private_memories(), self.services.access_service)
            self.assertEqual((report["checked"], report["expired"]), (4, 1))

    async def test_less_enthusiasm_is_neither_rejection_nor_a_new_favorite(self):
        self.add("before", "我喜欢听民谣", 2)
        self.add("weaker", "我现在不太喜欢听民谣了", 3)
        self.add("other", "我喜欢听摇滚", 4)
        self.add("question", "我不怎么喜欢听摇滚吗", 6)
        self.add("guess", "我不喜欢听摇滚", 5, source="我不太喜欢听摇滚了")
        report = self.read()
        self.assertEqual(report["preference"], 1)
        self.assertEqual([p["date"] for p in report["issues"][0]["timeline"]],
                         ["2025-05-02", "2025-05-03"])
        self.assertNotIn("民谣", str(report))

    async def test_rekindled_preference_does_not_replace_other_interests(self):
        self.add("before", "我不喜欢看电影", 2)
        self.add("other", "我喜欢看话剧", 3)
        self.add("return", "用户喜欢看电影", 4, source="我重新喜欢看电影了")
        report = self.read()
        self.assertEqual(report["preference"], 1)
        self.assertEqual([p["date"] for p in report["issues"][0]["timeline"]],
                         ["2025-05-02", "2025-05-04"])

    async def test_reversal_reaches_private_summary_without_a_new_conclusion(self):
        self.add("late", "我重新喜欢喝红茶了", 9)
        self.add("early", "我喜欢喝红茶", 1)
        self.add("middle", "我不喜欢喝红茶", 4)
        before = list(self.db.ledger.entries())
        report = self.read()
        issue, = report["issues"]
        self.assertIn("回到", issue["reason"])
        self.assertEqual([p["date"] for p in issue["timeline"]], ["2025-05-01", "2025-05-04", "2025-05-09"])
        chat = await self.send("/sm_timeline")
        self.assertIn(issue["reason"], chat)
        self.assertIn(issue["advice"], chat)
        self.assertNotIn("红茶", str(report) + chat)
        self.assertEqual(before, list(self.db.ledger.entries()))
        self.assertEqual(self.read(), report)

    async def test_switch_requires_a_single_predecessor_and_keeps_new_chain_separate(self):
        for day, text in enumerate(("我喜欢喝豆浆", "我喜欢喝牛奶", "我现在改喝红茶",
                                    "我改喝绿茶", "我改喝红茶"), 1):
            self.add(f"phase{day}", text, day)
        issue, = self.read()["issues"]
        self.assertIn("回到", issue["reason"])
        self.assertEqual([p["date"] for p in issue["timeline"]], ["2025-05-03", "2025-05-04", "2025-05-05"])

    async def test_ambiguous_day_remains_visible_when_repeated_statements_fill_the_window(self):
        self.add("start", "我喜欢听民谣", 1)
        self.add("positive", "我喜欢听民谣", 2)
        self.add("negative", "我不喜欢听民谣", 2)
        for day in range(3, 10):
            self.add(f"later{day}", "我喜欢听民谣", day)
        report = self.read()
        self.assertTrue(report["limited"])
        issue, = report["issues"]
        self.assertIn("同一天", issue["reason"])
        self.assertNotIn("回到", issue["reason"])
        self.assertEqual(sum(p["date"] == "2025-05-02" for p in issue["timeline"]), 2)
        self.assertIn("暂不判断", issue["advice"])

    async def test_no_predecessor_chosen_by_code_when_polarities_tie(self):
        self.add("a", "我喜欢喝咖啡", 2)
        self.add("b", "我不喜欢喝咖啡", 2)
        self.add("c", "我改喝米浆", 3)
        self.assertFalse(self.read()["issues"])

    async def test_timeline_cannot_use_shadow_fact_to_explain_a_reversal(self):
        self.add("start", "我喜欢看电影", 1)
        self.add("hidden", "我不喜欢看电影", 2, scope="shadow")
        self.add("again", "我重新喜欢看电影", 3)
        self.assertFalse(self.read()["issues"])

    async def test_repeated_change_preserves_decisive_points_and_omits_raw_text(self):
        for day in range(1, 10):
            self.add(f"id{day}", "我叫林海" if day % 2 else "我叫江川", day)
        report = self.read()
        self.assertTrue(report["limited"])
        issue, = report["issues"]
        self.assertIn("反复", issue["reason"])
        self.assertEqual([p["date"] for p in issue["timeline"]],
                         ["2025-05-06", "2025-05-07", "2025-05-08", "2025-05-09"])
        self.assertNotIn("林海", str(report))
        self.assertNotIn("江川", str(report))

    async def test_same_day_retrospective_is_not_a_current_contradiction(self):
        self.add("past", "我以前喜欢喝红茶", 1)
        self.add("now", "我现在不喜欢喝红茶", 1)
        self.add("again", "我不喜欢喝红茶", 2)
        issue, = self.read()["issues"]
        self.assertEqual(issue["kind"], "preference")
        self.assertNotIn("同一天", issue["reason"])
        self.assertNotIn("回到", issue["reason"])

    async def test_retrospective_switch_cannot_clear_multiple_current_interests(self):
        self.add("tea", "我喜欢喝红茶", 1)
        self.add("coffee", "我喜欢喝咖啡", 2)
        self.add("then", "我以前改喝可乐", 3)
        self.add("now", "我改喝牛奶", 4)
        self.assertFalse(self.read()["issues"])

    async def test_restatement_preserves_a_single_return_to_the_previous_preference(self):
        for day, text in enumerate(("我喜欢喝红茶", "我改喝咖啡", "我喜欢喝咖啡", "我改喝红茶"), 1):
            self.add(f"p{day}", text, day)
        issue, = self.read()["issues"]
        self.assertIn("回到", issue["reason"])
        self.assertEqual([p["date"] for p in issue["timeline"]],
                         ["2025-05-01", "2025-05-02", "2025-05-03", "2025-05-04"])

    async def test_recent_agreement_needs_two_distinct_visible_dates(self):
        self.add("earliest", "我叫林海", 1)
        self.add("second", "我叫江川", 2)
        self.add("third", "我叫清泉", 3)
        self.add("fourth", "我叫清泉", 4)
        self.add("repeat", "我叫清泉", 4)
        issue, = self.read()["issues"]
        self.assertIn("多日一致", issue["reason"])
        self.assertEqual([p["date"] for p in issue["timeline"]],
                         ["2025-05-01", "2025-05-02", "2025-05-03", "2025-05-04"])
