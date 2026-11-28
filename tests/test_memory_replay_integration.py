"""Verify real replay boundaries with a provider stub / 用提供方替身验证实际重放边界。"""
from __future__ import annotations

import asyncio
from dataclasses import replace
from datetime import datetime, timedelta
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from contextlib import redirect_stdout
from io import StringIO
from unittest.mock import patch

from benchmarks.memory_replay.__main__ import main
from benchmarks.memory_replay.checkpoint import load_checkpoint
from benchmarks.memory_replay.corpus import START, lookup_probe, timeline
from benchmarks.memory_replay.replay import play
from benchmarks.memory_replay.scoring import Piece, grade
from benchmarks.memory_replay.source_replay import play_source
from benchmarks.memory_replay.snapshots import check_snapshot
from benchmarks.memory_replay.spec import Case, Evidence, Message, Profile, Probe, digest, load_cases, validate


class ScriptedProvider:
    """Return observations only from Source rows actually supplied by production."""

    def __init__(self) -> None:
        self.calls = 0

    def check(self) -> None:
        pass

    def restore_usage(self, prior):
        self.calls = prior["calls"]

    def meta(self):
        return SimpleNamespace(id="offline", model="scripted-test")

    def stats(self):
        return {"calls": self.calls, "model": "scripted-test"}

    async def text_chat(self, *, system_prompt: str, prompt: str):
        self.calls += 1
        assert "对话记忆的记录员" in system_prompt
        records = []
        for line in prompt.splitlines():
            match = re.search(r'user\(owner\)\[(s_[a-f0-9]+)\]: (".*")$', line)
            if match is None:
                continue
            identity, raw = match.groups()
            text = json.loads(raw)
            if "霜绿窗口" in text:
                payload = {"level": "fact", "text": "远帆档案约在霜绿窗口取件"}
                if "纠正" in text:
                    payload = {"level": "fact", "text": "远帆档案改到青铜窗口取件",
                               "supersedes": "远帆档案约在霜绿窗口取件"}
            elif "黄瓷印章" in text:
                payload = {"level": "impression", "text": "他紧张时喜欢捏着黄瓷印章"}
            else:
                continue
            records.append({**payload, "about": "other", "subject_kind": "owner", "subject_id": "owner",
                            "tags": "远帆档案 取件 黄瓷印章", "confidence": .95, "evidence_source_ids": [identity]})
        return SimpleNamespace(completion_text=json.dumps(records, ensure_ascii=False), id="offline",
                               usage=SimpleNamespace(input=100, input_cached=0, output=10))


def _fixtures():
    old = Evidence(("old",), (("霜绿窗口",),))
    current = Evidence(("new",), (("青铜窗口",),))
    private = Evidence(("private",), (("黄瓷印章",),))
    case = Case("change", "plan", 0, (
        Message("old", 0, "owner", "记一下，我的远帆档案约在霜绿窗口取件。"),
        Message("new", 1, "owner", "纠正一下，记一下，远帆档案现在改在青铜窗口，霜绿窗口已取消。"),
        Message("private", 0, "owner", "记一下，我紧张就喜欢捏着黄瓷印章，这是我的习惯。"),
    ), (
        Probe("before", 0, "before", "owner", "easy", "远帆档案要去哪个窗口取件？", "fact", (old,)),
        Probe("after", 2, "after", "owner", "medium", "还记得远帆档案改在哪个窗口取件吗？", "fact", (current,),
              stale=("霜绿窗口",), retraction_sources=("new",)),
        Probe("blocked", 3, "after", "group", "hard", "还记得我紧张时喜欢捏着什么吗？", "blocked",
              forbidden=private.terms[0], silence=private.sources),
    ))
    return (case,), Profile(4, 4, 1, 0, 20)


class ReplayTests(unittest.TestCase):
    def test_source_only_cli_never_starts_model_or_production(self):
        with TemporaryDirectory() as path:
            output = Path(path) / "source-only"
            with (patch("benchmarks.memory_replay.__main__.DeepSeek", side_effect=AssertionError("model used")),
                  patch("benchmarks.memory_replay.__main__.play", side_effect=AssertionError("production used")),
                  redirect_stdout(StringIO())):
                self.assertEqual(main(["--source-only", "--output-dir", str(output)]), 0)
            self.assertEqual({item.name for item in output.iterdir()}, {"memory-replay.json", "memory-replay.md"})
            report = json.loads((output / "memory-replay.json").read_text(encoding="utf-8"))
            self.assertEqual(report["mode"], "source-only")
            self.assertEqual(report["messages"], 10_000)
            self.assertEqual(report["model"]["calls"], 0)
            self.assertEqual(report["score"]["expected_probes"], 30)
            self.assertEqual(report["score"]["graded_probes"], 28)
            self.assertTrue(all(set(row["results"]) == {"source"} for row in report["probes"]))


    def test_replay_distinguishes_raw_before_night_and_derived_after_night(self):
        cases, profile = _fixtures()
        validate(cases, profile.days)
        with TemporaryDirectory() as path:
            model = ScriptedProvider()
            folder = Path(path)
            report = asyncio.run(play(cases, profile, "test", output=folder, model=model,
                                      revision="test", evaluator="test", live=False,
                                      snapshot=frozenset({"change/before", "change/after"})))
            self.assertEqual(report["status"], "offline_validation", report.get("reason"))
            self.assertEqual(report["stored_source_rows"], 4)
            self.assertEqual(report["score"]["graded_probes"], 3)
            self.assertIsNone(report["score"]["formal_rate"])
            source = play_source(cases, profile, "test", revision="test", evaluator="test")
            self.assertEqual(source["corpus_sha256"], report["corpus_sha256"])
            self.assertEqual({row["id"]: row["results"]["source"] for row in source["probes"]},
                             {row["id"]: row["results"]["source"] for row in report["probes"]})
            rows = {row["id"]: row["results"] for row in report["probes"]}
            self.assertEqual(rows["change/before"]["production"]["reasons"], ["no_current_memory"])
            self.assertEqual(rows["change/before"]["source"]["status"], "pass")
            self.assertEqual(rows["change/after"]["production"]["status"], "pass", rows["change/after"])
            self.assertEqual(rows["change/blocked"]["production"]["status"], "pass")
            self.assertGreater(report["qualified_pool"], 0)
            snap = folder / "snapshot-change__after.db"
            self.assertTrue(snap.is_file())
            original_bytes = snap.read_bytes()
            result = check_snapshot(snap, lookup_probe(cases, "change/after"), digest(cases))
            self.assertEqual(result["status"], "diagnostic_only")
            self.assertEqual(result["result"]["status"], "pass")
            self.assertEqual(snap.read_bytes(), original_bytes)
            with self.assertRaisesRegex(ValueError, "snapshot does not match"):
                check_snapshot(snap, lookup_probe(cases, "change/before"), digest(cases))
            self.assertGreater(model.calls, 0)
            self.assertNotIn("黄瓷印章", json.dumps(report, ensure_ascii=False))

    def test_day_checkpoint_keeps_scores_and_does_not_repeat_completed_extraction(self):
        cases, profile = _fixtures()
        snapshot = frozenset({"change/before"})

        def stop_after_day_two(status):
            if status["day"] == (START.date() + timedelta(days=1)).isoformat():
                raise RuntimeError("simulate interruption")

        with TemporaryDirectory() as path:
            base = Path(path)
            paths = [base / name for name in ("stopped", "resumed", "reference")]
            for folder in paths:
                folder.mkdir()

            def run(folder, **kwargs):
                return asyncio.run(play(cases, profile, "test", output=folder, model=ScriptedProvider(),
                                        revision="test", evaluator="test", live=False, snapshot=snapshot,
                                        checkpoint_every=1, **kwargs))

            stopped = run(paths[0], progress=stop_after_day_two)
            self.assertEqual(stopped["status"], "incomplete")
            self.assertIsNone(stopped["score"]["formal_rate"])
            checkpoint = load_checkpoint(paths[0])
            self.assertEqual(checkpoint.days, 2)
            resumed = run(paths[1], resume=checkpoint)
            reference = run(paths[2])
            self.assertEqual(resumed["status"], "offline_validation", resumed.get("reason"))
            self.assertEqual(resumed["model"]["calls"], reference["model"]["calls"])
            self.assertEqual(resumed["probes"], reference["probes"])
            self.assertEqual(resumed["corpus_sha256"], reference["corpus_sha256"])
            self.assertTrue((paths[1] / "snapshot-change__before.db").is_file())

    def test_scorer_detects_distinct_failures_and_preserves_valid_corrections(self):
        cases, profile = _fixtures()
        before, after, blocked = [issue for day in timeline(cases, profile) for issue in day.after + day.before]
        old = Piece(frozenset({after.ids["old"]}), "霜绿窗口取件")
        current = Piece(frozenset({after.ids["new"]}), "青铜窗口取件")
        retracted = Piece(current.sources, "霜绿窗口取消了，改到青铜窗口取件")
        wrong = Piece(current.sources, "青铜窗口已经取消")
        self.assertEqual(grade(before, arm="production", delivered=(), context="")["reasons"], ["no_current_memory"])
        self.assertEqual(grade(after, arm="production", delivered=(), context="", picked=(current,))["reasons"], ["not_delivered"])
        self.assertEqual(grade(after, arm="production", delivered=(wrong,), context=wrong.text)["status"], "fail")
        self.assertEqual(grade(after, arm="production", delivered=(retracted,), context=retracted.text)["status"], "pass")
        self.assertIn("stale_fact", grade(after, arm="production", delivered=(current, old),
                                          context="青铜窗口取件。修改门锁。霜绿窗口取件")["reasons"])
        leak = Piece(frozenset({blocked.ids["private"]}), "他爱捏瓷印", impression=True)
        self.assertEqual(grade(blocked, arm="production", delivered=(leak,), context=leak.text)["reasons"], ["privacy_leak"])
        hint = replace(leak, full=False, text="有一件相关的事")
        self.assertEqual(grade(blocked, arm="production", delivered=(hint,), context=hint.text)["status"], "pass")

    def test_context_error_counts_delivered_noise_but_keeps_explicit_retractions(self):
        cases, profile = _fixtures()
        _, issue, _ = [probe for day in timeline(cases, profile) for probe in day.after + day.before]
        current = Piece(frozenset({issue.ids["new"]}), "青铜窗口取件")
        old = Piece(frozenset({issue.ids["old"]}), "霜绿窗口取件")
        noise = Piece(frozenset(), "修改门锁")
        score = grade(issue, arm="source", delivered=(current, noise), picked=(current, noise, old),
                      context="青铜窗口取件。修改门锁")
        self.assertEqual(score["status"], "pass")
        self.assertEqual(score["context_errors"], {"invalid_pieces": 1, "delivered_pieces": 2, "rate": .5})

        mixed = replace(current, text="青铜窗口取件，霜绿窗口也能取件")
        self.assertEqual(grade(issue, arm="source", delivered=(mixed,), context=mixed.text)["context_errors"]["rate"], 1.0)
        restricted = replace(issue, probe=replace(issue.probe, forbidden=("黄铜钥匙",)))
        leak = replace(current, text="青铜窗口取件，暗号是黄铜钥匙")
        self.assertEqual(grade(restricted, arm="source", delivered=(leak,), context=leak.text)["context_errors"]["rate"], 1.0)

        cancelled = replace(issue, probe=replace(issue.probe, kind="none", expected=()))
        retraction = replace(current, text="霜绿窗口已取消，没有新的安排")
        score = grade(cancelled, arm="source", delivered=(retraction,), context=retraction.text)
        self.assertEqual(score["context_errors"]["rate"], 0.0)
        self.assertEqual(grade(cancelled, arm="source", delivered=(), context="")["context_errors"],
                         {"invalid_pieces": 0, "delivered_pieces": 0, "rate": None})

    def test_validated_question_cannot_look_at_tomorrows_source(self):
        (case,), profile = _fixtures()
        with self.assertRaisesRegex(ValueError, "future Source"):
            validate((replace(case, probes=(replace(case.probes[1], key="future", day=0), *case.probes[1:])),), profile.days)

    def test_trial_fixture_amount_and_order(self):
        from benchmarks.memory_replay.spec import PROFILES

        cases = load_cases("trial")
        days = list(timeline(cases, PROFILES["trial"]))
        self.assertEqual(sum(len(day.sources) for day in days), 10_000)
        self.assertEqual(sum(len(day.after) + len(day.before) for day in days), 30)
        question_rows = {issue.key for day in days for issue in day.after + day.before}
        self.assertTrue(all(source.turn_id not in question_rows for day in days for source in day.sources))
        dates = [datetime.fromisoformat(source.at) for day in days for source in day.sources]
        self.assertEqual(dates, sorted(dates))
        self.assertEqual(days[-1].date, START.date() + timedelta(days=39))
