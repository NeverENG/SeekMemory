"""Private status replies against immutable evidence and verified V2 snapshots."""

from datetime import datetime, timedelta, timezone
import unittest
from unittest.mock import patch

from benchmarks.conversation_expression import Case, SESSION, _prepare
from core.source import Source
from services.private_status import PrivateStatus, recognizes
from store import open_store
from store.cache import Cache

NOW = datetime(2026, 12, 30, 10, tzinfo=timezone(timedelta(hours=8)))


class PrivateStatusTest(unittest.TestCase):
    def setUp(self):
        self.db = open_store(":memory:")
        self.addCleanup(self.db.close)
        self.service = PrivateStatus(self.db.artifacts, self.db.sources, self.db.relationship_events)
        self.counter = 0

    def ask(self, text, session=SESSION, speaker="u1", **kwargs):
        self.counter += 1
        key = f"query_{self.counter}"
        row = Source(key, key, session, speaker, "user", text, NOW.isoformat())
        self.db.sources.append_sources([row])
        before = list(self.db.ledger.entries())
        body = self.service.respond(text, session=session, speaker=speaker, source_id=key,
                                    private=kwargs.pop("private", True), now=NOW, **kwargs)
        self.assertEqual(list(self.db.ledger.entries()), before)
        for raw in ("SOURCE_ONLY", SESSION, "u1", "query_", "evidence_", "relationship_"):
            self.assertNotIn(raw, body)
        return body

    def test_verified_status_includes_dimensions_and_same_session_usage_only(self):
        _prepare(self.db, Cache(self.db.artifacts), Case("care"), NOW)
        response = self.ask("查看陪伴状态")
        for label in ("好感度", "相处温和", "熟悉度", "亲切感", "信任感", "紧张度", "稳定性", "可信度",
                      "最近 7 天", "6 条输入"):
            self.assertIn(label, response)
        self.assertIn("证据不足", self.ask("查看我的好感度", "other:FriendMessage:u1"))
        self.assertIn("证据不足", self.ask("查看我的好感度", "bot:FriendMessage:u2", "u2"))
        self.assertIn("已关闭", self.ask("查看我的好感度", enabled=False))

    def test_missing_and_sparse_observations_do_not_invent_score(self):
        self.assertIn("证据不足", self.ask("查看我的好感度"))
        _prepare(self.db, Cache(self.db.artifacts), Case("thin", count=1), NOW)
        self.assertIn("证据不足", self.ask("查看我的好感度"))

    def test_help_and_exact_source_binding(self):
        for phrase in ("记忆帮助", "查看我的使用情况", "查看我的好感度", "查看陪伴状态"):
            self.assertTrue(recognizes(phrase))
            self.assertFalse(recognizes("他说" + phrase))
            self.assertEqual(self.ask(phrase, private=False), "")
            self.assertEqual(self.ask(phrase, "bot:GroupMessage:room"), "")
            self.assertEqual(self.ask(phrase, speaker="other"), "")
        help_text = self.ask("记忆帮助")
        self.assertIn("查看陪伴状态", help_text)
        self.assertIn("确认遗忘", help_text)
        self.assertEqual(self.service.respond("查看我的使用情况", session=SESSION, speaker="u1",
                                              private=True, now=NOW, source_id=f"query_{self.counter}"), "")

    def test_usage_excludes_hidden_platforms_future_and_assistant_turns(self):
        rows = [
            Source(str(i), str(i), session, speaker, role, "SOURCE_ONLY", (NOW - age).isoformat())
            for i, (session, speaker, role, age) in enumerate((
                (SESSION, "u1", "user", timedelta(hours=2)),
                (SESSION, "u1", "user", timedelta(days=6)),
                (SESSION, "u1", "user", timedelta(days=7)),
                (SESSION, "u1", "user", timedelta(hours=-1)),
                (SESSION, "bot", "assistant", timedelta(hours=1)),
                (SESSION, "u2", "user", timedelta(hours=1)),
                ("other:FriendMessage:u1", "u1", "user", timedelta(hours=1)),
            ))
        ]
        self.db.sources.append_sources(rows)
        response = self.ask("查看我的使用情况")
        self.assertIn("2 天发过消息", response)
        self.assertIn("2 条输入", response)
        with patch.object(self.db.sources, "session_sources", side_effect=RuntimeError("SOURCE_ONLY")):
            self.assertIn("暂时无法统计", self.ask("查看陪伴状态"))
