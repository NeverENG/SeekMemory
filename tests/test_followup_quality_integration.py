"""Bounded relative-time requests and their offline delivery checks."""

import json
from pathlib import Path
import subprocess
import sys
import unittest

from app.runtime.policy.followup import closed_topics, requested_followup


class FollowupQualityTest(unittest.TestCase):
    def test_duration_boundaries(self):
        for interval, expected in (("两分钟", 120), ("十一个小时", 39600), ("九十九分钟", 5940),
                                   ("七天", 604800), ("168小时", 604800)):
            with self.subTest(interval=interval):
                self.assertEqual(requested_followup(interval + "后提醒我喝水").delay, expected)
        for interval in ("半天", "三十十分钟", "一两小时", "八天", "两十天", "零分钟", "169小时"):
            self.assertIsNone(requested_followup(interval + "后提醒我喝水"))

    def test_rescheduling_disambiguation(self):
        for line in ("考试不会推迟", "考试不用延期", "别提前去考试", "先不要提交作业", "如果考试改期", "考试改期了吗？"):
            self.assertEqual(closed_topics(line), set())
        self.assertEqual(closed_topics("考试改期了，面试照常"), {"考试"})
        self.assertEqual(closed_topics("别再提复诊"), {"复诊"})
        self.assertIsNone(closed_topics("暂时不要打扰我"))

    def test_delivery_suite(self):
        run = subprocess.run([sys.executable, "-m", "benchmarks.followup_quality"],
                             cwd=Path(__file__).resolve().parents[1], capture_output=True,
                             timeout=90, check=True)
        result = json.loads(run.stdout)
        self.assertEqual((result["passed"], result["total"]), (24, 24))
        self.assertEqual(result["corpus_sha256"],
                         "776b631bb7bffac2160f9222da9d60c1b5697c5a16603798ab03b71aa37a9b35")
        self.assertEqual(sum(row["sent"] for row in result["rows"]), 14)
        self.assertFalse(any(row["model_calls"] for row in result["rows"]))
        self.assertNotIn("复诊", json.dumps(result, ensure_ascii=False))
