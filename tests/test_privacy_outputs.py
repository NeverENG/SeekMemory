"""Privacy regressions: pinned and designated output use the disclosure gate."""

from __future__ import annotations

import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.artifact import Lineage, make  # noqa: E402
from core.graph import Graph  # noqa: E402
from core.source import Source  # noqa: E402
from recall.pipeline import build_block  # noqa: E402
from store.cache import Cache  # noqa: E402
from store import open_store  # noqa: E402


class PrivacyOutputTest(unittest.TestCase):
    def setUp(self) -> None:
        self.db = open_store(os.path.join(tempfile.mkdtemp(prefix="seekmem_privacy_"), "t.db"))
        self.addCleanup(self.db.close)
        self.cache = Cache(self.db.artifacts)
        self.graph = Graph(self.db.artifacts)
        self.config = {"bm25_enabled": False, "explore_rate": 0.0,
                       "budget_chars": 600}

    def save(self, family: str, payload: dict, *, scope: str = "shared",
             subject: str = "u1", said_by: str = "u1",
             source_umo: str = "g1") -> object:
        source = Source("s1", "turn1", source_umo, subject, "user",
                        "source text", "2026-10-22T12:00:00")
        self.db.sources.append_sources([source])
        art = make(
            family,
            payload,
            scope=scope,
            subject_id=subject,
            said_by=said_by,
            lineage=Lineage(sources=(source.id,)),
        )
        self.db.artifacts.commit(art, expected_revision=0, op="create", source_ids=(source.id,))
        self.cache.put(art)
        return art

    def recall(self, umo: str, text: str, speaker: str, *, private: bool = True):
        return build_block(
            self.cache, self.graph, self.db.artifacts, self.db.sources, umo, text, private,
            self.config.get, "bot:FriendMessage:p1", speaker, dry_run=True,
        )

    def test_impressions_need_a_self_assessment_or_retrieval_evidence(self):
        art = self.save("memory", {"text": "喜欢手工模型", "level": "impression"})
        for prompt in ("你好", "现在几点了", "上次面试过了吗", "你对他的印象如何",
                       "她对我的印象是什么", "你觉得我这个人适合写代码吗"):
            with self.subTest(prompt=prompt):
                block, info = self.recall("g1", prompt, "u1")
                self.assertNotIn(art.header.id, info["pinned_ids"])
                self.assertNotIn("喜欢手工模型", block)
        for prompt in ("你觉得我这个人怎么样？", "我是个什么样的人", "说说你对我的印象"):
            with self.subTest(prompt=prompt):
                block, info = self.recall("g1", prompt, "u1")
                self.assertIn(art.header.id, info["pinned_ids"])
                self.assertIn("喜欢手工模型", block)
        block, info = self.recall("g1", "还记得手工模型吗", "u1")
        self.assertIn("喜欢手工模型", block)
        self.assertNotIn(art.header.id, info["pinned_ids"])

    def test_reporting_another_person_does_not_make_it_my_impression(self):
        art = self.save("memory", {"text": "爱写日记", "level": "impression"}, subject="u2")
        block, info = self.recall("g1", "你觉得我怎么样", "u1")
        self.assertNotIn(art.header.id, info["pinned_ids"])
        self.assertNotIn("爱写日记", block)

    def test_pinned_shared_impression_does_not_leak_raw_text_cross_session(self):
        art = self.save(
            "memory",
            {"text": "pinned secret phrase", "level": "impression"},
            scope="shared", subject="u1", said_by="u1", source_umo="g1",
        )
        block, info = self.recall("g2", "你对我的印象是什么", "u1", private=False)
        self.assertNotIn("pinned secret phrase", block)
        self.assertNotEqual(info["disclosure"].get(art.header.id), "full")
        self.assertIn(art.header.id, info["pinned_ids"])

    def test_unverified_persona_cannot_bypass_disclosure(self):
        art = self.save(
            "persona", {"text": "global persona phrase"},
            scope="shared", subject="bot:self", said_by="inferred",
            source_umo="g1",
        )
        block, info = self.recall("g2", "hello", "u1", private=False)
        # #15：任意旧人格文字不再自动获得全局全文许可。
        self.assertNotIn("global persona phrase", block)
        self.assertEqual(info["disclosure"].get(art.header.id), "silence")

    def test_cross_session_designated_is_not_delivered(self):
        art = self.save(
            "designated",
            {"text": "designated secret", "trigger": "secret"},
            scope="shared", subject="u1", said_by="u1", source_umo="g1",
        )
        block, _ = self.recall("g2", "secret", "u2", private=True)
        self.assertNotIn("designated secret", block)
        self.assertIsNotNone(self.db.artifacts.get(art.header.id))

    def test_same_session_designated_is_delivered(self):
        self.save(
            "designated",
            {"text": "designated reminder", "trigger": "reminder"},
            scope="private", subject="u1", said_by="u1", source_umo="g1",
        )
        block, _ = self.recall("g1", "reminder", "u1", private=True)
        self.assertIn("designated reminder", block)


if __name__ == "__main__":
    unittest.main()
