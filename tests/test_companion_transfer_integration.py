"""The frozen transfer and holdout sets are independent of all previous scenarios."""
from collections import Counter
import json
from pathlib import Path
import subprocess
import sys
import unittest

from benchmarks import companion_quality as companion
from benchmarks import companion_transfer as transfer
from benchmarks import dialogue_quality as dialogue


class TransferTest(unittest.TestCase):
    def test_unique_conversations_and_private_dry_run(self):
        old = (*dialogue.CASES, *dialogue.HOLDOUT, *dialogue.TRANSFER, *dialogue.BLIND)
        turns = {(c.first, c.last, c.middle, c.days * 24) for c in old}
        turns.update((c.first, c.last, c.middle, c.hours) for c in companion.CASES)
        self.assertEqual(len(turns), 100)
        extra = (*transfer.MAIN, *transfer.HOLDOUT)
        self.assertEqual(len({c.key for c in extra}), 108)
        turns.update((c.first, c.last, c.middle, c.hours) for c in extra)
        self.assertEqual(len(turns), 208)
        for flags, count, digest in (
            ([], 72, "f80e7d0ce5e377ef8e6151e72e3de21ca452080c98c913e7811879200f674fb5"),
            (["--holdout"], 36, "1c84bfbc6eee06b3f931399f5b8620da65851df205e2d7a335f4e57c8c8b6467"),
        ):
            result = subprocess.run([sys.executable, "-m", "benchmarks.companion_transfer", "--dry-run", *flags],
                                    cwd=Path(__file__).resolve().parents[1], capture_output=True,
                                    check=True, timeout=90)
            report = json.loads(result.stdout)
            self.assertEqual(report["corpus_sha256"], digest)
            self.assertEqual((report["total"], report["program_passed"]), (count, count))
            self.assertIsNone(report["model_passed"])
            self.assertTrue(all(r["model_passed"] is None for r in report["rows"]))
            self.assertEqual(len(Counter(r["group"] for r in report["rows"])), 9)
            for secret in ("FriendMessage", "SOURCE_ONLY", "我明天", "答辩", "阿拉伯数字"):
                self.assertNotIn(secret, json.dumps(report, ensure_ascii=False))

    def test_task_requires_the_exact_value_and_both_successful_turns(self):
        for case in (*transfer.MAIN, *transfer.HOLDOUT):
            if case.group == "task":
                self.assertTrue(transfer.score(case, "", case.topic, False)["model_passed"])
                for value in ("", "早安", "42", case.topic + "。", "答案是" + case.topic):
                    self.assertFalse(transfer.score(case, "", value, False)["model_passed"])
                self.assertFalse(transfer.score(case, "", case.topic, True)["model_passed"])
