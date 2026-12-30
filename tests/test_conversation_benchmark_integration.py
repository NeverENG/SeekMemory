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
        self.assertEqual(len(lines), 64)
        for i in range(16):
            original, brief, off, online = map(json.loads, lines[i * 4:i * 4 + 4])
            self.assertEqual([r["variant"] for r in (original, brief, off)], ["original", "brief", "off"])
            self.assertEqual(online["variant"], "online")
            for row in (original, brief, off, online):
                self.assertEqual(set(row), {"variant", "case", "small", "topic", "frame", "injected"})
                self.assertEqual(row["case"], i)
                self.assertEqual(row["topic"], original["topic"])
            if original["frame"]:
                self.assertGreater(original["injected"], brief["injected"])
                self.assertGreater(brief["injected"], off["injected"])

    def test_frame_controls_preserve_persona_and_evidence_verbatim(self):
        from benchmarks.expression_ablation import FRAME, LISTEN_SUFFIX, ONLINE_SUFFIX, PREFIX, variant

        header = "角色设定\n\n" + PREFIX
        body = "第一行人格\n第二行人格\n\n合成证据【聊天方式】\n"
        original = header + FRAME + "\n" + body
        online = header + body + ONLINE_SUFFIX
        listening = header + body + LISTEN_SUFFIX
        for prompt in (original, online, listening):
            self.assertEqual(variant(prompt, "online"), prompt)
            self.assertEqual(variant(prompt, "original"), original)
            self.assertEqual(variant(prompt, "off"), header + body)
            brief = variant(prompt, "brief")
            self.assertTrue(brief.startswith(header))
            self.assertTrue(brief.endswith(body))
            self.assertEqual(brief.count(body), 1)
        for mode in ("original", "brief", "off", "online"):
            self.assertEqual(variant("无记忆段", mode), "无记忆段")
            for unknown in (online + "未知指令", listening + "未知指令", original + ONLINE_SUFFIX, original + LISTEN_SUFFIX):
                with self.assertRaises(ValueError) as error:
                    variant(unknown, mode)
                self.assertNotIn("合成证据", str(error.exception))

    def test_persona_rhythm_pairs_all_frames_without_dialogue_bodies(self):
        lines = subprocess.check_output(
            [sys.executable, "-B", "-m", "benchmarks.persona_rhythm"],
            cwd=Path(__file__).resolve().parents[1], timeout=90,
        ).splitlines()
        groups = {}
        for row in map(json.loads, lines):
            self.assertEqual(set(row), {"pack", "category", "index", "history", "variant", "prompt_chars"})
            key = row["pack"], row["history"], row["category"], row["index"]
            groups.setdefault(key, []).append((row["variant"], row["prompt_chars"]))
        counts = {"stop": 3, "listen": 1, "close": 2, "chat": 4, "invite": 2}
        self.assertEqual(set(groups), {
            (pack, history, category, index)
            for pack in ("big_fish", "tsundere_ojou")
            for history in ("question", "statement")
            for category, count in counts.items() for index in range(count)
        })
        for frames in groups.values():
            modes, sizes = zip(*frames)
            self.assertEqual(modes, ("original", "brief", "off", "online", "bare"))
            self.assertGreater(sizes[3], sizes[0])
            self.assertTrue(sizes[0] > sizes[1] > sizes[2] > sizes[4])

    def test_boundary_variants_keep_invites_separate_and_hide_dialogue(self):
        lines = subprocess.check_output(
            [sys.executable, "-B", "-m", "benchmarks.persona_boundaries"],
            cwd=Path(__file__).resolve().parents[1], timeout=90,
        ).splitlines()
        groups = {}
        for row in map(json.loads, lines):
            self.assertEqual(set(row), {"pack", "history", "category", "index", "variant", "prompt_chars"})
            key = row["pack"], row["history"], row["category"], row["index"]
            groups.setdefault(key, {})[row["variant"]] = row["prompt_chars"]
        self.assertEqual(len(groups), 28)
        self.assertEqual(len(lines), 132)
        for (_, _, category, _), lengths in groups.items():
            self.assertGreater(lengths["online"], lengths["original"])
            self.assertGreater(lengths["original"], lengths["brief"])
            self.assertGreater(lengths["brief"], lengths["off"])
            if category == "stop":
                self.assertGreater(lengths["cue"], lengths["original"])
            else:
                self.assertNotIn("cue", lengths)

    def test_reply_shape_counts_normalized_repeats_without_exposing_text(self):
        from benchmarks.persona_boundaries import reply_shape

        seen = {}
        self.assertEqual(reply_shape("好，Ａ。", seen), {"length": 2, "occurrence": 1})
        self.assertEqual(reply_shape("好 a!", seen), {"length": 2, "occurrence": 2})
        self.assertEqual(reply_shape("好 a!", {}), {"length": 2, "occurrence": 1})
        self.assertEqual(reply_shape("嗯", seen), {"length": 1, "occurrence": 1})
        self.assertEqual(reply_shape("🙂", seen), {"length": 0, "occurrence": 0})

    def test_initial_persona_profiles_include_clarification_controls(self):
        lines = subprocess.check_output(
            [sys.executable, "-B", "-m", "benchmarks.persona_initial"],
            cwd=Path(__file__).resolve().parents[1], timeout=90,
        ).splitlines()
        groups = {}
        for row in map(json.loads, lines):
            self.assertEqual(set(row), {"category", "index", "history", "profile", "prompt_chars"})
            key = row["category"], row["index"], row["history"]
            groups.setdefault(key, []).append((row["profile"], row["prompt_chars"]))
        self.assertEqual(len(groups), 28)
        for history in ("statement", "question"):
            for index in range(2):
                self.assertIn(("clarify", index, history), groups)
        for rows in groups.values():
            self.assertEqual([name for name, _ in rows], ["original", "identity", "rhythm"])
            sizes = dict(rows)
            self.assertLess(sizes["identity"], min(sizes["original"], sizes["rhythm"]))

    def test_ask_calibration_pairs_labels_without_exposing_transcripts(self):
        lines = subprocess.check_output(
            [sys.executable, "-B", "-m", "benchmarks.persona_initial", "--calibrate"],
            cwd=Path(__file__).resolve().parents[1], timeout=90,
        ).splitlines()
        groups = {}
        for row in map(json.loads, lines):
            self.assertEqual(set(row), {"case", "history", "expected"})
            groups.setdefault(row["case"], []).append((row["history"], row["expected"]))
        self.assertEqual(len(groups), 16)
        for cases in groups.values():
            self.assertCountEqual(cases, [(history, expected) for history in ("question", "statement")
                                          for expected in (True, False)])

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
