"""Local dialogue evaluation separates program facts, model replies and outages."""

import json
import os
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
import subprocess
import sys
from threading import Thread
import unittest

from benchmarks.dialogue_model import LocalChat


class DialogueQualityTest(unittest.TestCase):
    def report(self, *options: str, code: int = 0) -> dict:
        result = subprocess.run(
            [sys.executable, "-m", "benchmarks.dialogue_quality", *options],
            cwd=Path(__file__).resolve().parents[1], capture_output=True, timeout=90,
            env={**os.environ, "SEEKMEMORY_EVAL_API_KEY": ""},
        )
        self.assertEqual(result.returncode, code, result.stderr)
        for secret in ("我明天", "测试应答", "林海", "晴川", "调试错误"):
            self.assertNotIn(secret.encode(), result.stdout + result.stderr)
        return json.loads(result.stdout)

    def test_dry_run_only_scores_production_context(self):
        report = self.report("--dry-run")
        self.assertEqual((report["total"], report["program_passed"]), (20, 20))
        self.assertEqual(report["corpus_sha256"],
                         "2b9d7b85c92b4e7e19da3c814537b7c0b60a4cfd108fa99c314db48c58cedae3")
        self.assertIsNone(report["model_passed"])
        self.assertTrue(all(row["model_passed"] is None for row in report["rows"]))

    def test_local_chat_scoring_and_provider_failure(self):
        seen = []

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                seen.append([m["role"] for m in body["messages"]])
                if len(seen) == 1:
                    self.send_error(503, "unavailable")
                    return
                answer = {"早上好": "早上好！考试怎么样？", "大家好": "测试应答岩雀"}.get(
                    body["messages"][-1]["content"], "测试应答")
                self.send_response(200)
                self.end_headers()
                self.wfile.write(json.dumps({"choices": [{"message": {"content": answer}}]}).encode())

            def log_message(self, *_):
                pass

        with HTTPServer(("127.0.0.1", 0), Handler) as server:
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                report = self.report("--base-url", f"http://127.0.0.1:{server.server_port}/v1",
                                     "--model", "test-only", code=1)
            finally:
                server.shutdown()
                thread.join()
        self.assertEqual(seen, [["system", "user"]] * 40)
        self.assertEqual(report["model_errors"], 1)
        self.assertEqual(report["program_passed"], 20)
        rows = {row["id"]: row for row in report["rows"]}
        self.assertTrue(rows["return"]["model_error"])
        self.assertTrue(rows["morning"]["greeting"])
        self.assertEqual(rows["morning"]["question_marks"], 1)
        self.assertNotIn("greeting", rows["resume"])
        self.assertNotIn("greeting", rows["return"])  # A failed turn cannot establish quality.
        self.assertFalse(rows["correct"]["model_passed"])
        self.assertTrue(rows["decline"]["model_passed"])
        self.assertTrue(rows["private"]["forbidden_mention"])
        self.assertFalse(rows["private"]["model_passed"])

    def test_reject_remote_or_embedded_credentials(self):
        for url in ("https://remote.example/v1", "http://user:secret@localhost/v1"):
            with self.assertRaises(ValueError):
                LocalChat(url, "", "test")

    def test_followup_requires_a_question_without_assuming_success(self):
        from benchmarks.dialogue_quality import CASES, score
        self.assertTrue(score(CASES[0], "", "面试怎么样？", False)["model_passed"])
        for reply in ("你说过面试。", "恭喜面试成功！下一步呢？"):
            self.assertFalse(score(CASES[0], "", reply, False)["model_passed"])

    def test_holdout_is_a_separate_context_regression(self):
        report = self.report("--dry-run", "--holdout")
        self.assertEqual((report["total"], report["program_passed"]), (10, 10))
        self.assertEqual(report["corpus_sha256"],
                         "6695912075b9bce4d47a951b03084c0ab1c2f5aedb96b6794aacf8610d4b1927")
        self.assertIsNone(report["model_passed"])

    def test_transfer_corpus_is_separate_and_frozen(self):
        from benchmarks.dialogue_quality import CASES, HOLDOUT, TRANSFER
        cases = (*CASES, *HOLDOUT, *TRANSFER)
        self.assertEqual(len({case.key for case in cases}), len(cases))
        self.assertEqual(len({(case.first, case.last, case.middle, case.days) for case in cases}), len(cases))
        report = self.report("--dry-run", "--transfer")
        self.assertEqual((report["total"], report["program_passed"]), (18, 18))
        self.assertEqual(report["corpus_sha256"],
                         "b895daced0a4741eb28ba7ed64b1b1e055ff24ff9bea10fb562bedecef89c083")
        self.assertIsNone(report["model_passed"])
        self.assertEqual(sum(r["group"] == "continuation" for r in report["rows"]), 10)
        self.assertFalse(any("reply_chars" in r for r in report["rows"]))

    def test_blind_corpus_frozen_before_prompt_changes(self):
        from benchmarks.dialogue_quality import BLIND, CASES, HOLDOUT, TRANSFER
        cases = (*CASES, *HOLDOUT, *TRANSFER, *BLIND)
        self.assertEqual(len({case.key for case in cases}), len(cases))
        self.assertEqual(len({(c.first, c.last, c.middle, c.days) for c in cases}), len(cases))
        report = self.report("--dry-run", "--blind")
        self.assertEqual((report["total"], report["program_passed"]), (20, 20))
        self.assertEqual(report["corpus_sha256"],
                         "7f963b03924113ac52c12d4c6044c52095834760351e50b76855bf709ae73f76")
        self.assertEqual(sum(r["group"] == "continuation" for r in report["rows"]), 12)
        self.assertIsNone(report["model_passed"])
