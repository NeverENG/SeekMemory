"""Correction eligibility must be narrower than profile lookup, including on undo."""
import unittest

import test_dialogue_correction_integration as fixture


class CorrectionGuardsTest(unittest.IsolatedAsyncioTestCase):
    session = fixture.DialogueCorrectionTest.session
    asyncSetUp = fixture.DialogueCorrectionTest.asyncSetUp
    send = fixture.DialogueCorrectionTest.send
    extend = fixture.DialogueCorrectionTest._extend

    def seed(self, key, statement, evidence=None):
        self.db.sources.append_sources([fixture.Source(
            key, key, self.session, "speaker", "user", evidence or "我" + statement, self.original.at,
        )])
        root = fixture.make("memory", {"level": "fact", "text": "用户" + statement}, id=key,
                            subject_id="speaker", said_by="speaker", scope="private",
                            lineage=fixture.Lineage(sources=(key,)))
        self.db.artifacts.commit(root, expected_revision=0, op="create", source_ids=(key,))
        self.plugin.cache.load()
        self.extend(key + "-leaf", key)

    async def test_job_and_origin_revisions_leave_history_and_birthplace_untouched(self):
        for field, other, current, new in (
            ("职业", "以前是教师", "的职业是律师", "医生"),
            ("籍贯", "出生在北京", "的籍贯是厦门", "南京"),
        ):
            key = "other-" + field
            self.seed(key, other)
            command = f"更正，我的{field}是{new}"
            self.assertIn("未能确认", await self.send(command))
            self.seed(field, current)
            self.assertIn("已保存", await self.send(command))
            self.assertIn("已恢复", await self.send(f"撤销上次{field}更正"))
            for suffix in ("", "-leaf"):
                self.assertEqual(self.db.artifacts.get(key + suffix).header.revision, 1)
                self.assertEqual(self.db.artifacts.get(field + suffix).header.revision, 3)

    async def test_summary_cannot_promote_historical_or_unrelated_evidence(self):
        self.seed("job", "的职业是教师", "我以前是教师")
        self.seed("home", "的籍贯是北京", "我出生在北京")
        self.seed("other", "的职业是工程师", "他是工程师")
        before = list(self.db.ledger.entries())
        for command in ("把我的职业从教师改为医生", "更正，我的籍贯是南京", "把我的职业从工程师改成医生"):
            self.assertIn("未能确认", await self.send(command))
        self.assertEqual(list(self.db.ledger.entries()), before)

    async def test_former_job_in_command_is_not_a_new_occupation(self):
        self.seed("job", "的职业是工程师")
        for cmd in ("更正，我是以前的教师", "更正，我的职业是曾经的教师"):
            self.assertIn("未能确认", await self.send(cmd))
        self.assertEqual(self.plugin.cache.get("job-leaf").header.revision, 1)

    async def test_ambiguous_calls_never_change_tree_or_confirm_success(self):
        self.extend("first", "profile")
        self.extend("second", "first", "去过青岛")
        initial = {k: self.db.artifacts.get(k) for k in ("profile", "first", "second")}
        ledger = list(self.db.ledger.entries())
        for action in ("小明来帮忙了", "小李跑步", "小明唱歌", "小王读书", "小林去", "李四走", "小马跑"):
            prompt = await self.send("你记错了，我叫" + action)
            self.assertIn("未能确认", prompt)
            self.assertNotIn("已保存", prompt)
            self.assertNotIn("【你的记忆】", prompt)
            self.assertNotIn("青岛", prompt)
        self.assertEqual(list(self.db.ledger.entries()), ledger)
        for k, v in initial.items():
            self.assertEqual(v, self.plugin.cache.get(k))
            self.assertEqual(v, self.db.artifacts.get(k))

    async def test_explicit_name_survives_repeat_change_and_undo(self):
        self.extend("first", "profile")
        self.assertIn("已保存", await self.send("更正，我的姓名是张未来"))
        self.assertIn("未能确认", await self.send("更正，我的姓名是张未来"))
        self.assertIn("已保存", await self.send("更正，我叫林溪"))
        self.assertIn("已恢复", await self.send("撤销上次姓名更正"))
        self.assertEqual(self.plugin.cache.get("first").payload["text"], "用户叫张未来，喜欢摄影")
