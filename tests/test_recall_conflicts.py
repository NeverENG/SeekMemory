"""Current profile answers must not silently choose between competing claims."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import unittest

from core.artifact import Lineage, make
from core.graph import Graph
from core.source import Source
from recall.pipeline import query_block
from store import open_store
from store.cache import Cache


class CurrentProfileTest(unittest.TestCase):
    def setUp(self) -> None:
        self.db = open_store(":memory:")
        self.addCleanup(self.db.close)
        self.cache = Cache(self.db.artifacts)
        self.graph = Graph(self.db.artifacts)
        self.now = datetime.now(timezone.utc).replace(microsecond=0)

    def save(self, body: str, minutes: int, *, speaker: str = "a", session: str = "here",
             evidence: str = "", role: str = "user", stamp: str = "") -> str:
        key = f"row{len(self.cache.active())}"
        at = stamp or (self.now - timedelta(minutes=minutes)).isoformat()
        source = Source(key, key, session, speaker, role, evidence or body, at)
        self.db.sources.append_sources([source])
        art = make("memory", {"level": "fact", "text": body}, subject_id="a", said_by=speaker,
                   scope="private", lineage=Lineage(sources=(key,)), time={"created": at})
        self.db.artifacts.commit(art, expected_revision=0, op="create", source_ids=(key,))
        self.cache.put(art)
        return art.header.id

    def ask(self, prompt: str = "我的名字是什么", hybrid: bool = True) -> tuple[str, dict]:
        settings = {"source_recall_enabled": True, "bm25_enabled": hybrid, "explore_rate": 0.0}
        return query_block(self.cache, self.graph, self.db.artifacts, self.db.sources,
                           "here", prompt, True, settings.get, "here", "a")

    def test_current_role_survives_prior_clause_in_same_fact(self) -> None:
        current = self.save("我以前是医生，现在是电工", 8)
        self.assertEqual(self.ask("我当前的工作岗位是什么？")[1]["final_ids"], (current,))

    def test_former_role_does_not_override_unrelated_current_fact(self) -> None:
        current = self.save("我以前在杭州上学，现在是电工", 8)
        self.assertEqual(self.ask("我现在的职业是什么？")[1]["final_ids"], (current,))
        self.assertFalse(self.ask("我之前的职业是什么？")[0])

    def test_source_order_over_insertion_order_and_no_hidden_writes(self) -> None:
        current = self.save("我叫林溪", 5, evidence="更正：我叫林溪")
        self.save("我叫林海", 40)
        before = list(self.db.ledger.entries())
        for hybrid in (True, False):
            block, info = self.ask(hybrid=hybrid)
            self.assertEqual(info["final_ids"], (current,))
            self.assertNotIn("林海", block)
            self.assertIn("林溪", block)
            self.assertNotIn("更正", block)
        self.assertEqual(list(self.db.ledger.entries()), before)

    def test_recency_alone_does_not_resolve_conflict(self) -> None:
        self.save("我叫林海", 40)
        self.save("我叫林溪", 5)
        self.assertEqual(self.ask()[0], "")

    def test_ambiguous_name_does_not_block_a_different_attribute(self) -> None:
        self.save("我叫林海", 40)
        self.save("我叫林溪", 5)
        job = self.save("我是建筑师", 2)
        self.assertEqual(self.ask("我是做什么的")[1]["final_ids"], (job,))
        self.assertEqual(self.ask("我的基础信息")[1]["final_ids"], (job,))

    def test_same_value_does_not_conflict(self) -> None:
        self.save("我叫林海", 40)
        self.save("我的姓名是林海", 1)
        self.assertIn("林海", self.ask()[0])

    def test_other_session_and_non_user_messages_cannot_replace_local_evidence(self) -> None:
        current = self.save("我叫林海", 40)
        self.save("我叫林溪", 5, session="elsewhere", evidence="更正：我叫林溪")
        self.save("我叫林夏", 4, role="assistant", evidence="更正：我叫林夏")
        self.save("我叫林泉", 3, speaker="b", evidence="更正：我叫林泉")
        self.assertEqual(self.ask()[1]["final_ids"], (current,))

    def test_correction_about_unrelated_attribute_cannot_decide_name(self) -> None:
        self.save("我叫林海", 40)
        self.save("我叫林溪", 5, evidence="更正：我来自南京")
        self.assertEqual(self.ask()[0], "")

    def test_uncertain_proposed_change_is_not_a_correction(self) -> None:
        self.save("我是建筑师", 40)
        self.save("我是教师", 5, evidence="打算转行，现在是教师")
        self.assertEqual(self.ask("我是做什么的")[0], "")

    def test_broken_time_withholds_contested_values(self) -> None:
        self.save("我叫林海", 20, stamp="not-a-date")
        self.save("我叫林溪", 5, evidence="更正：我叫林溪")
        self.assertEqual(self.ask()[0], "")

    def test_equal_timestamps_cannot_decide_correction_order(self) -> None:
        self.save("我叫林海", 5)
        self.save("我叫林溪", 5, evidence="更正：我叫林溪")
        self.assertEqual(self.ask()[0], "")

    def test_job_change_is_scoped_to_the_confirmed_new_role(self) -> None:
        self.save("我是工程师", 30)
        current = self.save("我刚换了一份工作，现在在做护理员", 3)
        self.assertEqual(self.ask("我当前的工作岗位是什么")[1]["final_ids"], (current,))

    def test_job_change_does_not_establish_a_new_name(self) -> None:
        self.save("我叫林海", 40)
        self.save("我叫林溪", 5, evidence="我刚转行，我叫林溪")
        self.assertEqual(self.ask()[0], "")
