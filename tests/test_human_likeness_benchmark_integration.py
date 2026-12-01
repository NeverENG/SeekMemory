"""Check the offline bench's observable outputs and comparison boundaries.

检查离线评测可见结果及对照边界。
"""

from __future__ import annotations

import contextlib
import copy
import io
import json
import tempfile
import unittest
from pathlib import Path

from benchmarks.human_likeness.__main__ import main


class HumanLikenessBenchmarkTest(unittest.TestCase):
    def setUp(self) -> None:
        scratch = Path(__file__).resolve().parents[1] / ".tmp"
        scratch.mkdir(exist_ok=True)
        temp = tempfile.TemporaryDirectory(dir=scratch)
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def run_stage(self, *argv: str) -> None:
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(main(list(argv)), 0)

    def reject_stage(self, *argv: str) -> str:
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr), self.assertRaises(SystemExit) as raised:
            main(list(argv))
        self.assertEqual(raised.exception.code, 2)
        return stderr.getvalue()

    def write(self, name: str, payload: dict) -> Path:
        path = self.root / name
        path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        return path

    def read(self, name: str) -> dict:
        return json.loads((self.root / name).read_text(encoding="utf-8"))

    def captures(self) -> tuple[dict, dict, list[str]]:
        self.run_stage("export", "--output-dir", str(self.root / "capture"))
        inputs = self.read("capture/reply-inputs.json")
        baseline = self.read("capture/capture-template.json")
        self.assertEqual(inputs["suite_digest"], baseline["suite_digest"])
        self.assertEqual(set(baseline["answers"]), {case["id"] for case in inputs["cases"]})
        self.assertEqual(set(inputs["cases"][0]), {"id", "scene", "dialogue", "visible_facts"})
        baseline["label"] = "baseline-metadata"
        baseline["controls"] = {"model": "frozen-model", "persona": "frozen-persona", "sampling": {"temperature": 0}}
        target = copy.deepcopy(baseline)
        target["label"] = "target-metadata"
        case_ids = list(baseline["answers"])
        for case_id in case_ids[:6]:
            baseline["answers"][case_id] = "一条用于测试流程的回复。"
        for case_id in case_ids[:5]:
            target["answers"][case_id] = "另一条用于测试流程的回复。"
        return baseline, target, case_ids

    def prepare(self, baseline: dict, target: dict) -> None:
        self.run_stage("prepare", "--output-dir", str(self.root / "packet"),
                       "--baseline", str(self.write("baseline.json", baseline)),
                       "--target", str(self.write("target.json", target)))

    def test_timing_reports_policy_and_control_without_a_quality_threshold(self) -> None:
        output = self.root / "timing"
        self.run_stage("timing", "--output-dir", str(output))
        report = self.read("timing/timing.json")
        control, no_wait, with_wait = report["profiles"]
        self.assertEqual(control["unwanted_immediate"], 10)
        self.assertEqual(control["passed"], 5)
        for profile in (no_wait, with_wait):
            self.assertEqual([row["id"] for row in profile["cases"]], [row["id"] for row in control["cases"]])
            direct = next(row for row in profile["cases"] if row["id"] == "time-group-mention")
            self.assertEqual(direct["action"], "reply")
        self.assertEqual(report["profiles"][2]["wait_seconds"], 4)
        self.assertTrue((output / "timing.md").is_file())
        self.assertIn("exists", self.reject_stage("timing", "--output-dir", str(output)).lower())
        self.assertEqual(self.read("timing/timing.json"), report)

    def test_blind_comparison_distinguishes_ties_disagreement_skips_and_missing_replies(self) -> None:
        baseline, target, case_ids = self.captures()
        self.prepare(baseline, target)
        sheet = self.read("packet/review-sheet.json")
        key = self.read("packet/review-key.json")
        self.assertEqual([row["id"] for row in sheet["cases"]], case_ids[:5])
        self.assertEqual(set(key["target_sides"].values()), {"A", "B"})
        public = json.dumps(sheet, ensure_ascii=False) + (self.root / "packet/review.md").read_text(encoding="utf-8")
        for hidden in (baseline["label"], target["label"], baseline["controls"]["model"], "target_sides"):
            self.assertNotIn(hidden, public)
        paths = []
        for i in range(2):
            ratings = self.read("packet/ratings-template.json")
            ratings["reviewer"] = f"reviewer-{i}"
            for case_id, outcome in zip(case_ids, ("target", "tie", "target" if i else "baseline", "skip", "baseline")):
                side = key["target_sides"][case_id]
                other_side = "B" if side == "A" else "A"
                choice = {"target": side, "baseline": other_side}.get(outcome, outcome)
                ratings["votes"][case_id] = dict.fromkeys(sheet["axes"], choice)
            ratings["votes"][case_ids[0]]["continuity"] = "skip"
            paths.extend(("--ratings", str(self.write(f"votes-{i}.json", ratings))))
        self.run_stage("score", "--output-dir", str(self.root / "score"), "--key",
                       str(self.root / "packet/review-key.json"), *paths)
        report = self.read("score/review-result.json")
        self.assertEqual(report["status"], "measured")
        self.assertEqual(report["reviewers"], 2)
        summary = report["summary"]
        self.assertEqual((summary["cases"], summary["paired"]), (18, 5))
        self.assertEqual(summary["usable_replies"], {"baseline": 6, "target": 5})
        self.assertEqual(summary["axes"]["naturalness"], dict.fromkeys(("target", "baseline", "tie", "split", "unscored"), 1))
        self.assertEqual(summary["axes"]["continuity"]["unscored"], 2)
        self.assertIsNone(report["cases"][5]["axes"])

    def test_no_paired_replies_leaves_quality_unmeasured(self) -> None:
        baseline, target, _ = self.captures()
        target["answers"] = dict.fromkeys(target["answers"])
        self.prepare(baseline, target)
        ratings = self.read("packet/ratings-template.json")
        ratings["reviewer"] = "reviewer-a"
        self.run_stage("score", "--output-dir", str(self.root / "score"), "--key",
                       str(self.root / "packet/review-key.json"), "--ratings", str(self.write("votes.json", ratings)))
        report = self.read("score/review-result.json")
        self.assertEqual((report["status"], report["summary"]["paired"]), ("unmeasured", 0))
        self.assertEqual(report["summary"]["usable_replies"], {"baseline": 6, "target": 0})

    def test_refuses_uncontrolled_captures_and_incomplete_or_wrong_packet_ratings(self) -> None:
        baseline, target, _ = self.captures()
        invalid = copy.deepcopy(target)
        invalid["controls"]["model"] = "different-model"
        rejected = self.root / "rejected"
        msg = self.reject_stage("prepare", "--output-dir", str(rejected), "--baseline",
                                str(self.write("before.json", baseline)), "--target", str(self.write("invalid.json", invalid)))
        self.assertIn("must match", msg)
        self.assertFalse(rejected.exists())
        self.prepare(baseline, target)
        ratings = self.read("packet/ratings-template.json")
        ratings["reviewer"] = "reviewer-a"
        args = ("score", "--output-dir", str(rejected), "--key", str(self.root / "packet/review-key.json"))
        self.assertIn("must be A, B, tie, or skip", self.reject_stage(*args, "--ratings", str(self.write("empty.json", ratings))))
        ratings["review_id"] = "different-packet"
        self.assertIn("different review packet", self.reject_stage(*args, "--ratings", str(self.write("wrong.json", ratings))))
        self.assertFalse(rejected.exists())


if __name__ == "__main__":
    unittest.main()
