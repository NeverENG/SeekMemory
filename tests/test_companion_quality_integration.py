"""Only aggregate signals from a separate synthetic companion set may leave the runner."""
import json
from pathlib import Path
import subprocess
import sys
import unittest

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
