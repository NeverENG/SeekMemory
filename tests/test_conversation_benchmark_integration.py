"""Run the frozen dialogue suites in clean interpreters, as for baseline comparisons."""

import json
from pathlib import Path
import subprocess
import sys
import unittest


class ConversationBenchmarkTest(unittest.TestCase):
    def run_suite(self, name):
        return json.loads(subprocess.check_output(
            [sys.executable, "-m", "benchmarks." + name],
            cwd=Path(__file__).resolve().parents[1], timeout=90,
        ))

    def check_report(self, report, count):
        self.assertEqual(len(report["rows"]), count)
        self.assertEqual([row for row in report["rows"] if not row["passed"]], [])

    def test_expression_ablation_preserves_context_and_never_prints_bodies(self):
        lines = subprocess.check_output(
            [sys.executable, "-B", "-m", "benchmarks.expression_ablation"],
            cwd=Path(__file__).resolve().parents[1], timeout=90,
        ).splitlines()
        self.assertEqual(len(lines), 48)
        for i in range(16):
            original, brief, off = map(json.loads, lines[i * 3:i * 3 + 3])
            self.assertEqual([r["variant"] for r in (original, brief, off)], ["original", "brief", "off"])
            for row in (original, brief, off):
                self.assertEqual(set(row), {"variant", "case", "small", "topic", "frame", "injected"})
                self.assertEqual(row["case"], i)
                self.assertEqual(row["topic"], original["topic"])
            if original["frame"]:
                self.assertGreater(original["injected"], brief["injected"])
                self.assertGreater(brief["injected"], off["injected"])

    def test_dialogue(self):
        self.check_report(self.run_suite("correction_dialogue"), 24)
        report = self.run_suite("conversation")
        for name in ("expression", "followup"):
            with self.subTest(name=name):
                self.check_report(report[name], 16)

    def test_extended_dialogue_and_recall(self):
        for name, count in (("natural_expression", 24), ("multi_followup", 18),
                            ("open_correction", 30), ("recall_audit", 24), ("recall_transfer", 18)):
            with self.subTest(name=name):
                self.check_report(self.run_suite(name), count)

    def test_platform_checks(self):
        report = self.run_suite("platform_checks")
        self.check_report(report, 55)
        self.assertEqual(len({row["id"] for row in report["rows"]}), 55)
        self.assertEqual(report["corpus_sha256"],
                         "6df35878e720e01cda284f3b49d873b796f02d933eb41b110f46a18a333aae3a")

    def test_memory_lifecycle(self):
        self.check_report(self.run_suite("memory_lifecycle"), 64)

    def test_memory_governance(self):
        self.check_report(self.run_suite("memory_governance"), 33)

    def test_memory_quality(self):
        self.check_report(self.run_suite("memory_quality"), 37)

    def test_owner_binding(self):
        self.check_report(self.run_suite("owner_binding"), 59)

    def test_companion_and_private_commands(self):
        for name, count in (("continuity", 56), ("self_management", 20), ("bot_status", 16),
                            ("platform_adapters", 54)):
            with self.subTest(name=name):
                self.check_report(self.run_suite(name), count)
