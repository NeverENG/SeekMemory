"""Check open private topics through the host, including historical evidence restrictions."""

import json
from pathlib import Path
import subprocess
import sys
import unittest

import test_continuity_integration as fixture


class ProjectTest(unittest.IsolatedAsyncioTestCase):
    session = fixture.ContinuityTest.session
    asyncSetUp = fixture.ContinuityTest.asyncSetUp
    return_prompt = fixture.ContinuityTest.return_prompt
    accept = fixture.fixture.FollowupTest.accept

    async def test_recap_keeps_pending_feedback_after_other_peoples_updates(self):
        for line in ("我开始写短篇", "我的短篇还在等反馈", "我同事收到了修改意见", "要是没消息我就撤稿"):
            await self.accept(line)
            self.now += 3600
        prompt = await self.return_prompt("上周的短篇，聊到哪了？", seconds=7 * 86400)
        self.assertIn("还在等待反馈", prompt)
        self.assertNotIn("同事", prompt)

    async def test_mixed_stop_takes_priority_over_irrelevant_results(self):
        for line in ("我开始写短篇", "我的短篇还在等反馈", "我朋友收到反馈了，别再问我"):
            await self.accept(line)
            self.now += 3600
        prompt = await self.return_prompt("上周的短篇，还记得聊到哪了吗？", seconds=7 * 86400)
        self.assertNotIn("【跨天续聊】", prompt)
        self.assertIn("不要编造", prompt)

    async def test_missing_topic_gets_only_a_content_free_prompt(self):
        prompt = await self.return_prompt("接着聊上个月的木偶戏吧")
        self.assertIn("不要假装记得", prompt)
        self.assertNotIn("木偶戏", prompt)
        self.assertNotIn("【跨天续聊】", prompt)
        listening = await self.return_prompt("继续聊上个月的星河动画吧，先听我说")
        self.assertIn("不追问", listening)
        self.assertNotIn("星河动画", listening)

    async def test_latest_evidence_only_even_after_a_blocker_and_new_month(self):
        await self.accept("我开始制作木雕")
        self.now += 86400
        await self.accept("我的木雕遇到了瓶颈")
        self.now += 86400
        await self.accept("我的木雕已经提交了")
        self.now += 20 * 86400
        await self.accept("我正在等木雕的反馈")
        prompt = await self.return_prompt("继续聊上个月的木雕吧")
        cue = prompt.partition("【跨天续聊】")[2]
        self.assertIn("反馈", cue)
        for detail in ("木雕", "卡住", "提交"):
            self.assertNotIn(detail, cue)

    async def test_forgotten_intermediate_source_blocks_the_whole_path(self):
        await self.accept("我最近在做独立游戏")
        self.now += 3600
        await self.accept("我把独立游戏的初稿写好了")
        db = self.plugin.store
        key = db.sources.latest_user_source(self.session)["id"]
        art = fixture.artifact.make("memory", {"level": "fact", "text": "创作", "tags": []},
                                    id="draft", subject_id="speaker", said_by="speaker", scope="private",
                                    lineage=fixture.artifact.Lineage(sources=(key,)))
        db.artifacts.commit(art, expected_revision=0, op="create", source_ids=(key,))
        db.artifacts.commit(fixture.artifact.revise(art, state="forgotten"), expected_revision=1,
                            op="forget", source_ids=(key,))
        self.plugin.cache.load()
        self.now += 3600
        await self.accept("我的独立游戏进入了测试阶段")
        prompt = await self.return_prompt("继续聊上个月的独立游戏吧", seconds=27 * 86400)
        self.assertNotIn("【跨天续聊】", prompt)

    async def test_regression_across_a_blocker_is_ambiguous(self):
        await self.accept("我开始开发小工具")
        self.now += 3600
        await self.accept("我的小工具已经提交了")
        self.now += 3600
        await self.accept("我的小工具遇到了瓶颈")
        self.now += 3600
        await self.accept("我的小工具进入了测试阶段")
        prompt = await self.return_prompt("接着聊上周的小工具吧", seconds=7 * 86400)
        self.assertNotIn("【跨天续聊】", prompt)

    async def test_new_unnamed_result_prevents_stale_question(self):
        await self.accept("我开始制作绘本")
        self.now += 3600
        await self.accept("我的绘本还在等反馈")
        self.now += 3600
        await self.accept("我拿到了反馈")
        prompt = await self.return_prompt("接着聊上周的绘本吧", seconds=7 * 86400)
        self.assertNotIn("【跨天续聊】", prompt)

    async def test_withdrawal_without_name_blocks_private_history_after_restart(self):
        await self.accept("我开始制作绘本")
        self.now += 3600
        await self.accept("我的绘本还在等反馈")
        self.now += 3600
        await self.accept("请把刚才的事忘了")
        await self.plugin.stop()
        await self.plugin.start()
        prompt = await self.return_prompt("继续聊上周的绘本吧，先听我说", seconds=7 * 86400)
        self.assertNotIn("【跨天续聊】", prompt)
        self.assertNotIn("反馈", prompt)
        self.assertIn("不追问", prompt)

    async def test_prior_closure_does_not_silence_later_project(self):
        await self.accept("这个项目已经终止了")
        self.now += 3600
        await self.accept("我开始制作绘本")
        self.now += 3600
        await self.accept("我的绘本还在等反馈")
        prompt = await self.return_prompt("接着聊上周的绘本吧", seconds=7 * 86400)
        self.assertIn("反馈", prompt)

    async def test_generic_reference_is_not_a_project_name(self):
        await self.accept("我最近在做项目")
        self.now += 3600
        await self.accept("我的项目已经提交了")
        prompt = await self.return_prompt("接着聊上周的项目吧", seconds=7 * 86400)
        self.assertNotIn("【跨天续聊】", prompt)


class ProjectBenchmarkTest(unittest.TestCase):
    def test_project_cases(self):
        run = subprocess.run([sys.executable, "-m", "benchmarks.life_projects"],
                             cwd=Path(__file__).resolve().parents[1], capture_output=True, text=True,
                             check=True, timeout=90)
        report = json.loads(run.stdout)
        self.assertEqual(report["corpus_sha256"],
                         "9b0694a5c04916d59cfb3a0515ef4a6c19c4b5397f56a165c28773537a34155d")
        rows = report["rows"]
        self.assertEqual((len(rows), len({r["id"] for r in rows}), sum(r["expected"] for r in rows)),
                         (96, 96, 24))
        self.assertEqual([r["id"] for r in rows if not r["passed"]], [])
        self.assertNotIn("FriendMessage", run.stdout)
