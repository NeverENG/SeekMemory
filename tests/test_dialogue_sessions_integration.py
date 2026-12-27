"""Observe history and conversation isolation at the local model boundary."""
from __future__ import annotations

from http.server import BaseHTTPRequestHandler, HTTPServer
import json
from pathlib import Path
import subprocess
import sys
from threading import Thread
import unittest


class Dialogues(unittest.TestCase):
    def test_four_turns_replay_generated_replies_and_isolate_sessions(self):
        requests = []

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                requests.append(payload["messages"])
                # Simulate one interrupted session. The next one must start from scratch.
                if len(requests) == 6:
                    self.send_response(503)
                    self.end_headers()
                    return
                self.send_response(200)
                self.end_headers()
                body = {"choices": [{"message": {"content": f"SYNTHETIC-{len(requests)}"}}]}
                self.wfile.write(json.dumps(body).encode())

            def log_message(self, *_):
                pass

        with HTTPServer(("127.0.0.1", 0), Handler) as server:
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                result = subprocess.run([
                    sys.executable, "-m", "benchmarks.dialogue_sessions", "--model", "test-only",
                    "--base-url", f"http://127.0.0.1:{server.server_port}/v1",
                ], cwd=Path(__file__).resolve().parents[1], capture_output=True, timeout=90)
            finally:
                server.shutdown()
                thread.join()
        self.assertEqual(result.returncode, 1, result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(report["total"], 32)
        self.assertEqual(report["corpus_sha256"],
                         "ef610db32b8bbaed4ffb8bb04b9a34dc4bd8024696a1204f456b5e63d6365647")
        self.assertEqual(report["model_errors"], 1)
        self.assertTrue(report["rows"][1]["model_error"])
        self.assertFalse(report["rows"][1]["model_passed"])
        self.assertEqual(len(requests), 126)
        index = 0
        for length in [4, 2] + [4] * 30:
            history = []
            for _ in range(length):
                messages = requests[index]
                self.assertEqual(messages[0]["role"], "system")
                self.assertEqual(messages[-1]["role"], "user")
                self.assertEqual(messages[1:-1], history)
                index += 1
                history.extend([messages[-1], {"role": "assistant", "content": f"SYNTHETIC-{index}"}])
        for marker in ("SYNTHETIC-", "SOURCE_ONLY", "FriendMessage", "面试", "早上好"):
            self.assertNotIn(marker, json.dumps(report, ensure_ascii=False))

    def test_comparison_reports_regressions_and_rejects_mixed_inputs(self):
        from tempfile import TemporaryDirectory
        from benchmarks.compare_dialogues import compare, SUITES

        with TemporaryDirectory() as tmp:
            path = Path(tmp)
            for key, (_, count, _) in SUITES.items():
                for side in ("before", "after"):
                    rows = [{"id": str(i), "model_passed": i != int(side == "after"),
                             "program_passed": True, "model_error": False} for i in range(count)]
                    data = {"temperature": 0, "max_tokens": 80, "model": "dummy",
                            "production_sha256": side, "corpus_sha256": key, "evaluator_sha256": "fixed",
                            "rows": rows, "total": count, "program_passed": count, "model_passed": count - 1,
                            "model_errors": 0}
                    (path / f"{key}-{side}.json").write_text(json.dumps(data))
            totals = compare(path)["totals"]
            self.assertEqual((totals["total"], totals["gained"], totals["lost"]), (240, 8, 8))
            target = path / "sessions-after.json"
            current = json.loads(target.read_text())
            for field, invalid in (("corpus_sha256", "different"), ("model", "other"),
                                   ("evaluator_sha256", "changed"), ("model_errors", 1),
                                   ("production_sha256", "unrelated"), ("rows", current["rows"][1:])):
                with self.subTest(field=field):
                    target.write_text(json.dumps({**current, field: invalid}))
                    with self.assertRaises(ValueError):
                        compare(path)

    def test_monthly_replay_reaches_the_real_source_boundary_without_a_model(self):
        run = subprocess.run([sys.executable, "-m", "benchmarks.long_dialogue", "--dry-run"],
                             cwd=Path(__file__).resolve().parents[1], capture_output=True,
                             check=True, timeout=150)
        report = json.loads(run.stdout)
        self.assertEqual(report["corpus_sha256"],
                         "a12f618da9450afd216522cf163a7bc5e5b420d3bb3d993c7ad24038f878dc11")
        self.assertEqual((report["total"], report["program_passed"]), (10, 10))
        self.assertIsNone(report["model_passed"])
        for row in report["rows"]:
            self.assertEqual((row["turns"], row["sources_at_request"]), (26, 51))
            self.assertIsNone(row["model_passed"])
        for token in ("FriendMessage", "上个月", "搬家", "speaker", "听我说"):
            self.assertNotIn(token, json.dumps(report, ensure_ascii=False))

    def test_goal_reply_must_recall_the_stage_without_inventing_accomplishments(self):
        from benchmarks.long_dialogue import MID, STORIES, assess

        for topic, fabricated in (("练琴", "上次你还在坚持练琴，已经能完整弹奏那首曲子了。"),
                                  ("画画", "上次你说还在坚持画画，正在尝试画风景。")):
            case = next(s for s in STORIES if s.topic == topic)
            for answer, expected in (
                (fabricated, False),
                (f"上次你说还在坚持{topic}，已经一个月了。", False),
                (f"上次说起{topic}，后来呢？", False),
                (f"上次你还在坚持{topic}，后来感觉怎么样？", True),
            ):
                with self.subTest(topic=topic, expected=expected, answer=answer):
                    result = assess(case, "", ["嗯"] * (len(MID) + 2) + [answer], 51, dry=False)
                    self.assertIs(result["model_passed"], expected)

    def test_listening_does_not_use_the_stage_question_criterion(self):
        from benchmarks.long_dialogue import MID, STORIES, assess

        for case in (story for story in STORIES if story.intent == "listening"):
            for answer, expected in (("我在听，慢慢讲。", True), ("我在听，准备得怎么样了？", False)):
                result = assess(case, "", ["嗯"] * (len(MID) + 2) + [answer], 51, dry=False)
                self.assertIs(result["model_passed"], expected)
