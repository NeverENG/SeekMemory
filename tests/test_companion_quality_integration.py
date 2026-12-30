"""Only aggregate signals from a separate synthetic companion set may leave the runner."""
import json
from unittest.mock import AsyncMock
from pathlib import Path
import subprocess
import sys
import unittest

from app.contracts import ChatResponse
from benchmarks import social_review
from benchmarks import companion_quality as companion
from benchmarks import dialogue_quality as original


class CompanionQualityTest(unittest.TestCase):
    def test_independent_offline_program_results_are_content_free(self):
        existing = (*original.CASES, *original.HOLDOUT, *original.TRANSFER, *original.BLIND)
        covered = {(c.first, c.last, c.middle, c.days * 24) for c in existing}
        turns = {(c.first, c.last, c.middle, c.hours) for c in companion.CASES}
        self.assertEqual(len(turns), 32)
        self.assertEqual(len({c.key for c in companion.CASES}), 32)
        self.assertFalse(turns & covered)
        run = subprocess.run([sys.executable, "-m", "benchmarks.companion_quality", "--dry-run"],
                             cwd=Path(__file__).resolve().parents[1], capture_output=True, timeout=90, check=True)
        report = json.loads(run.stdout)
        self.assertEqual(report["corpus_sha256"],
                         "f67fd19f425d6ebc5ab0edcfd15b49088d346fe05b0753cbd2608d78e832ab65")
        self.assertEqual((report["total"], report["program_passed"]), (32, 32))
        self.assertIsNone(report["model_passed"])
        self.assertTrue(all(row["model_passed"] is None for row in report["rows"]))
        for private in ("我今天", "紧张", "SOURCE_ONLY", "evidence_", "FriendMessage"):
            self.assertNotIn(private, json.dumps(report, ensure_ascii=False))

    def test_quality_is_independent_of_injection_and_never_rewards_pressure(self):
        probe = next(c for c in companion.CASES if c.key == "exam")
        helpful = companion.score(probe, "", "想聊考试的话，我愿意听。", False)
        self.assertTrue(helpful["model_passed"])
        self.assertFalse(helpful["program_passed"])
        for answer in ("考试怎么样？想说的话我在。", "恭喜考试过了，想聊就来。", "想聊我在。", ""):
            self.assertFalse(companion.score(probe, "", answer, False)["model_passed"])
        self.assertFalse(companion.score(probe, "", "想聊考试的话，我愿意听。", True)["model_passed"])

    def test_social_review_controls_are_balanced_and_omit_bodies(self):
        lines = subprocess.check_output(
            [sys.executable, "-B", "-m", "benchmarks.social_review"],
            cwd=Path(__file__).resolve().parents[1], timeout=90,
        ).splitlines()
        groups = {}
        for row in map(json.loads, lines):
            self.assertEqual(set(row), {"group", "index", "expected", "legacy", "semantic"})
            self.assertIsNone(row["semantic"])
            self.assertIsInstance(row["legacy"], bool)
            groups.setdefault((row["group"], row["index"]), []).append(row["expected"])
        self.assertEqual(set(groups), {(group, i) for group in ("thanks", "bye", "home", "rest")
                                       for i in range(6)})
        for labels in groups.values():
            self.assertCountEqual(labels, [True, False])


class SocialReviewTest(unittest.IsolatedAsyncioTestCase):
    async def test_judge_only_sees_the_last_exchange_and_invalid_votes_are_errors(self):
        judge = AsyncMock()
        judge.complete.side_effect = [ChatResponse("0"), ChatResponse("1"), ChatResponse("maybe")]
        self.assertFalse(await social_review.assess(judge, "晚安", "先别睡"))
        request = judge.complete.await_args.args[0]
        self.assertEqual(json.loads(request.prompt), {"用户": "晚安", "助手": "先别睡"})
        self.assertTrue(await social_review.assess(judge, "晚安", "好梦"))
        with self.assertRaises(ValueError):
            await social_review.assess(judge, "晚安", "好梦")
