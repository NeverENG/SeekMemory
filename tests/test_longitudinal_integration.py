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

    def test_dense_history_keeps_boundaries_across_pages(self):
        run = subprocess.run([sys.executable, "-m", "benchmarks.dense_history"],
                             cwd=Path(__file__).resolve().parents[1], capture_output=True,
                             check=True, timeout=90)
        result = json.loads(run.stdout)
        self.assertEqual(result["corpus_sha256"],
                         "a9a5d487536702e430218b8934b24d320f0d3617a1057766cb244d6910557e39")
        self.assertEqual((result["passed"], result["total"]), (159, 159))
        self.assertEqual(len({row["id"] for row in result["rows"]}), 159)
        self.assertFalse([r["id"] for r in result["rows"] if r["emitted"] != r["expected"]])

    def test_explicit_personal_goals_preserve_stops_and_scope(self):
        run = subprocess.run([sys.executable, "-m", "benchmarks.life_goals"],
                             cwd=Path(__file__).resolve().parents[1], capture_output=True,
                             check=True, timeout=90)
        result = json.loads(run.stdout)
        self.assertEqual(result["corpus_sha256"],
                         "f901b1a1c2bd131fb8f93894f17d5105b24913cb9b7e39d0311c9480bb1215c6")
        self.assertEqual((result["passed"], result["total"]), (128, 128))
        self.assertEqual(len({row["id"] for row in result["rows"]}), 128)
        self.assertFalse([r["id"] for r in result["rows"] if r["emitted"] != r["expected"]])

    def test_explicit_breaks_and_restarts_require_a_consistent_history(self):
        run = subprocess.run([sys.executable, "-m", "benchmarks.life_goals", "--breaks"],
                             cwd=Path(__file__).resolve().parents[1], capture_output=True,
                             check=True, timeout=90)
        result = json.loads(run.stdout)
        self.assertEqual(result["corpus_sha256"],
                         "445a7effe9549aa503837b24bbd1a31a1dc897858335c58bb84dadaedba149ce")
        self.assertEqual((result["passed"], result["total"]), (128, 128))
        self.assertEqual(len({row["id"] for row in result["rows"]}), 128)
        self.assertEqual(sum(row["expected"] for row in result["rows"]), 48)
        self.assertFalse([r["id"] for r in result["rows"] if r["emitted"] != r["expected"]])

    def test_colloquial_goals_require_an_explicit_first_person_update(self):
        run = subprocess.run([sys.executable, "-m", "benchmarks.life_goals", "--colloquial"],
                             cwd=Path(__file__).resolve().parents[1], capture_output=True,
                             check=True, timeout=90)
        result = json.loads(run.stdout)
        self.assertEqual(result["corpus_sha256"],
                         "3c9d5312220faa09d1d7605618089af66acecb8d1575de215453af0c17bbc0d5")
        self.assertEqual((result["passed"], result["total"]), (160, 160))
        self.assertEqual(len({row["id"] for row in result["rows"]}), 160)
        self.assertEqual(sum(row["expected"] for row in result["rows"]), 64)
        self.assertFalse([r["id"] for r in result["rows"] if r["emitted"] != r["expected"]])

    def test_goal_milestones_distinguish_reports_from_plans(self):
        run = subprocess.run([sys.executable, "-m", "benchmarks.life_goals", "--milestones"],
                             cwd=Path(__file__).resolve().parents[1], capture_output=True,
                             check=True, timeout=90)
        result = json.loads(run.stdout)
        self.assertEqual(result["corpus_sha256"],
                         "de0f26d6f7b7106fe3e8cff8def287a14f3fbe1dbdb1861a3d44df72e5616791")
        self.assertEqual((result["passed"], result["total"]), (128, 128))
        self.assertEqual(len({row["id"] for row in result["rows"]}), 128)
        self.assertEqual(sum(row["expected"] for row in result["rows"]), 48)
        self.assertFalse([r["id"] for r in result["rows"] if r["emitted"] != r["expected"]])

    def test_goal_start_does_not_replay_past_feelings(self):
        run = subprocess.run([sys.executable, "-m", "benchmarks.life_goals", "--mixed-starts"],
                             cwd=Path(__file__).resolve().parents[1], capture_output=True,
                             check=True, timeout=90)
        result = json.loads(run.stdout)
        self.assertEqual(result["corpus_sha256"],
                         "0c401170e0e1a989ca7a8f7684f4cfd9e603a7907b0bd0c70befd95f88d5d02c")
        self.assertEqual((result["passed"], result["total"]), (128, 128))
        self.assertEqual(len({row["id"] for row in result["rows"]}), 128)
        self.assertEqual(sum(row["expected"] for row in result["rows"]), 40)
        self.assertFalse([r["id"] for r in result["rows"] if r["emitted"] != r["expected"]])
