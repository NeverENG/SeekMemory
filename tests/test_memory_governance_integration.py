"""Owner approvals, transaction conflicts and recovery through real private commands."""

from dataclasses import replace
import re
import sqlite3
import unittest
from unittest.mock import Mock, patch

from services.self_management import memory_code
from store import open_store
import test_memory_quality_integration as fixture


class MemoryGovernanceTest(unittest.IsolatedAsyncioTestCase):
    session = fixture.MemoryQualityTest.session
    add = fixture.MemoryQualityTest.add
    inspect = fixture.MemoryQualityTest.inspect
    send = fixture.MemoryQualityTest.send

    async def asyncSetUp(self):
        await fixture.MemoryQualityTest.asyncSetUp(self)
        self.add("second")
        self.add("third")
        self.plugin.cache.load()
        self.codes = self.inspect()["issues"][0]["codes"]
        self.preview = "预览去重 #" + " #".join(self.codes)
        self.initial = list(self.db.ledger.entries())

    async def ready(self):
        self.assertIn("去重预览", await self.send(self.preview))
        for code in self.codes:
            text = await self.send("核实记忆 #" + code)
        return re.search("确认治理 [0-9]{8}", text)[0]

    def assert_unchanged(self):
        self.assertEqual(list(self.db.ledger.entries()), self.initial)
        self.assertTrue(self.db.ledger.verify())
        for key in ("profile", "second", "third"):
            self.assertEqual(self.db.artifacts.get(key).header.state, "active")
            self.assertEqual(self.plugin.cache.get(key).header.revision, 1)
            self.assertEqual(len(self.db.artifacts.history(key)), 1)

    async def test_second_failure_rolls_back_versions_cache_evidence_and_ledger(self):
        confirm = await self.ready()
        real = self.db.artifacts._commit_conn
        calls = []

        def fail_second(*args, **kwargs):
            calls.append(kwargs["op"])
            real(*args, **kwargs)
            if len(calls) == 2:
                raise sqlite3.OperationalError("private test error")

        with patch.object(self.db.artifacts, "_commit_conn", side_effect=fail_second):
            reply = await self.send(confirm)
        self.assertNotIn("private test error", reply)
        self.assertEqual(calls, ["forget", "forget"])
        self.assert_unchanged()
        self.assertFalse(self.db.artifacts.private_facts(self.session, frozenset({"speaker"}), "forgotten"))
        self.assertNotIn("已停止召回", await self.send(confirm))

    async def test_concurrent_revision_of_kept_fact_blocks_entire_batch(self):
        confirm = await self.ready()
        other = open_store(self.plugin.cfg["db_path"])
        self.addCleanup(other.close)
        commit = self.db.artifacts.commit_reviewed_forget
        keepers = []

        def race(observed, updates, evidence):
            keeper = other.artifacts.get(observed[0].header.id)
            keepers.append(keeper.header.id)
            next_head = replace(keeper, header=replace(keeper.header, revision=2))
            other.artifacts.commit(next_head, expected_revision=1, op="reinforce",
                                   source_ids=keeper.header.lineage.sources)
            commit(observed, updates, evidence)

        with patch.object(self.db.artifacts, "commit_reviewed_forget", side_effect=race):
            self.assertNotIn("已停止召回", await self.send(confirm))
        self.assertEqual(len(keepers), 1)
        for key in ("profile", "second", "third"):
            head = self.db.artifacts.get(key).header
            self.assertEqual((head.state, head.revision), ("active", 2 if key in keepers else 1))
        self.assertEqual(len(list(self.db.ledger.entries())), len(self.initial) + 1)

    async def test_nonowner_wrong_session_and_changed_privacy_cannot_confirm(self):
        confirm = await self.ready()
        self.assertIn("仅主人", await self.send(confirm, "other:FriendMessage:speaker"))
        self.plugin.cfg["owner_umo"] = "alt:FriendMessage:speaker"
        self.assertIn("仅主人", await self.send(confirm))
        self.plugin.cfg["owner_umo"] = self.session
        policy = Mock()
        policy.decide.return_value.level = "silence"
        with patch.object(self.services.recall_service, "privacy_policy", policy):
            self.assertNotIn("已停止召回", await self.send(confirm))
        self.assert_unchanged()

    async def test_revoked_permission_and_stale_approval_do_not_mutate(self):
        confirm = await self.ready()
        with patch.object(self.services.access_service, "may_remember", return_value=False):
            self.assertEqual(await self.send(confirm), "")
        self.now += 300
        self.assertNotIn("已停止召回", await self.send(confirm))
        self.assert_unchanged()

    async def test_forged_command_history_on_administrative_retirement_never_restores(self):
        confirm = await self.ready()
        rows = self.db.sources.session_sources(self.session, since="2000-01-01T00:00:00+00:00", limit=20)
        prior = {row.text: row.id for row in rows}
        await self.send("取消治理")
        await self.send(confirm)
        rows = self.db.sources.session_sources(self.session, since="2000-01-01T00:00:00+00:00", limit=20)
        end = next(row.id for row in rows if row.text == confirm)
        # Choose the second listed copy and reproduce command provenance without a governance commit.
        rows_by_code = {}
        for key in ("profile", "second", "third"):
            rows_by_code[memory_code(self.session, "speaker", key, 1)] = self.db.artifacts.get(key)
        old = rows_by_code[self.codes[1]]
        ids = (*old.header.lineage.sources, prior[self.preview],
               *(prior["核实记忆 #" + code] for code in self.codes), end)
        new = replace(old, header=replace(old.header, state="forgotten", revision=2,
                                         lineage=replace(old.header.lineage, sources=ids)))
        self.db.artifacts.commit(new, expected_revision=1, op="forget", reason="administrative", source_ids=ids)
        restore = memory_code(self.session, "speaker", old.header.id, 2)
        self.assertNotIn(restore, await self.send("治理记录"))
        self.assertNotIn(restore, await self.send("查看已遗忘记忆"))
        self.assertIn("不可用", await self.send("确认恢复 #" + restore))

    async def test_failure_after_commit_repairs_cache_and_keeps_audit_readable(self):
        confirm = await self.ready()
        with patch.object(self.plugin.cache, "remove", side_effect=RuntimeError):
            reply = await self.send(confirm)
        self.assertIn("已停止召回 2 条", reply)
        history = await self.send("治理记录")
        self.assertEqual(len(re.findall("恢复编号 #[0-9a-f]{12}", history)), 2)
        self.assertNotIn("林海", history)
        for key in ("profile", "second", "third"):
            self.assertEqual(self.plugin.cache.get(key) is None,
                             self.db.artifacts.get(key).header.state == "forgotten")
        self.assertTrue(self.db.ledger.verify())

    async def test_evidence_limit_includes_the_later_restore_but_not_the_unchanged_keeper(self):
        codes = {}
        for key, size in (("profile", 64), ("second", 59), ("third", 60)):
            art = self.db.artifacts.get(key)
            extra = [replace(self.original, id=f"{key}_{i}", turn_id=f"{key}_{i}") for i in range(size - 1)]
            self.db.sources.append_sources(extra)
            ids = (*art.header.lineage.sources, *(item.id for item in extra))
            updated = replace(art, header=replace(art.header, revision=2,
                                                 lineage=replace(art.header.lineage, sources=ids)))
            self.db.artifacts.commit(updated, expected_revision=1, op="reinforce", source_ids=ids)
            codes[key] = memory_code(self.session, "speaker", key, 2)
        denied = await self.send(f"预览去重 #{codes['profile']} #{codes['third']}")
        self.assertIn("未执行", denied)
        self.codes = [codes["profile"], codes["second"]]
        self.preview = "预览去重 #" + " #".join(self.codes)
        await self.send(await self.ready())
        current = self.db.artifacts.get("second")
        self.assertEqual((current.header.state, len(current.header.lineage.sources)), ("forgotten", 63))
        self.assertEqual(self.db.artifacts.get("profile").header.revision, 2)
        code = memory_code(self.session, "speaker", "second", 3)
        self.assertIn("已恢复", await self.send("确认恢复 #" + code))
        restored = self.db.artifacts.get("second")
        self.assertEqual((restored.header.state, len(restored.header.lineage.sources)), ("active", 64))
        self.assertTrue(self.db.ledger.verify())

    async def test_repeated_conflict_adjudication_and_restore_keeps_original_claim_visible(self):
        self.add("conflicting", "用户叫江川", original="我叫江川")
        self.plugin.cache.load()
        for round_no in range(2):
            report = self.inspect()
            conflict = next(item for item in report["issues"] if item["kind"] == "conflict")
            target = memory_code(self.session, "speaker", "conflicting", 1 + 2 * round_no)
            self.assertIn(target, conflict["codes"])
            keep = next(code for code in conflict["codes"] if code != target)
            body = await self.send(f"预览裁决 #{keep} #{target}")
            self.assertIn("裁决预览", body)
            await self.send("核实记忆 #" + target)
            ready = await self.send("核实记忆 #" + keep)
            result = await self.send(re.search("确认治理 [0-9]{8}", ready)[0])
            self.assertIn("已停止召回 1 条", result)
            self.assertEqual(self.inspect()["conflict"], 0)
            recovery = re.search("恢复编号 (#[0-9a-f]{12})", result)[1]
            self.assertIn("已恢复", await self.send("确认恢复 " + recovery))
            self.assertEqual(self.inspect()["conflict"], 1)
        self.assertEqual(self.db.artifacts.get("conflicting").header.revision, 5)
        self.assertTrue(self.db.ledger.verify())
