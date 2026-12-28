"""Pause extraction or storage writes, then resume without losing queued evidence."""
from __future__ import annotations

import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from adapters.astrbot.time import AstrBotBuffer, AstrBotRunRecorder
from app.runtime import RunRecorder
from store import open_store


class BacklogTest(unittest.TestCase):
    def test_pressure_defers_both_roles_and_limits_live_and_reloaded_projection(self):
        store = open_store(":memory:")
        self.addCleanup(store.close)
        pressure = True
        buffer = AstrBotBuffer(extraction=store.extraction, clock=time.time,
                               defer_reply=lambda: pressure)
        recorder = AstrBotRunRecorder(sources=store.sources, buffer=buffer, checkpoint=None,
                                      episodes=None, clock=time.time)

        def pair(i):
            user = recorder.record_user(session_id="s", text="test", speaker_id="u",
                                        event_id=f"e{i}", deferred=pressure)
            reply = recorder.record_reply(session_id="s", text="reply", speaker_id="bot",
                                          run_id=f"r{i}", turn_id=f"t{i}", reply_to=user.source_id)
            return user.source_id, reply.assistant_source_id

        expected = set(pair(0))
        self.assertEqual(store.extraction.queue_counts()["deferred"], 2)
        self.assertFalse(buffer.items)
        pressure = False
        for i in range(1, 261):
            expected.update(pair(i))
        self.assertEqual(len(buffer.items), 512)
        self.assertEqual(store.extraction.queue_counts()["pending"], 520)
        self.assertEqual(store.extraction.release_deferred(), 2)
        queued = store.extraction.pending_extractions()
        topics = {row["source_id"]: row["topic_id"] for row in queued}
        for row in queued:
            if row["role"] == "assistant":
                self.assertEqual(row["topic_id"], topics[row["reply_to"]])
        buffer = AstrBotBuffer(extraction=store.extraction, clock=time.time)
        self.assertEqual(len(buffer.items), 512)
        first = {row.source_id for row in buffer.items}
        buffer.advance_window()
        tail = [row.source_id for row in buffer.items]
        self.assertEqual(set(tail), expected - first)
        self.assertEqual(store.extraction.ready_extraction_ids(source_ids=tail), set(tail))
        buffer.advance_window()
        self.assertEqual({row.source_id for row in buffer.items}, first)
        for _ in range(3):
            if not buffer.items:
                break
            rows = list(buffer.items)
            expected.difference_update(row.source_id for row in rows)
            self.assertEqual(buffer.mark_succeeded(rows), len(rows))
        self.assertFalse(expected)
        self.assertEqual(store.extraction.queue_counts()["extracted"], 522)

    def test_full_retry_queues_preserve_old_entries_reject_new_and_recover(self):
        class Sink:
            blocked = True
            sources = []
            episodes = []

            def append_sources(self, sources):
                if self.blocked:
                    raise OSError("offline")
                self.sources.extend(sources)
                return len(sources)

            def record(self, episode):
                if self.blocked:
                    raise OSError("offline")
                self.episodes.append(episode)

        sink = Sink()
        recorder = RunRecorder(sources=sink, buffer=None, checkpoint=None, episodes=sink)

        def issue(i):
            return (
                lambda: recorder.record_user(session_id="s", text=f"user{i}", speaker_id="u", event_id=f"e{i}"),
                lambda: recorder.record_reply(session_id="s", text=f"reply{i}", speaker_id="b", run_id=f"r{i}"),
                lambda: recorder.record_delivery(session_id="s", run_id=f"r{i}", decision="reply", reason="direct"),
            )

        for i in range(256):
            for write in issue(i):
                with self.assertRaisesRegex(OSError, "offline"):
                    write()
        with self.assertRaisesRegex(OSError, "writeback_full"):
            recorder.ensure_reply_capacity()
        for write in issue(256):
            with self.assertRaisesRegex(OSError, "writeback_full"):
                write()
        self.assertEqual(recorder.retry_pending(), 0)
        sink.blocked = False
        for write in issue(0):
            write()
        self.assertEqual(recorder.retry_pending(), 3 * 255)
        recorder.ensure_reply_capacity()
        for write in issue(256):
            write()
        self.assertEqual(recorder.retry_pending(), 0)
        self.assertEqual(len({row.id for row in sink.sources}), 514)
        self.assertEqual(len(sink.sources), 514)
        self.assertEqual(len(sink.episodes), 257)


if __name__ == "__main__":
    unittest.main()
