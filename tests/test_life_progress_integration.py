"""Private stage updates must be grounded, chronological, and safe after a restart."""

import json
from pathlib import Path
import subprocess
import sys
import unittest

from services.life_progress import Stage, progress_hint, progress_stage
import test_continuity_integration as fixture


class StageTest(unittest.TestCase):
    def test_stage_reports_must_be_first_person_and_unambiguous(self):
        for text in ("我正在准备答辩", "我现在还在为答辩做准备。"):
            self.assertEqual(progress_stage(text, "答辩"), Stage.PREPARING)
        self.assertEqual(progress_stage("我的答辩正在进行中", "答辩"), Stage.ACTIVE)
        self.assertEqual(progress_stage("我最近在等待答辩的结果", "答辩"), Stage.WAITING)
        for text in ("我在为考试做准备面试", "我在为面试做准备考试", "我准备面试", "我正在准备面试吗？",
                     "我同事正在面试", "我还在等面试结果，别再提了", "我在面试别的候选人"):
            self.assertIsNone(progress_stage(text, "面试"))
        for topic in ("搬家", "入职", "演出", "复诊"):
            self.assertIsNone(progress_stage(f"我在等{topic}结果", topic))
            self.assertFalse(progress_hint(topic, "上周", [Stage.WAITING]))

    def test_preparation_is_a_past_observation_not_a_current_status(self):
        cue = progress_hint("演出", "上周", [Stage.PREPARING])
        self.assertIn("上次你说在准备演出", cue)
        self.assertIn("不猜", cue)

    def test_preparation_invitations_vary_without_losing_stage(self):
        from benchmarks.preparation_dialogue import TOPICS, shape
        for period in ("上周", "上个月"):
            forms = set()
            for topic in TOPICS:
                cue = progress_hint(topic, period, [Stage.PREPARING])
                for marker in (period, topic, "上次", "准备", "不猜"):
                    self.assertIn(marker, cue)
                forms.add(shape(cue, topic))
            self.assertGreaterEqual(len(forms), 4)

    def test_wording_score_cannot_replace_grounding(self):
        from benchmarks.preparation_dialogue import grounded, shape
        first = "上次你说在准备搬家，后来怎么样了？"
        other = "上次你说在准备面试, 后来怎么样了?"
        self.assertEqual(shape(first, "搬家"), shape(other, "面试"))
        self.assertTrue(grounded(first, "搬家"))
        for answer in ("上次搬家怎么样？", "你还在准备搬家？", "上次准备搬家，恭喜你成功了！",
                       "之前准备搬家时最让你头疼的是哪部分？"):
            self.assertFalse(grounded(answer, "搬家"))

    def test_latest_update_must_not_imply_an_outcome(self):
        stages = [Stage.WAITING, Stage.ACTIVE, Stage.PREPARING]
        cue = progress_hint("面试", "上周", stages)
        self.assertIn("当时", cue)
        self.assertIn("等消息", cue)
        self.assertNotIn("做准备", cue)
        self.assertFalse(progress_hint("面试", "上周", stages[::-1]))
        self.assertFalse(progress_hint("面试", "上周", []))
        self.assertFalse(progress_hint("面试", "任意文字", stages))
        self.assertFalse(progress_hint("任意文字", "上周", stages))


class PrivateProgressTest(unittest.IsolatedAsyncioTestCase):
    session = fixture.ContinuityTest.session
    asyncSetUp = fixture.ContinuityTest.asyncSetUp
    return_prompt = fixture.ContinuityTest.return_prompt
    accept = fixture.fixture.FollowupTest.accept

    async def test_forgotten_intermediate_stage_blocks_a_visible_newer_update(self):
        await self.accept("我明天有比赛")
        self.now += 3600
        await self.accept("我正在准备比赛")
        db = self.plugin.store
        source = db.sources.latest_user_source(self.session)["id"]
        art = fixture.artifact.make("memory", {"level": "fact", "text": "用户准备参赛", "tags": []},
                                    id="private-stage", subject_id="speaker", said_by="speaker", scope="private",
                                    lineage=fixture.artifact.Lineage(sources=(source,)))
        db.artifacts.commit(art, expected_revision=0, op="create", source_ids=(source,))
        db.artifacts.commit(fixture.artifact.revise(art, state="forgotten"), expected_revision=1,
                            op="forget", source_ids=(source,))
        self.plugin.cache.load()
        self.now += 86400
        await self.accept("我还在等比赛结果")
        prompt = await self.return_prompt("接着聊上个月的比赛吧", seconds=30 * 86400)
        self.assertNotIn("【跨天续聊】", prompt)

    async def test_an_older_stage_cannot_attach_to_a_new_plan(self):
        await self.accept("我在等面试结果")
        self.now += 86400
        await self.accept("我明天要面试")
        prompt = await self.return_prompt("接着聊上周的面试吧", seconds=7 * 86400)
        self.assertNotIn("【跨天续聊】", prompt)


class ProgressBenchmarkTest(unittest.TestCase):
    def test_offline_cases_and_content_free_report(self):
        run = subprocess.run([sys.executable, "-m", "benchmarks.life_progress"],
                             cwd=Path(__file__).resolve().parents[1], capture_output=True,
                             check=True, timeout=90)
        result = json.loads(run.stdout)
        self.assertEqual(result["corpus_sha256"],
                         "eb632bdfeb2a22872a5275077512c291b02816725bc2ffc7db3e60d9438495c2")
        self.assertEqual((result["total"], len({row["id"] for row in result["rows"]})), (135, 135))
        self.assertEqual([row["id"] for row in result["rows"] if not row["passed"]], [])
        for token in ("面试", "FriendMessage", "speaker", "SOURCE_ONLY", "【跨天续聊】"):
            self.assertNotIn(token, json.dumps(result, ensure_ascii=False))
