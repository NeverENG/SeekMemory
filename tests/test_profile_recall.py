"""Profile facts should answer the question about the speaker, including after fallback."""

from __future__ import annotations

import datetime
import unittest

from core.artifact import Artifact, Lineage, make
from core.graph import Graph
from core.source import Source
from recall.pipeline import query_block
from store import open_store
from store.cache import Cache


class ProfileRecallTest(unittest.TestCase):
    owner = "test:FriendMessage:u1"

    def setUp(self) -> None:
        self.db = open_store(":memory:")
        self.addCleanup(self.db.close)
        self.cache = Cache(self.db.artifacts)
        self.graph = Graph(self.db.artifacts)

    def save(self, text: str, subject: str, *, tags: tuple[str, ...] = ()) -> Artifact:
        identity = f"s{len(self.cache.active())}"
        source = Source(identity, identity, "g1", "u1", "user", text,
                        datetime.datetime.now().isoformat(timespec="seconds"))
        self.db.sources.append_sources([source])
        art = make("memory", {"level": "fact", "text": text, "tags": list(tags)},
                   subject_id=subject, said_by="u1", scope="shared",
                   lineage=Lineage(sources=(identity,)))
        self.db.artifacts.commit(art, expected_revision=0, op="create", source_ids=(identity,))
        self.cache.put(art)
        return art

    def query(self, text: str, speaker: str = "u1", *, hybrid: bool = True) -> tuple[str, dict]:
        conf = {"source_recall_enabled": True, "bm25_enabled": hybrid, "explore_rate": 0.0}
        return query_block(self.cache, self.graph, self.db.artifacts, self.db.sources,
                           "g1", text, False, conf.get, self.owner, speaker)

    def test_speaker_is_not_necessarily_the_subject(self) -> None:
        self.save("我的名字叫小李", "u2")
        self.save("用户住在杭州", "user(unknown)")
        for question in ("我的名字", "你知道我的基础信息吗"):
            for hybrid in (True, False):
                with self.subTest(question=question, hybrid=hybrid):
                    block, info = self.query(question, hybrid=hybrid)
                    self.assertEqual(block, "")
                    self.assertEqual(info["picked_ids"], ())
                    self.assertEqual(info["final_ids"], ())

    def test_matching_tag_or_recency_does_not_establish_a_name(self) -> None:
        self.save("主人常去游泳", "u1", tags=("名字",))
        self.save("他的猫叫团子", "u1")
        for question in ("你还记得我名字吗", "我叫什么", "我的名字"):
            with self.subTest(question=question):
                block, info = self.query(question)
                self.assertEqual(block, "")
                self.assertEqual(info["final_ids"], ())

    def test_only_the_requested_attribute_survives_all_paths(self) -> None:
        name = self.save("他叫林舟", "owner")
        job = self.save("职业是建筑师", self.owner)
        origin = self.save("他是杭州人", "u1")
        for question, expected in (("我的名字", name), ("我是做什么的", job),
                                   ("我是哪里人", origin)):
            with self.subTest(question=question):
                block, info = self.query(question)
                self.assertEqual(info["final_ids"], (expected.header.id,))
                self.assertIn(expected.payload["text"], block)

    def test_non_owner_and_anonymous_speakers_cannot_inherit_owner_facts(self) -> None:
        self.save("他的名字叫小王", "owner")
        for speaker in ("u2", ""):
            with self.subTest(speaker=speaker):
                self.assertEqual(self.query("我的名字", speaker)[0], "")

    def test_non_profile_question_keeps_shared_group_context(self) -> None:
        self.save("小王喜欢蓝莓蛋糕", "u2")
        self.assertIn("蓝莓蛋糕", self.query("小王喜欢蓝莓蛋糕吗")[0])
