"""Exercise correction through the same private hooks as restore and undo."""

from dataclasses import replace
import re
import unittest

import test_dialogue_correction_integration as dialogue
import test_correction_guards_integration as guards
import test_self_management_integration as controls
from services.self_management import memory_code


class ProfileLifecycleTest(unittest.IsolatedAsyncioTestCase):
    session = dialogue.DialogueCorrectionTest.session
    asyncSetUp = dialogue.DialogueCorrectionTest.asyncSetUp
    send = dialogue.DialogueCorrectionTest.send
    manage = controls.SelfManagementTest.send
    extend = dialogue.DialogueCorrectionTest._extend
    seed = guards.CorrectionGuardsTest.seed
    add_name = dialogue.DialogueCorrectionTest._add_name

    async def restart(self):
        await self.plugin.stop()
        await self.plugin.start()
        self.plugin.actions.message_factory = str
        self.db = self.plugin.store

    async def test_ambiguous_calls_roles_and_non_geographic_identifiers_do_not_write(self):
        self.extend("photo", "profile")
        self.seed("job", "的职业是教师")
        self.seed("home", "的籍贯是北京")
        before = list(self.db.ledger.entries())
        for body in ("我叫救护车", "我叫警察", "我叫消防车", "我叫老爸", "我叫保安",
                     "我是未成年人", "我是负责人", "我是经纪人", "我是监护人", "我是前律师"):
            with self.subTest(body):
                self.assertIn("未能确认", await self.send("你记错了，" + body))
        self.assertEqual(list(self.db.ledger.entries()), before)
        self.assertIn("已保存", await self.send("更正，我的职业是前端工程师"))
        self.assertIn("已保存", await self.send("更正，我的籍贯是安庆"))

    async def test_repeated_restore_restart_correct_and_undo_preserves_all_evidence(self):
        for _ in range(2):
            code = re.search(r"#[a-f0-9]{12}", await self.manage("查看我的记忆"))[0]
            restore = re.search(r"#[a-f0-9]{12}", await self.manage("确认遗忘 " + code))[0]
            self.assertIn("已恢复", await self.manage("确认恢复 " + restore))
        await self.restart()
        self.assertIn("已保存", await self.send("更正，我的姓名是林溪"))
        self.assertIn("已恢复", await self.send("撤销上次姓名更正"))
        self.assertIn("已保存", await self.send("更正，我的姓名是林泉"))
        head = self.db.artifacts.get("profile")
        self.assertEqual((head.header.revision, len(head.header.lineage.sources)), (8, 8))
        self.assertEqual(self.plugin.cache.get("profile"), head)
        self.assertTrue(self.db.ledger.verify())

    async def test_explicit_previous_value_selects_the_unique_latest_tree_for_undo(self):
        self.add_name("other")
        self.extend("photo", "profile")
        self.extend("trip", "photo", "去过南京")
        before = {k: self.db.artifacts.get(k) for k in ("profile", "other", "photo", "trip")}
        self.assertIn("未能确认", await self.send("更正，我叫林泉"))
        self.assertIn("已保存", await self.send("把我的姓名从林海改成江川"))
        await self.restart()
        self.assertIn("已恢复", await self.send("撤销上次姓名更正"))
        self.assertIn("未能确认", await self.send("撤销上次姓名更正"))
        for key, old in before.items():
            now = self.db.artifacts.get(key)
            self.assertEqual(now.payload, old.payload)
            self.assertEqual(now.header.revision, 1 if key == "other" else 3)
            self.assertEqual(self.plugin.cache.get(key), now)
        self.assertTrue(self.db.ledger.verify())

    async def test_reserve_last_source_for_undo_even_for_standalone_facts(self):
        for i in range(62):
            self.assertIn("已保存", await self.send("更正，我的姓名是" + ("林溪" if i % 2 else "林泉")))
        before = self.db.artifacts.get("profile")
        self.assertEqual(len(before.header.lineage.sources), 63)
        self.assertIn("未能确认", await self.send("更正，我叫江川"))
        self.assertEqual(self.db.artifacts.get("profile"), before)
        self.assertIn("已恢复", await self.send("撤销上次姓名更正"))
        final = self.db.artifacts.get("profile")
        self.assertEqual(len(final.header.lineage.sources), 64)
        self.assertIn("林泉", final.payload["text"])
        self.assertTrue(self.db.ledger.verify())

    async def test_governance_restoration_keeps_its_review_and_allows_targeted_correction(self):
        self.plugin.cfg["owner_umo"] = self.session
        self.add_name("other")
        keep = memory_code(self.session, "speaker", "profile", 1)
        target = memory_code(self.session, "speaker", "other", 1)
        self.assertIn("裁决预览", await self.manage(f"预览裁决 #{keep} #{target}"))
        await self.manage("核实记忆 #" + target)
        ready = await self.manage("核实记忆 #" + keep)
        result = await self.manage(re.search("确认治理 [0-9]{8}", ready)[0])
        restore = re.search("恢复编号 (#[0-9a-f]{12})", result)[1]
        self.assertIn("已恢复", await self.manage("确认恢复 " + restore))
        before = self.db.artifacts.get("other").header.lineage.sources
        self.assertIn("已保存", await self.send("把我的姓名从任宇改成许晨"))
        self.assertIn("已恢复", await self.send("撤销上次姓名更正"))
        after = self.db.artifacts.get("other")
        self.assertEqual(after.header.lineage.sources[:-2], before)
        self.assertEqual(after.payload["text"], "他叫任宇")
        self.assertTrue(self.db.ledger.verify())

    async def test_control_text_alone_does_not_substitute_for_historical_operations(self):
        art = self.db.artifacts.get("profile")
        for i, action in enumerate(("确认遗忘", "确认恢复"), start=1):
            code = memory_code(self.session, "speaker", "profile", i)
            key = "simulated" + str(i)
            self.db.sources.append_sources([dialogue.Source(
                key, key, self.session, "speaker", "user", action + " #" + code, self.original.at,
            )])
            lineage = replace(art.header.lineage, sources=(*art.header.lineage.sources, key))
            art = replace(art, header=replace(art.header, revision=i + 1, lineage=lineage))
            self.db.artifacts.commit(art, expected_revision=i, op="revise", source_ids=lineage.sources)
        self.plugin.cache.load()
        self.assertIn("未能确认", await self.send("更正，我的姓名是许晨"))
        self.assertEqual(self.db.artifacts.get("profile"), art)

    async def test_two_equal_time_corrections_have_no_unique_undo_target(self):
        self.add_name("other")
        self.assertIn("已保存", await self.send("把我的姓名从林海改成江川", "edit-one"))
        self.now -= 15
        self.assertIn("已保存", await self.send("把我的姓名从任宇改成林泉", "edit-two"))
        before = list(self.db.ledger.entries())
        self.assertIn("未能确认", await self.send("撤销上次姓名更正"))
        self.assertEqual(list(self.db.ledger.entries()), before)

    async def test_contrastive_name_corrections_also_reject_calls_and_titles(self):
        self.extend("photo", "profile")
        self.extend("trip", "photo", "去过南京")
        before = list(self.db.ledger.entries())
        for prefix in ("你记错了，我叫", "我不叫林海，我叫", "更正，我不叫林海,我叫"):
            for name in ("救护车", "王教授", "张总", "李师兄", "安静点", "欧阳老师"):
                with self.subTest(prefix=prefix, name=name):
                    self.assertIn("未能确认", await self.send(prefix + name))
        self.assertEqual(list(self.db.ledger.entries()), before)
        for key in ("profile", "photo", "trip"):
            self.assertEqual(self.plugin.cache.get(key).header.revision, 1)
        self.assertIn("已保存", await self.send("我不叫林海，我叫欧阳清风"))
        self.assertIn("欧阳清风", self.plugin.cache.get("trip").payload["text"])
        self.assertIn("已恢复", await self.send("撤销上次姓名更正"))
        self.assertTrue(self.db.ledger.verify())

    async def test_inactive_or_restored_latest_correction_never_undoes_older_tree(self):
        self.add_name("other")
        self.extend("photo", "profile")
        self.assertIn("已保存", await self.send("把我的姓名从林海改成张三"))
        self.assertIn("已保存", await self.send("把我的姓名从任宇改成李四"))
        code = memory_code(self.session, "speaker", "other", 2)
        restore = re.search(r"#[a-f0-9]{12}", await self.manage("确认遗忘 #" + code))[0]
        for restored in (False, True):
            if restored:
                self.assertIn("已恢复", await self.manage("确认恢复 " + restore))
            await self.restart()
            before = list(self.db.ledger.entries())
            self.assertIn("未能确认", await self.send("撤销上次姓名更正"))
            self.assertEqual(list(self.db.ledger.entries()), before)
            self.assertIn("李四", self.db.artifacts.get("other").payload["text"])
            for key in ("profile", "photo"):
                self.assertIn("张三", self.plugin.cache.get(key).payload["text"])
        self.assertTrue(self.db.ledger.verify())

    async def test_rejected_command_does_not_hide_the_latest_committed_edit(self):
        self.add_name("other")
        self.extend("photo", "profile")
        self.assertIn("已保存", await self.send("把我的姓名从林海改成张三"))
        self.assertIn("已保存", await self.send("把我的姓名从任宇改成李四"))
        self.assertIn("未能确认", await self.send("把我的姓名从张三改成吴警官"))
        await self.restart()
        self.assertIn("已恢复", await self.send("撤销上次姓名更正"))
        self.assertIn("任宇", self.plugin.cache.get("other").payload["text"])
        self.assertIn("张三", self.plugin.cache.get("photo").payload["text"])
        self.assertIn("未能确认", await self.send("撤销上次姓名更正"))

    async def test_honorifics_intentions_and_compound_statements_never_rewrite_a_tree(self):
        self.extend("photo", "profile")
        self.seed("job", "的职业是教师")
        self.seed("home", "的籍贯是北京")
        before = list(self.db.ledger.entries())
        for body in ("我叫吴警官", "我叫王队长", "我叫余社长", "我叫李馆长", "我叫王店长", "我叫赵站长", "我叫周大夫", "我的姓名是周大夫", "我的名字是许星但朋友叫我星星",
                     "我是未来的医生", "我是曾当过的司机", "我的职业是打算做律师",
                     "我的职业是教师但已退休", "我的籍贯是上海但我在北京长大",
                     "我的籍贯是杭州现在住北京", "把我的职业从教师改为将来的律师"):
            with self.subTest(body):
                self.assertIn("未能确认", await self.send("你记错了，" + body))
        self.assertEqual(list(self.db.ledger.entries()), before)
        self.assertIn("已保存", await self.send("更正，我的姓名是张未来"))
        self.assertIn("已保存", await self.send("更正，我的职业是全科医生"))
        self.assertIn("已保存", await self.send("更正，我的籍贯是浙江省杭州市"))

    async def test_single_profile_value_excludes_alternatives_and_lists(self):
        self.extend("photo", "profile")
        self.seed("job", "的职业是教师")
        self.seed("home", "的籍贯是北京")
        before = list(self.db.ledger.entries())
        for field, first, second in (("姓名", "张三", "李四"), ("职业", "医生", "护士"),
                                     ("籍贯", "上海", "北京")):
            for link in ("或", "和", "与", "及", "跟", "兼", "或是", "以及"):
                with self.subTest(field=field, link=link):
                    result = await self.send(f"更正，我的{field}是{first}{link}{second}")
                    self.assertNotIn("已保存", result)
        self.assertEqual(list(self.db.ledger.entries()), before)
        for body in ("我的姓名是陈和宁", "我的职业是调和师", "我的籍贯是内蒙古呼和浩特市"):
            self.assertIn("已保存", await self.send("更正，" + body))
        self.assertTrue(self.db.ledger.verify())
