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

    def test_spoken_questions_recover_the_requested_fact_without_shared_terms(self) -> None:
        name = self.save("用户希望被称为阿澄", "u1")
        job = self.save("他目前是一名景观设计师", "u1")
        origin = self.save("她的故乡是泉州", "u1")
        for question, expected in (("平时你咋叫我来着？", name), ("该怎么称呼我呀", name),
                                   ("还记得我干哪行吗", job), ("我的工作是啥来着", job),
                                   ("你记得我老家在哪儿不？", origin), ("我是哪个地方的人", origin)):
            with self.subTest(question=question):
                block, info = self.query(question)
                self.assertEqual(info["final_ids"], (expected.header.id,))
                self.assertIn(expected.payload["text"], block)

    def test_non_assertions_and_non_personal_facts_are_not_answers(self) -> None:
        for text in ("我的名字是什么？", "名字叫啥", "他叫过一辆出租车", "用户叫我帮忙取快递",
                     "用户的猫叫橘子", "主人的公司名叫云朵", "他不叫林舟", "姓名：未知",
                     "主人不是工程师", "职业是未知", "他的职业是医生吗", "他在做饭",
                     "她是机器人", "他是个好人", "他的老家不在南京", "她来自哪里？",
                     "他问朋友：你叫什么名字？"):
            self.save(text, "u1")
        for question in ("你记得我叫什么名字吗", "我做啥工作的", "我来自哪儿"):
            with self.subTest(question=question):
                block, info = self.query(question)
                self.assertEqual(block, "")
                self.assertEqual(info["final_ids"], ())

    def test_shared_information_about_another_person_does_not_become_self_profile(self) -> None:
        other = self.save("小周的基础信息是摄影师", "u2")
        block, info = self.query("小周的基础信息是什么")
        self.assertIn(other.header.id, info["final_ids"])
        self.assertIn("摄影师", block)

    def test_first_person_preferences_require_the_speaker_as_subject(self) -> None:
        self.save("最喜欢吃草莓蛋糕", "u2")
        self.save("最喜欢看科幻电影", "u1")
        self.assertEqual(self.query("我最喜欢吃什么蛋糕？")[0], "")
        own = self.save("最喜欢吃奶油蛋糕", "u1")
        self.assertEqual(self.query("我最喜欢吃什么蛋糕？")[1]["final_ids"], (own.header.id,))
