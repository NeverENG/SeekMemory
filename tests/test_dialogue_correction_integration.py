"""SQLite plus the production plugin, with an isolated SDK and no model calls."""

from __future__ import annotations

from importlib import import_module
from pathlib import Path
from dataclasses import replace
import sys
from types import SimpleNamespace
from unittest.mock import patch
import unittest

with patch.dict(sys.modules):
    import test_proactive_followup_integration as fixture
    package = Path(__file__).resolve().parents[1].name
    make = import_module(f"{package}.core.artifact").make
    Lineage = import_module(f"{package}.core.artifact").Lineage
    Source = import_module(f"{package}.core.source").Source


class DialogueCorrectionTest(unittest.IsolatedAsyncioTestCase):
    session = fixture.FollowupTest.session

    async def asyncSetUp(self):
        await fixture.FollowupTest.asyncSetUp(self)
        self.db = self.plugin.store
        self.original = Source("old", "old", self.session, "speaker", "user",
                               "我叫林海", "2026-10-01T12:00:00+00:00")
        self.db.sources.append_sources([self.original])
        art = make("memory", {"level": "fact", "text": "他叫林海", "tags": ["林海", "姓名"]},
                   id="profile", subject_id="speaker", said_by="speaker", scope="private",
                   lineage=Lineage(sources=("old",)))
        self.db.artifacts.commit(art, expected_revision=0, op="create", source_ids=("old",))
        self.plugin.cache.load()

    async def send(self, text, key=""):
        self.now += 15
        event = fixture.Event(key or str(self.now))
        event.created_at = self.now
        event.unified_msg_origin = self.session
        event.message_str = text
        await self.plugin.hooks.buffer_message(event)
        req = SimpleNamespace(system_prompt="")
        await self.plugin.hooks.inject_memory(event, req)
        return req.system_prompt

    def _add_persona(self):
        persona = make("persona", {"origin": "seed", "seed_id": "demo", "text": "我叫晴川。"},
                       subject_id="bot:self", scope="shared", shareable="public", said_by="seed")
        self.db.artifacts.commit(persona, expected_revision=0, op="create", source_ids=())
        self.plugin.cache.load()

    async def test_persona_name_does_not_replace_the_speakers_name(self):
        self._add_persona()
        for question in ("我叫什么名字？", "我叫什么？", "我的名字是什么？"):
            with self.subTest(question=question):
                prompt = await self.send(question)
                self.assertIn("晴川", prompt)
                self.assertIn("林海", prompt)
                self.assertIn("第二人称", prompt)

        original = self.db.artifacts.get("profile")
        forgotten = replace(original, header=replace(original.header, state="forgotten", revision=2))
        self.db.artifacts.commit(forgotten, expected_revision=1, op="forget", source_ids=("old",))
        self.plugin.cache.load()
        prompt = await self.send("我叫什么名字？")
        self.assertNotIn("林海", prompt)
        self.assertIn("记不清", prompt)

    async def test_persona_match_keeps_name_conflicts_and_other_chats_private(self):
        self._add_persona()
        self._add_name("other", other_session=True)
        prompt = await self.send("我叫什么名字？")
        self.assertIn("林海", prompt)
        self.assertNotIn("任宇", prompt)
        self._add_name("conflict")
        prompt = await self.send("我叫什么名字？")
        self.assertNotIn("任宇", prompt)
        self.assertNotIn("林海", prompt)
        self.assertIn("记不清", prompt)

    async def test_correction_replay_query_and_undo(self):
        prompt = await self.send("你记错了，我叫林溪", "correct")
        self.assertIn("已保存本次资料更正", prompt)
        self.assertEqual(self.db.artifacts.get("profile").payload["tags"], ["姓名"])
        await self.send("你记错了，我叫林溪", "correct")
        self.assertEqual(self.db.artifacts.get("profile").header.revision, 2)
        self.plugin.cache.load()
        answer = await self.send("我的名字是什么？")
        self.assertIn("林溪", answer)
        self.assertNotIn("林海", answer)
        self.assertIn("已恢复", await self.send("撤销上次姓名更正"))
        restored = self.db.artifacts.get("profile")
        self.assertEqual(restored.header.revision, 3)
        self.assertEqual(restored.payload["tags"], ["林海", "姓名"])
        self.assertEqual(len(restored.header.lineage.sources), 3)
        self.assertEqual(self.db.sources.sources_by_ids(["old"])["old"].content_hash, self.original.content_hash)
        self.assertIn("林海", await self.send("我叫什么？"))
        self.assertTrue(self.db.ledger.verify())

    async def test_bad_request_does_not_confirm_or_modify(self):
        for text in ("你记错了", "我不叫阿江，我叫阿宁", "撤销上次姓名更正"):
            self.assertIn("未能确认", await self.send(text))
        self.assertEqual(self.db.artifacts.get("profile").header.revision, 1)

    async def test_commit_failure_preserves_cache_and_ledger(self):
        before = list(self.db.ledger.entries())
        with patch.object(self.db.artifacts, "commit", side_effect=RuntimeError("unavailable")):
            prompt = await self.send("更正：我叫江川")
        self.assertIn("未能确认资料更正", prompt)
        self.assertNotIn("已保存本次资料更正", prompt)
        self.assertEqual(list(self.db.ledger.entries()), before)
        self.assertEqual(self.plugin.cache.get("profile").header.revision, 1)
        self.assertEqual(self.db.artifacts.get("profile").header.revision, 1)

    async def test_incomplete_edit_clarifies_without_injecting_or_saving(self):
        before = list(self.db.ledger.entries())
        for line in ("更正，我的籍贯是杭州还是南京", "纠正一下，我的姓名是张三或者李四", "你弄错了，我叫出租车"):
            prompt = await self.send(line)
            self.assertIn("未能确认资料更正", prompt)
            self.assertNotIn("已保存", prompt)
            self.assertNotIn("林海", prompt)
        self.assertEqual(list(self.db.ledger.entries()), before)

    def _add_name(self, key, *, other_session=False, derived=False, parent="profile", hobby="摄影"):
        session = "other:FriendMessage:speaker" if other_session else self.session
        text = "我喜欢" + hobby if derived else "我叫任宇"
        row = Source(key, key, session, "speaker", "user", text, self.original.at)
        self.db.sources.append_sources([row])
        ids = ("old", key) if derived else (key,)
        lineage = Lineage(sources=ids, derived_from=(parent,) if derived else ())
        fact = "他叫林海，喜欢摄影" if derived else "他叫任宇"
        art = make("memory", {"level": "fact", "text": fact}, id=key,
                   subject_id="speaker", said_by="speaker", scope="private", lineage=lineage)
        self.db.artifacts.commit(art, expected_revision=0, op="create", source_ids=ids)
        self.plugin.cache.load()

    async def test_other_chat_name_does_not_block_correction_or_undo(self):
        self._add_name("other", other_session=True)
        self.assertIn("已保存本次资料更正", await self.send("你记错了，我叫林溪"))
        self.assertIn("林溪", await self.send("我叫什么名字？"))
        self.assertIn("已恢复", await self.send("撤销上次姓名更正"))
        self.assertEqual(self.db.artifacts.get("other").header.revision, 1)
        self._add_name("conflict")
        self.assertIn("未能确认", await self.send("你记错了，我叫林溪"))

    async def test_direct_dependents_follow_correction_and_group_undo(self):
        for key in ("first", "second"):
            self._add_name(key, derived=True)
        self.assertIn("已保存", await self.send("你记错了，我叫林溪"))
        for key in ("first", "second"):
            updated = self.db.artifacts.get(key)
            self.assertEqual(updated.payload["text"], "用户叫林溪，喜欢摄影")
            self.assertEqual(self.plugin.cache.get(key), updated)
            self.assertEqual(updated.header.lineage.sources[-1],
                             self.db.artifacts.get("profile").header.lineage.sources[-1])
        self.plugin.cache.load()
        self.assertIn("已恢复", await self.send("撤销上次姓名更正"))
        for key in ("first", "second"):
            self.assertEqual(self.plugin.cache.get(key).payload["text"], "他叫林海，喜欢摄影")
            self.assertEqual(self.db.artifacts.get(key).header.revision, 3)
        self.assertTrue(self.db.ledger.verify())

        self.assertIn("已保存", await self.send("你记错了，我叫江川"))
        self.assertIn("已恢复", await self.send("撤销上次姓名更正"))
        self.assertEqual(self.db.artifacts.get("second").header.revision, 5)

    def _extend(self, key, parent, detail="喜欢摄影", *, extra_parents=()):
        previous = self.db.artifacts.get(parent)
        ids = (*previous.header.lineage.sources, key)
        self.db.sources.append_sources([
            Source(key, key, self.session, "speaker", "user", "我" + detail, self.original.at)
        ])
        text = previous.payload["text"] + "，" + detail
        item = make("memory", {"level": "fact", "text": text, "tags": ["林海", detail]}, id=key,
                    subject_id="speaker", said_by="speaker", scope="private",
                    lineage=Lineage(sources=ids, derived_from=(parent, *extra_parents)))
        self.db.artifacts.commit(item, expected_revision=0, op="create", source_ids=ids)
        self.plugin.cache.load()

    async def test_private_branching_tree_keeps_details_and_reverts_after_restart(self):
        self._extend("photo", "profile")
        self._extend("move", "photo", "搬到了南京")
        self._extend("music", "profile", "喜欢音乐")
        self._extend("travel", "move", "去过北京")
        self._extend("piano", "music", "学会了钢琴")
        initial = {key: self.db.artifacts.get(key) for key in ("profile", "photo", "move", "music", "travel", "piano")}
        self.assertIn("已保存", await self.send("你记错了，我叫林溪"))
        for key, old in initial.items():
            current = self.db.artifacts.get(key)
            self.assertEqual(current, self.plugin.cache.get(key))
            self.assertEqual(current.payload["text"], old.payload["text"].replace("他叫林海", "用户叫林溪"))
            self.assertNotIn("林海", current.payload["tags"])
            self.assertEqual(current.header.lineage.derived_from, old.header.lineage.derived_from)
        await self.plugin.stop()
        await self.plugin.start()
        self.db = self.plugin.store
        self.assertIn("已恢复", await self.send("撤销上次姓名更正"))
        for key, old in initial.items():
            restored = self.db.artifacts.get(key)
            self.assertEqual(restored.header.revision, 3)
            self.assertEqual(restored.payload, old.payload)
            self.assertEqual(restored.header.lineage.sources[:-2], old.header.lineage.sources)
            self.assertEqual(restored, self.plugin.cache.get(key))
        self.assertTrue(self.db.ledger.verify())

    async def test_reachable_cycle_cannot_partially_revise(self):
        self._extend("first", "profile", extra_parents=("second",))
        self._extend("second", "first", "去过北京")
        before = list(self.db.ledger.entries())
        self.assertIn("未能确认", await self.send("你记错了，我叫林溪"))
        self.assertEqual(list(self.db.ledger.entries()), before)

    async def test_new_grandchild_between_plan_and_commit_prevents_undo(self):
        self._extend("first", "profile")
        self._extend("second", "first", "去过北京")
        self.assertIn("已保存", await self.send("你记错了，我叫林溪"))
        commit = self.db.artifacts.commit_profile_group

        def add_grandchild(*args, **kwargs):
            self._extend("late", "second", "喜欢唱歌")
            commit(*args, **kwargs)

        with patch.object(self.db.artifacts, "commit_profile_group", side_effect=add_grandchild):
            self.assertIn("未能确认", await self.send("撤销上次姓名更正"))
        for key in ("profile", "first", "second"):
            self.assertEqual(self.db.artifacts.get(key).header.revision, 2)
            self.assertEqual(self.db.artifacts.get(key), self.plugin.cache.get(key))

    async def test_nested_failure_reverts_group_including_ledger_and_cache(self):
        self._extend("first", "profile")
        self._extend("deep", "first", "去过北京")
        before = list(self.db.ledger.entries())
        commit = self.db.artifacts._commit_conn
        failed = []

        def fail_last(art, **kwargs):
            commit(art, **kwargs)
            if art.header.id == "deep":
                failed.append("deep")
                raise OSError("disk unavailable")

        with patch.object(self.db.artifacts, "_commit_conn", side_effect=fail_last):
            self.assertIn("未能确认", await self.send("你记错了，我叫林溪"))
        self.assertEqual(failed, ["deep"])
        self.assertEqual(list(self.db.ledger.entries()), before)
        for key in ("profile", "first", "deep"):
            self.assertEqual(self.plugin.cache.get(key).header.revision, 1)
            self.assertEqual(self.db.artifacts.get(key).header.revision, 1)

    async def test_nested_dependency_without_parent_evidence_leaves_group_unchanged(self):
        self._add_name("first", derived=True)
        self._add_name("nested", derived=True, parent="first")
        self.assertIn("未能确认", await self.send("你记错了，我叫林溪"))
        self.assertEqual(self.db.artifacts.get("first").header.revision, 1)

    async def test_disagreeing_tail_evidence_does_not_allow_partial_revision(self):
        self._add_name("first", derived=True)
        self._add_name("second", derived=True, hobby="书法")
        self.assertIn("未能确认", await self.send("你记错了，我叫林溪"))
        self.assertEqual(self.db.artifacts.get("first").header.revision, 1)

    async def test_late_dependency_blocks_group_commit(self):
        self._add_name("first", derived=True)
        commit = self.db.artifacts.commit_profile_group

        def concurrent_write(*args, **kwargs):
            self._add_name("late", derived=True)
            commit(*args, **kwargs)

        with patch.object(self.db.artifacts, "commit_profile_group", side_effect=concurrent_write):
            self.assertIn("未能确认", await self.send("你记错了，我叫林溪"))
        for key in ("profile", "first", "late"):
            self.assertEqual(self.db.artifacts.get(key).header.revision, 1)

    async def test_dropped_dependency_cannot_be_undone_as_a_single_fact(self):
        self._add_name("dependent", derived=True)
        self.assertIn("已保存", await self.send("你记错了，我叫林溪"))
        child = self.db.artifacts.get("dependent")
        archived = replace(child, header=replace(child.header, state="forgotten", revision=3))
        self.db.artifacts.commit(archived, expected_revision=2, op="forget",
                                 source_ids=child.header.lineage.sources)
        self.plugin.cache.load()
        self.assertIn("未能确认", await self.send("撤销上次姓名更正"))
        self.assertEqual(self.db.artifacts.get("profile").header.revision, 2)

    async def test_group_failure_rolls_back_cache_versions_and_ledger(self):
        self._add_name("dependent", derived=True)
        before = list(self.db.ledger.entries())
        commit = self.db.artifacts._commit_conn
        written = []

        def write(art, **kwargs):
            written.append(art.header.id)
            commit(art, **kwargs)
            if len(written) == 2:
                raise RuntimeError("storage failed")

        with patch.object(self.db.artifacts, "_commit_conn", side_effect=write):
            self.assertIn("未能确认", await self.send("你记错了，我叫林溪"))
        self.assertEqual(written, ["profile", "dependent"])
        for key in written:
            self.assertEqual(self.plugin.cache.get(key).header.revision, 1)
            self.assertEqual(self.db.artifacts.get(key).header.revision, 1)
        self.assertEqual(list(self.db.ledger.entries()), before)

    async def test_foreign_dependent_blocks_correction_without_partial_revision(self):
        self._add_name("dependent", derived=True, other_session=True)
        before = list(self.db.ledger.entries())
        self.assertIn("未能确认", await self.send("你记错了，我叫林溪"))
        self.assertEqual(self.db.artifacts.get("profile").header.revision, 1)
        self.assertEqual(self.plugin.cache.get("profile").header.revision, 1)
        self.assertEqual(list(self.db.ledger.entries()), before)

    async def test_dependency_arriving_before_undo_commit_blocks_it(self):
        self.assertIn("已保存", await self.send("你记错了，我叫林溪"))
        commit = self.db.artifacts.commit

        def concurrent_write(art, **kwargs):
            if art.header.id == "profile":
                self._add_name("late", derived=True)
            commit(art, **kwargs)

        with patch.object(self.db.artifacts, "commit", side_effect=concurrent_write):
            self.assertIn("未能确认", await self.send("撤销上次姓名更正"))
        self.assertIsNotNone(self.db.artifacts.get("late"))
        self.assertEqual(self.db.artifacts.get("profile").header.revision, 2)
        self.assertTrue(self.db.ledger.verify())
