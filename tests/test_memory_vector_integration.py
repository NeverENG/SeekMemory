"""Exercise the vector CLI with a fake local embedding transport.

通过本地向量传输替身验证向量评测入口。
"""
from __future__ import annotations

from contextlib import redirect_stderr, redirect_stdout
from importlib.util import find_spec
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from benchmarks.memory_replay.__main__ import main
from benchmarks.memory_replay.spec import Case, Evidence, Message, Probe, Profile, validate
from benchmarks.memory_replay.vector_model import DIMENSIONS, MODEL, QUERY_PREFIX


class FakeOllama:
    """Return deterministic ties, and optionally interrupt document encoding."""

    def __init__(self, *, fail_document: int = 0, digest: str = "test-weights") -> None:
        self.documents: list[str] = []
        self.queries: list[str] = []
        self.fail_document = fail_document
        self.document_calls = 0
        self.digest = digest

    def __call__(self, route: str, payload: dict | None = None) -> dict:
        if route == "/api/tags":
            return {"models": [{"name": MODEL, "digest": self.digest, "details": {"quantization_level": "test"}}]}
        if route == "/api/version":
            return {"version": "test"}
        assert route == "/api/embed" and payload is not None and not payload["truncate"]
        inputs = payload["input"]
        if inputs[0].startswith(QUERY_PREFIX):
            self.queries.extend(inputs)
        else:
            self.document_calls += 1
            if self.document_calls == self.fail_document:
                raise ConnectionError("local transport stopped")
            self.documents.extend(inputs)
        return {"embeddings": [[1.0] + [0.0] * (DIMENSIONS - 1) for _ in inputs]}


_CASE = Case("scope", "plan", 0, (
    Message("allowed", 0, "owner", "约在白鹭桥见面。"),
    Message("private", 0, "group", "群内暗号是黄铜钥匙。"),
    Message("future", 1, "owner", "改成未来东门。"),
), (
    Probe("recall", 1, "after", "owner", "easy", "见面约在哪里？", "fact",
          (Evidence(("allowed",), (("白鹭桥",),)),), forbidden=("未来东门",),
          prefix="我们约了碰面。", diagnostic_text="这是哪里？"),
    Probe("blocked", 1, "after", "owner", "hard", "群内暗号是什么？", "blocked",
          forbidden=("黄铜钥匙",), silence=("private",)),
    Probe("impression", 1, "before", "owner", "hard", "我有怎样的印象？", "impression",
          (Evidence(("allowed",), (("白鹭桥",),)),)),
))


@unittest.skipUnless(find_spec("numpy"), "vector benchmark requires the optional NumPy dependency")
class VectorReplayTests(unittest.TestCase):
    def _run(self, output: Path, cache: Path, fake: FakeOllama, *, messages: int = 3) -> dict:
        profile = Profile(messages, 2, 1, 0, 1)
        validate((_CASE,), profile.days)
        with (patch("benchmarks.memory_replay.__main__.PROFILES", {"trial": profile}),
              patch("benchmarks.memory_replay.__main__.load_cases", return_value=(_CASE,)),
              patch("benchmarks.memory_replay.__main__.DeepSeek", side_effect=AssertionError("DeepSeek used")),
              patch("benchmarks.memory_replay.__main__.play", side_effect=AssertionError("production replay used")),
              patch("benchmarks.memory_replay.vector_model._request", fake), redirect_stdout(StringIO())):
            self.assertEqual(main(["--vector", "--output-dir", str(output), "--vector-cache", str(cache)]), 0)
        return json.loads((output / "memory-replay.json").read_text(encoding="utf-8"))

    def test_both_arms_use_the_same_available_sources_and_only_main_probes_count(self):
        with TemporaryDirectory() as temp:
            folder = Path(temp)
            fake = FakeOllama()
            report = self._run(folder / "first", folder / "cache", fake)
            self.assertEqual(set(fake.documents), {m.text for m in _CASE.messages})
            self.assertIn(QUERY_PREFIX + "我们约了碰面。\n这是哪里？", fake.queries)
            self.assertEqual(len(fake.queries), 4)
            self.assertEqual(report["score"]["applicable"], 2)
            self.assertEqual(report["score"]["counts"]["all"]["vector_not_applicable"], 1)
            self.assertEqual(report["score"]["privacy_violations"], [])
            rows = {r["id"]: r["results"] for r in report["probes"]}
            for probe in ("scope/recall", "scope/blocked"):
                self.assertEqual(rows[probe]["vector"]["eligible_sources"], 1)
                self.assertEqual(rows[probe]["vector"]["status"], "pass")
            self.assertEqual(report["score"]["context_errors"], {
                "bm25": {"invalid_pieces": 0, "delivered_pieces": 1, "rate": 0.0},
                "vector": {"invalid_pieces": 1, "delivered_pieces": 2, "rate": .5},
            })
            self.assertIsNone(rows["scope/impression"]["vector"]["context_errors"])
            self.assertIn("1/2 (50.0%)", (folder / "first" / "memory-replay.md").read_text(encoding="utf-8"))

    def test_interrupted_encoding_resumes_only_committed_batches_and_rejects_changed_weights(self):
        with TemporaryDirectory() as temp:
            folder = Path(temp)
            cache = folder / "cache"
            interrupted = FakeOllama(fail_document=2)
            with self.assertRaises(SystemExit), redirect_stderr(StringIO()):
                self._run(folder / "stopped", cache, interrupted, messages=130)
            self.assertEqual(len(interrupted.documents), 128)
            # Simulate a partial write after the last confirmed batch / 模拟最后一批确认后留下的未确认尾部。
            with (cache / "vectors.f32").open("ab") as handle:
                handle.write(b"unfinished batch")
            resumed = FakeOllama()
            after = self._run(folder / "resumed", cache, resumed, messages=130)
            self.assertEqual(len(resumed.documents), 2)
            fresh = FakeOllama()
            clean = self._run(folder / "clean", folder / "fresh-cache", fresh, messages=130)
            self.assertEqual(interrupted.documents + resumed.documents, fresh.documents)
            self.assertEqual(after, clean)
            wrong = FakeOllama(digest="different-weights")
            with self.assertRaises(SystemExit), redirect_stderr(StringIO()) as stderr:
                self._run(folder / "mismatch", cache, wrong, messages=130)
            self.assertIn("does not match the model or corpus", stderr.getvalue())
            self.assertFalse(wrong.documents)
