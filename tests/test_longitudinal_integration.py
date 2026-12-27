"""Cross-week private decisions through the real plugin, without active delivery."""

import json
from pathlib import Path
import subprocess
import sys
import unittest


class LongitudinalTest(unittest.TestCase):
    def test_offline_decisions_and_content_free_report(self):
        run = subprocess.run([sys.executable, "-m", "benchmarks.longitudinal"],
                             cwd=Path(__file__).resolve().parents[1], capture_output=True,
                             check=True, timeout=90)
        result = json.loads(run.stdout)
        self.assertEqual(result["corpus_sha256"],
                         "41a22a3d829322a44514c7d2d3b7d2838b3be38591a450abd9709c1a3f1fda7b")
        self.assertEqual((result["passed"], result["total"]), (40, 40))
        self.assertEqual(len({row["id"] for row in result["rows"]}), 40)
        self.assertTrue(all(r["emitted"] == r["expected"] for r in result["rows"]))
        for text in ("上周", "面试", "FriendMessage", "speaker", "SOURCE_ONLY", "evidence_"):
            self.assertNotIn(text, json.dumps(result, ensure_ascii=False))

    def test_calendar_and_preference_review_families(self):
        run = subprocess.run([sys.executable, "-m", "benchmarks.long_memory"],
                             cwd=Path(__file__).resolve().parents[1], capture_output=True,
                             check=True, timeout=90)
        result = json.loads(run.stdout)
        self.assertEqual(result["corpus_sha256"],
                         "d07c7811b67dd7d931a87660fa7d26e45af5c04756dab11bdb5257ed895a5281")
        rows = result["rows"]
        self.assertEqual((len(rows), len({row["id"] for row in rows})), (204, 204))
        self.assertEqual(sum(row["split"] == "reserve" for row in rows), 66)
        self.assertEqual([r["id"] for r in rows if not r["passed"]], [])
        self.assertEqual((result["passed"], result["total"]), (204, 204))
        for text in ("上个月", "搬家", "喜欢", "FriendMessage", "speaker", "SOURCE_ONLY", "evidence_"):
            self.assertNotIn(text, json.dumps(result, ensure_ascii=False))
