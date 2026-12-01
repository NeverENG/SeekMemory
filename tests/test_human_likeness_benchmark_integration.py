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


    def human_captures(self) -> tuple[dict, dict, str, str, str]:
        self.run_stage("human-export", "--output-dir", str(self.root / "human-inputs"))
        inputs = self.read("human-inputs/reply-inputs.json")
        reference = self.read("human-inputs/human-capture-template.json")
        ai = self.read("human-inputs/ai-capture-template.json")
        self.assertEqual(reference["suite_digest"], inputs["suite_digest"])
        self.assertEqual(ai["suite_digest"], inputs["suite_digest"])
        self.assertEqual({scene: sum(case["scene"] == scene for case in inputs["cases"])
                          for scene in ("private", "group")}, {"private": 6, "group": 6})
        self.assertTrue(all("rubric" not in case for case in inputs["cases"]))
        author_sheet = (self.root / "human-inputs/human-author.md").read_text(encoding="utf-8")
        self.assertIn(inputs["author_brief"], author_sheet)
        self.assertEqual(author_sheet.count("回复：________________"), 12)
        private, missing = [item["id"] for item in inputs["cases"] if item["scene"] == "private"][:2]
        group = next(item["id"] for item in inputs["cases"] if item["scene"] == "group")
        # Stand-in inputs test bookkeeping, not human or model quality.
        # 用测试替身检查计数，不产生真人或模型质量证据。
        reference["author"] = "fixture-writer"
        for case_id in (private, group, missing):
            reference["answers"][case_id] = "采集格式测试内容。"
        ai["label"] = "fixture-ai-run"
        ai["controls"] = {"model": "fixture-model", "persona": "shared-brief", "sampling": {}}
        for case_id in (private, group):
            ai["answers"][case_id] = "另一条采集格式测试内容。"
        return reference, ai, private, group, missing

    def test_human_comparison_separates_preference_from_identification(self) -> None:
        reference, ai, private, group, missing = self.human_captures()
        output = self.root / "human-packet"
        self.run_stage("human-prepare", "--human", str(self.write("reference.json", reference)),
                       "--ai", str(self.write("ai.json", ai)), "--output-dir", str(output))
        sheet = self.read("human-packet/review-sheet.json")
        self.assertEqual([case["id"] for case in sheet["cases"]], [private, group])
        self.assertIn("human_guess", sheet)
        rendered = json.dumps(sheet, ensure_ascii=False) + (output / "review.md").read_text(encoding="utf-8")
        for secret in (reference["author"], ai["label"], ai["controls"]["model"], "target_sides"):
            self.assertNotIn(secret, rendered)
        key = self.read("human-packet/review-key.json")
        rating_args = []
        for index in range(2):
            ratings = self.read("human-packet/ratings-template.json")
            ratings["reviewer"] = f"independent-reviewer-{index}"
            for case_id in (private, group):
                side = key["target_sides"][case_id]
                other = "B" if side == "A" else "A"
                ratings["votes"][case_id] = dict.fromkeys(sheet["axes"], "tie")
                ratings["votes"][case_id]["naturalness"] = other if case_id == private else side
                ratings["guesses"][case_id] = ((side if index == 0 else other) if case_id == private
                                                 else ("unsure" if index == 0 else side))
            rating_args += ["--ratings", str(self.write(f"human-votes-{index}.json", ratings))]
        self.run_stage("human-score", "--key", str(output / "review-key.json"),
                       "--output-dir", str(self.root / "human-score"), *rating_args)
        report = self.read("human-score/human-result.json")
        summary = report["summary"]
        self.assertEqual(report["track"], "human_vs_ai")
        self.assertEqual((summary["cases"], summary["paired"]), (12, 2))
        self.assertEqual(summary["usable_replies"], {"baseline": 3, "target": 2})
        self.assertEqual(summary["authorship"], {"human_chosen": 1, "ai_chosen": 2, "unsure": 1,
                                                  "decided": 3, "ai_mistaken_rate": 2 / 3})
        self.assertEqual(report["by_scene"]["private"]["axes"]["naturalness"]["baseline"], 1)
        self.assertEqual(report["by_scene"]["group"]["axes"]["naturalness"]["target"], 1)
        self.assertEqual(report["by_scene"]["group"]["authorship"]["unsure"], 1)
        self.assertIsNone(next(case["authorship"] for case in report["cases"] if case["id"] == missing))
        self.assertNotIn(reference["author"], json.dumps(report))

    def test_human_source_and_reviewer_boundaries(self) -> None:
        reference, ai, _, _, _ = self.human_captures()
        original = self.write("reference.json", reference)
        wrong = self.write("wrong-reference.json", {**reference, "method": "model-generated"})
        output = self.root / "human-packet"
        ai_path = self.write("ai.json", ai)
        self.assertIn("independently human-written", self.reject_stage(
            "human-prepare", "--human", str(wrong), "--ai", str(ai_path), "--output-dir", str(output)))
        self.assertFalse(output.exists())
        self.run_stage("human-prepare", "--human", str(original), "--ai", str(ai_path), "--output-dir", str(output))
        ratings = self.read("human-packet/ratings-template.json")
        ratings["reviewer"] = reference["author"].upper()
        for axis_votes in ratings["votes"].values():
            for axis in axis_votes:
                axis_votes[axis] = "skip"
        ratings["guesses"] = dict.fromkeys(ratings["guesses"], "unsure")
        ratings_path = self.write("human-votes.json", ratings)
        args = ("--key", str(output / "review-key.json"), "--ratings", str(ratings_path),
                "--output-dir", str(self.root / "result"))
        self.assertIn("cannot review their own replies", self.reject_stage("human-score", *args))
        self.assertIn("format or suite digest", self.reject_stage("score", *args))
        ratings["reviewer"] = "another-reviewer"
        self.write("human-votes.json", ratings)
        self.run_stage("human-score", *args)
        report = self.read("result/human-result.json")
        self.assertEqual(report["status"], "unmeasured")
        self.assertEqual(report["summary"]["authorship"]["unsure"], 2)
        self.assertIsNone(report["summary"]["authorship"]["ai_mistaken_rate"])


if __name__ == "__main__":
    unittest.main()
