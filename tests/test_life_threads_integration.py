"""Exercise private return cues across vocabulary changes in the real hook."""

import json
from pathlib import Path
import subprocess
import sys
import unittest

import test_continuity_integration as fixture


class ThreadTest(unittest.IsolatedAsyncioTestCase):
    session = fixture.ContinuityTest.session
    asyncSetUp = fixture.ContinuityTest.asyncSetUp
    return_prompt = fixture.ContinuityTest.return_prompt
    accept = fixture.fixture.FollowupTest.accept

    async def test_latest_stage_can_postdate_the_named_month(self):
        await self.accept("我最近在找工作")
        self.now += 20 * 86400
        await self.accept("我收到了面试邀请")
        self.now += 86400
        await self.accept("我还在等面试结果")
        prompt = await self.return_prompt("接着聊上个月的求职吧", seconds=86400)
        cue = prompt.partition("【跨天续聊】")[2]
        self.assertIn("等面试结果", cue)
        self.assertIn("当时", cue)
        self.assertNotIn("面试邀请", cue)

    async def test_listening_hides_progress(self):
        await self.accept("我和朋友吵架了")
        self.now += 86400
        await self.accept("我和朋友道歉了")
        prompt = await self.return_prompt("接着聊上个月和朋友的事吧，先听我说", seconds=30 * 86400)
        cue = prompt.partition("【跨天续聊】")[2]
        self.assertIn("不追问", cue)
        self.assertNotIn("道歉", cue)

    async def test_forgotten_bridge_blocks_later_update(self):
        await self.accept("我最近在准备搬家")
        self.now += 3600
        await self.accept("我已经找好了房子")
        db = self.plugin.store
        source = db.sources.latest_user_source(self.session)["id"]
        art = fixture.artifact.make("memory", {"level": "fact", "text": "用户找到房子", "tags": []},
                                    id="hidden", subject_id="speaker", said_by="speaker", scope="private",
                                    lineage=fixture.artifact.Lineage(sources=(source,)))
        db.artifacts.commit(art, expected_revision=0, op="create", source_ids=(source,))
        db.artifacts.commit(fixture.artifact.revise(art, state="forgotten"), expected_revision=1,
                            op="forget", source_ids=(source,))
        self.plugin.cache.load()
        self.now += 86400
        await self.accept("我在打包行李")
        prompt = await self.return_prompt("接着聊上个月的搬家吧", seconds=30 * 86400)
        self.assertNotIn("【跨天续聊】", prompt)

    async def test_implicit_cancellation_blocks_move(self):
        await self.accept("我最近在准备搬家")
        self.now += 3600
        await self.accept("我已经找好了房子")
        self.now += 3600
        await self.accept("我决定不搬了")
        prompt = await self.return_prompt("接着聊上个月的搬家吧", seconds=30 * 86400)
        self.assertNotIn("【跨天续聊】", prompt)


class ThreadBenchmarkTest(unittest.TestCase):
    def test_private_stage_corpus(self):
        run = subprocess.run([sys.executable, "-m", "benchmarks.life_threads"],
                             cwd=Path(__file__).resolve().parents[1], capture_output=True, text=True,
                             check=True, timeout=90)
        result = json.loads(run.stdout)
        self.assertEqual(result["corpus_sha256"],
                         "191887b317ebe8eb1c57fc04abdfa0e62848add69ac044f7ee4c978068edf351")
        rows = result["rows"]
        self.assertEqual((len(rows), len({r["id"] for r in rows}), sum(r["expected"] for r in rows)),
                         (168, 168, 36))
        self.assertEqual([r["id"] for r in rows if not r["passed"]], [])
        self.assertFalse(any(k in run.stdout for k in ("FriendMessage", "speaker", "SOURCE_ONLY")))
