"""Run the frozen Chinese regression corpora against the production pipeline."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]


class RecallQualityTest(unittest.TestCase):
    def test_required_evidence_and_exclusions(self) -> None:
        for suite, count in (("quality", 60), ("holdout", 40), ("work", 24)):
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
