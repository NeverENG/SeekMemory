"""Run the frozen Chinese regression corpora against the production pipeline."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]


class RecallQualityTest(unittest.TestCase):
    def test_occupation_evidence_matrix(self) -> None:
        raw = subprocess.check_output([sys.executable, "-m", "benchmarks.occupation_matrix"],
                                      cwd=ROOT, timeout=60)
        report = json.loads(raw)
        self.assertEqual(report["questions"], 20)
        self.assertEqual(report["summary"]["total"], 240)
        self.assertEqual(report["summary"]["answerable"], 120)
        self.assertEqual(report["failures"], [])

    def test_required_evidence_and_exclusions(self) -> None:
        for suite, count in (("quality", 60), ("holdout", 40), ("work", 24), ("occupation", 18)):
            with self.subTest(suite=suite):
                result = subprocess.run(
                    [sys.executable, "-m", f"benchmarks.recall_{suite}"], cwd=ROOT,
                    capture_output=True, encoding="utf-8", timeout=60,
                )
                self.assertEqual(result.returncode, 0, result.stderr)
                report = json.loads(result.stdout)
                self.assertEqual(report["summary"]["total"], count)
                self.assertEqual(report["summary"]["answerable"], count // 2)
                self.assertEqual(report["summary"]["source_leak"], 0)
                self.assertEqual([row["id"] for row in report["rows"] if not row["passed"]], [])
