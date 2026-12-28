"""Confirmed delivery retries only writes, never model calls or sending."""

from __future__ import annotations

import asyncio
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from contextlib import contextmanager

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.runtime import (
    AgentRuntime, DefaultProactivePolicy, EpisodeRecord, EpisodeRecorder, InMemoryStateStore,
    JsonStateStore, JsonlEpisodeStore, ProactiveDecision, RepoEpisodeStore,
    RunContext, RunRecorder, RuntimeInput, RuntimeWorker, Scheduler, SessionState,
)
from store import open_store


class WritebackTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.now = 100.0
        self.calls = self.sends = 0
        self.sources, self.projections, self.episodes = [], [], []
        self.failure_stage = ""
        self.store = InMemoryStateStore()
        self.runtime = AgentRuntime(
            self.store, wait_seconds=5, clock=lambda: self.now,
            model_gateway=SimpleNamespace(complete=self.complete),
            message_sender=SimpleNamespace(send=self.send),
            recorder=RunRecorder(
                sources=SimpleNamespace(append_sources=self.append_sources),
                buffer=SimpleNamespace(add=self.project), checkpoint=None,
                episodes=SimpleNamespace(record=self.audit),
            ),
        )
        self.receipt = self.runtime.accept_user(RuntimeInput("s1", "old", event_time=100), event_id="u1")
        self.now = 105
        self.context = RunContext("s1", "old", source_id="u1", run_id="run-1")

    async def complete(self, *args):
        self.calls += 1
        return "reply"

    async def send(self, *args):
        self.sends += 1
        return True

    def append_sources(self, sources):
        if self.failure_stage == "source" and sources[0].role == "assistant":
            raise OSError("private source error")
        self.sources.extend(sources)
        return len(sources)

    def project(self, *args, **kwargs):
        if self.failure_stage == "projection" and kwargs.get("role") == "assistant":
            raise OSError("private projection error")
        self.projections.append(args)

    def audit(self, episode):
        if self.failure_stage == "audit":
            raise OSError("private audit error")
        self.episodes.append(episode)

    def worker(self, enabled=False):
        return RuntimeWorker(
            runtime=self.runtime, scheduler=Scheduler(self.store),
            enabled=lambda: enabled, session_ids=lambda limit: ["s1"],
            run_context=lambda sid, now: self.context, interval_seconds=lambda: 1,
            max_attempts=lambda: 3, base_seconds=lambda: 2, clock=lambda: self.now,
        )

    def record_normal(self, run_id):
        self.runtime.record_delivery(
            run_id=run_id, session_id="s1", decision="reply", reason="direct",
            assistant_source_id=f"source-{run_id}", response_chars=17,
        )

    async def test_pressure_blocks_before_model_and_again_before_send(self):
        recorder = self.runtime.recorder
        with patch.object(recorder, "ensure_reply_capacity", side_effect=OSError("full")):
            result = await self.runtime.dispatch_deferred(self.context)
            self.assertEqual(result.error, "writeback_pending")
            self.assertEqual((self.calls, self.sends), (0, 0))
        with patch.object(recorder, "ensure_reply_capacity", side_effect=[None, OSError("full")]):
            result = await self.runtime.dispatch_deferred(self.context)
            self.assertEqual(result.error, "writeback_pending")
            self.assertEqual((self.calls, self.sends), (1, 0))
        self.assertTrue((await self.runtime.dispatch_deferred(self.context)).delivered)
        self.assertEqual(self.sends, 1)

    async def test_delivery_pressure_preserves_already_confirmed_work(self):
        with patch.object(self.store, "put", side_effect=OSError("busy")):
            for i in range(256):
                self.runtime.record_delivery(session_id=str(i), run_id=str(i), decision="reply", reason="direct")
            with self.assertRaisesRegex(OSError, "writeback_full"):
                self.record_normal("new")
            blocked = await self.runtime.dispatch_deferred(self.context)
            self.assertEqual(blocked.error, "writeback_pending")
            self.assertEqual((self.calls, self.sends), (0, 0))
        self.assertEqual(self.runtime.retry_writebacks(), 256)
        self.assertTrue(self.runtime.delivery_completed("0", "0"))
        self.assertTrue((await self.runtime.dispatch_deferred(self.context)).delivered)
        self.assertEqual(self.sends, 1)

    async def test_other_delivery_cannot_confirm_blocked_background_runs(self):
        self.failure_stage = "audit"
        self.record_normal("older")
        for result in (
            await self.runtime.dispatch_deferred(self.context),
            await self.runtime.dispatch_proactive(self.context, ProactiveDecision(True, "due")),
        ):
            self.assertFalse(result.delivered)
            self.assertEqual((result.run_id, result.error), ("run-1", "writeback_pending"))
            self.assertEqual((result.assistant_source_id, result.response_chars), ("", 0))
        self.assertEqual((self.calls, self.sends), (0, 0))

    async def test_late_confirmation_retains_original_result_and_leaves_new_wait_due(self):
        first = await self.runtime.dispatch_deferred(self.context)
        self.assertTrue(first.delivered)
        for index in range(1024):
            self.record_normal(f"intervening-{index}")
        self.runtime.accept_user(RuntimeInput("s1", "later"), event_id="u2", now=110)
        self.now = 120
        revision = self.store.get("s1").revision
        self.record_normal(self.context.run_id)
        self.assertEqual(await self.runtime.dispatch_deferred(self.context), first)
        state = self.store.get("s1")
        self.assertEqual((state.revision, state.wait_until, state.unread_count), (revision, 115, 1))
        self.assertEqual((self.calls, self.sends, len(self.episodes)), (1, 1, 1025))

    async def test_same_run_id_across_sessions_keeps_separate_delivery_results(self):
        for session, length in (("s1", 11), ("s2", 23)):
            self.runtime.record_delivery(run_id="shared", session_id=session, decision="reply",
                                         reason="direct", assistant_source_id=session, response_chars=length)
        for session, length in (("s1", 11), ("s2", 23)):
            result = await self.runtime.dispatch_deferred(RunContext(session, "late", run_id="shared"))
            self.assertEqual((result.session_id, result.assistant_source_id, result.response_chars),
                             (session, session, length))
        self.assertEqual((self.calls, self.sends), (0, 0))

    async def test_shared_run_records_both_sessions_even_when_one_write_is_pending(self):
        for phase in ("", "source", "projection", "audit"):
            with self.subTest(phase=phase):
                self.setUp()
                self.runtime.accept_user(RuntimeInput("s2", "new", event_time=105), event_id="u2")
                self.now = 110
                self.failure_stage = phase
                first = await self.runtime.dispatch_deferred(self.context)
                self.failure_stage = ""
                second = await self.runtime.dispatch_deferred(RunContext(
                    "s2", "new", source_id="u2", run_id=self.context.run_id))
                self.assertTrue(first.delivered and second.delivered)
                self.runtime.retry_writebacks()
                replies = {s.session_id: s.id for s in self.sources if s.role == "assistant"}
                self.assertEqual(set(replies), {"s1", "s2"})
                self.assertNotEqual(replies["s1"], replies["s2"])
                self.assertEqual(second.assistant_source_id, replies["s2"])
                self.assertCountEqual([(e.session_id, e.assistant_source_id) for e in self.episodes],
                                      list(replies.items()))
                self.assertCountEqual([row[3] for row in self.projections if row[1] == "reply"],
                                      list(replies.values()))
                self.assertEqual((self.calls, self.sends), (2, 2))

    async def test_retry_selects_own_receipt_before_and_after_repair(self):
        self.failure_stage = "audit"
        self.record_normal("older")
        self.record_normal("run-1")
        for failure, error in (("audit", "writeback_pending"), ("", "")):
            self.failure_stage = failure
            result = await self.runtime.dispatch_deferred(self.context)
            self.assertTrue(result.delivered)
            self.assertEqual((result.run_id, result.assistant_source_id), ("run-1", "source-run-1"))
            self.assertEqual(result.error, error)
        self.assertEqual((self.calls, self.sends, len(self.episodes)), (0, 0, 2))

    async def test_overlapping_normal_receipt_cannot_taint_success_or_replay(self):
        def audit(episode):
            if episode.run_id == "other":
                raise OSError("busy")
            self.audit(episode)

        async def send(*args):
            self.record_normal("other")
            return await self.send(*args)

        self.runtime.message_sender.send = send
        with patch.object(self.runtime.recorder.episodes, "record", side_effect=audit):
            result = await self.runtime.dispatch_deferred(self.context)
            self.assertTrue(result.delivered)
            self.assertEqual(result.error, "")
            self.assertEqual(await self.runtime.dispatch_deferred(self.context), result)
        self.runtime.retry_writebacks()
        self.assertCountEqual([e.run_id for e in self.episodes], ["run-1", "other"])
        self.assertEqual(self.runtime.retry_writebacks(), 0)
        self.assertEqual((self.calls, self.sends), (1, 1))

    async def test_pending_audit_never_reopens_completed_reply_after_rotation(self):
        for mode in ("deferred", "proactive"):
            with self.subTest(mode=mode):
                self.setUp()
                self.failure_stage = "audit"
                if mode == "deferred":
                    result = await self.runtime.dispatch_deferred(self.context)
                else:
                    self.runtime.schedule_proactive("s1", 0, now=self.now)
                    result = await self.runtime.dispatch_proactive(self.context, ProactiveDecision(True, "due"))
                self.assertEqual(result.error, "writeback_pending")
                saved_id = self.sources[-1].id
                # Exercise the production quota. A long synthetic ID speeds up rotation.
                recorder = self.runtime.recorder
                turn = "x" * 100000
                for i in range(1300):
                    recorder.record_reply(run_id=f"other-{i}", session_id="other", text=str(i),
                                          speaker_id="bot", turn_id=turn)
                self.assertIsNone(recorder.prepared_reply(self.context.run_id, session_id="s1"))
                self.failure_stage = "source"
                self.runtime.retry_writebacks()
                self.assertTrue(self.runtime.delivery_completed("s1", self.context.run_id))
                self.assertEqual(self.runtime.retry_writebacks(), 0)
                self.assertEqual([e.assistant_source_id for e in self.episodes], [saved_id])
                self.assertEqual((self.calls, self.sends), (1, 1))
                self.assertEqual(sum(s.id == saved_id for s in self.sources), 1)
                self.assertEqual(sum(row[3] == saved_id for row in self.projections), 1)

    async def test_each_write_stage_can_fail_without_resending(self):
        for phase in ("source", "projection", "audit"):
            with self.subTest(phase=phase):
                self.setUp()
                self.failure_stage = phase
                result = await self.runtime.dispatch_deferred(self.context)
                self.assertTrue(result.delivered)
                self.assertEqual(result.error, "writeback_pending")
                repeated = await self.runtime.dispatch_deferred(self.context)
                self.assertTrue(repeated.delivered)
                self.assertEqual((self.calls, self.sends), (1, 1))
                self.failure_stage = ""
                self.runtime.retry_writebacks()
                again = await self.runtime.dispatch_deferred(self.context)
                self.assertTrue(again.delivered)
                self.assertEqual(again.error, "")
                self.assertEqual((self.calls, self.sends), (1, 1))
                self.assertEqual(len([s for s in self.sources if s.role == "assistant"]), 1)
                self.assertEqual(len(self.projections), 2)
                self.assertEqual(len(self.episodes), 1)
                self.assertEqual(self.store.get("s1").unread_count, 0)

    async def test_state_failure_after_send_preserves_new_messages_on_retry(self):
        original = self.store.put
        async def send(*args):
            self.sends += 1
            self.store.put = lambda state: (_ for _ in ()).throw(OSError("state busy"))
            return True
        self.runtime.message_sender.send = send
        result = await self.runtime.dispatch_deferred(self.context)
        self.assertTrue(result.delivered)
        self.assertEqual(result.error, "writeback_pending")
        self.assertEqual(self.store.get("s1").read_through_seq, 0)
        self.store.put = original
        self.now = 110
        newer = self.runtime.accept_user(RuntimeInput("s1", "new", event_time=110), event_id="u2")
        self.runtime.retry_writebacks()
        state = self.store.get("s1")
        self.assertEqual(state.read_through_seq, self.receipt.read_through_seq)
        self.assertEqual(state.last_unread_seq, newer.read_through_seq)
        self.assertEqual(state.unread_count, 1)
        self.assertEqual(state.wait_until, 115)
        self.assertEqual((self.calls, self.sends), (1, 1))

    async def test_disabled_worker_retries_only_writes(self):
        self.failure_stage = "audit"
        await self.runtime.dispatch_deferred(self.context)
        self.failure_stage = ""
        self.assertEqual(await self.worker().tick(), 0)
        self.assertEqual(len(self.episodes), 1)
        self.assertEqual((self.calls, self.sends), (1, 1))

    async def test_worker_stop_retries_pending_writes(self):
        self.failure_stage = "source"
        await self.runtime.dispatch_deferred(self.context)
        worker = self.worker()
        task = asyncio.create_task(worker.run_forever())
        await asyncio.sleep(0)
        self.failure_stage = ""
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        self.assertEqual(len(self.episodes), 1)
        self.assertEqual((self.calls, self.sends), (1, 1))

    async def test_sender_false_is_not_confirmed_delivery(self):
        async def send(*args):
            self.sends += 1
            return False
        self.runtime.message_sender.send = send
        result = await self.runtime.dispatch_deferred(self.context)
        self.assertFalse(result.delivered)
        self.assertEqual(result.error, "RuntimeError")
        self.assertGreater(self.store.get("s1").next_retry_at, self.now)
        self.assertEqual(len([s for s in self.sources if s.role == "assistant"]), 0)

    def test_duplicate_confirmation_repairs_first_cursor_without_a_working_clock(self):
        with patch.object(self.store, "put", side_effect=OSError("busy")):
            self.runtime.record_delivery(
                run_id="normal", session_id="s1", decision="reply", reason="direct",
                read_through_seq=self.receipt.read_through_seq, now=106,
            )
        self.assertEqual(self.episodes, [])
        self.now = 110
        newer = self.runtime.accept_user(RuntimeInput("s1", "new", event_time=110), event_id="u2")
        with patch.object(self.runtime, "clock", side_effect=OSError("clock offline")):
            self.runtime.record_delivery(
                run_id="normal", session_id="s1", decision="reply", reason="replayed",
                read_through_seq=newer.read_through_seq,
            )
        state = self.store.get("s1")
        self.assertEqual((state.last_spoke_at, state.read_through_seq, state.unread_count), (106, 1, 1))
        self.assertEqual(state.wait_until, 115)
        self.assertEqual([e.at for e in self.episodes], ["1970-01-01T00:01:46+00:00"])
        self.assertEqual((self.calls, self.sends), (0, 0))

    def test_completed_confirmation_replay_ignores_clock_outage(self):
        self.record_normal("normal")
        revision = self.store.get("s1").revision
        with patch.object(self.runtime, "clock", side_effect=OSError("clock offline")):
            self.record_normal("normal")
        self.assertEqual(self.store.get("s1").revision, revision)
        self.assertEqual(len(self.episodes), 1)

    async def test_normal_delivery_audit_failure_still_acknowledges_and_retries(self):
        self.failure_stage = "audit"
        self.runtime.record_delivery(
            run_id="normal", session_id="s1", decision="reply", reason="direct",
            read_through_seq=self.receipt.read_through_seq, now=106,
        )
        self.assertEqual(self.store.get("s1").unread_count, 0)
        self.now = 110
        self.runtime.accept_user(RuntimeInput("s1", "new", event_time=110), event_id="u2")
        self.failure_stage = ""
        self.runtime.retry_writebacks()
        self.assertEqual(self.store.get("s1").unread_count, 1)
        self.assertEqual(len(self.episodes), 1)
        self.assertTrue(self.episodes[0].delivered)
        self.assertEqual((self.calls, self.sends), (0, 0))

    async def test_normal_source_failure_still_binds_delivery_and_later_audit(self):
        self.failure_stage = "source"
        reply = self.runtime.record_reply(
            run_id="normal", session_id="s1", text="reply", speaker_id="bot", turn_id="t1",
        )
        self.assertTrue(reply.assistant_source_id)
        self.runtime.record_delivery(
            run_id="normal", session_id="s1", decision="reply", reason="direct",
            assistant_source_id=reply.assistant_source_id,
            read_through_seq=self.receipt.read_through_seq, now=106,
        )
        self.assertEqual(self.store.get("s1").unread_count, 0)
        self.assertEqual(self.episodes, [])
        self.failure_stage = ""
        self.runtime.retry_writebacks()
        self.assertEqual(len(self.episodes), 1)
        self.assertEqual(self.episodes[0].assistant_source_id, reply.assistant_source_id)
        self.assertEqual(self.sources[-1].id, reply.assistant_source_id)

    async def test_slow_proactive_delivery_keeps_full_cooldown_after_writeback(self):
        self.runtime.schedule_proactive("s1", 0, now=105)

        async def slow_send(*args):
            self.now = 225
            return await self.send(*args)

        self.runtime.message_sender.send = slow_send
        with patch.object(self.store, "put", side_effect=OSError("busy")):
            result = await self.runtime.dispatch_proactive(self.context, ProactiveDecision(True, "due"))
        self.assertTrue(result.delivered)
        self.assertEqual(result.error, "writeback_pending")
        self.now = 235
        self.assertEqual(self.runtime.retry_writebacks(), 1)
        self.runtime.schedule_proactive("s1", 0, now=self.now)
        policy = DefaultProactivePolicy(enabled=True, cooldown_seconds=60)
        state = self.store.get("s1")
        self.assertFalse(policy.evaluate(state, now=284).should_speak)
        self.assertTrue(policy.evaluate(state, now=285).should_speak)
        self.assertEqual(self.episodes[0].at, "1970-01-01T00:03:45+00:00")
        self.assertEqual((self.calls, self.sends), (1, 1))

    async def test_model_timeout_survives_pending_error_audit(self):
        async def timeout(*args):
            self.now = 125
            raise asyncio.TimeoutError("private input")

        self.runtime.model_gateway.complete = timeout
        self.failure_stage = "audit"
        result = await self.runtime.dispatch_deferred(self.context)
        self.assertEqual(result.error, "TimeoutError")
        self.assertFalse(result.delivered)
        self.assertEqual(self.store.get("s1").next_retry_at, 127)
        self.failure_stage = ""
        self.assertEqual(self.runtime.retry_writebacks(), 1)
        self.assertEqual(self.runtime.retry_writebacks(), 0)
        self.assertEqual([e.error for e in self.episodes], ["TimeoutError"])
        self.assertEqual(self.sends, 0)

    async def test_proactive_send_failure_survives_pending_error_audit(self):
        async def fail(*args):
            self.sends += 1
            raise ConnectionError("private endpoint")

        self.runtime.message_sender.send = fail
        self.runtime.schedule_proactive("s1", 0, now=105)
        self.failure_stage = "audit"
        result = await self.runtime.dispatch_proactive(self.context, ProactiveDecision(True, "due"))
        self.assertEqual(result.error, "ConnectionError")
        self.assertFalse(result.delivered)
        self.failure_stage = ""
        self.assertEqual(self.runtime.retry_writebacks(), 1)
        self.assertEqual(self.store.get("s1").proactive_attempts, 1)
        self.assertEqual([e.error for e in self.episodes], ["ConnectionError"])
        self.assertEqual(self.sends, 1)

    async def test_proactive_retry_delay_starts_at_timeout_or_cancellation(self):
        for phase in ("model", "send", "cancel"):
            with self.subTest(phase=phase):
                self.setUp()
                self.runtime.schedule_proactive("s1", 0, now=105)

                async def interrupt(*args):
                    self.now = 225
                    if phase == "cancel":
                        raise asyncio.CancelledError()
                    raise asyncio.TimeoutError()

                if phase == "model":
                    self.runtime.model_gateway.complete = interrupt
                else:
                    self.runtime.message_sender.send = interrupt
                task = self.runtime.dispatch_proactive(self.context, ProactiveDecision(True, "due"))
                if phase == "cancel":
                    with self.assertRaises(asyncio.CancelledError):
                        await task
                else:
                    self.assertFalse((await task).delivered)
                state = self.store.get("s1")
                policy = DefaultProactivePolicy(enabled=True, cooldown_seconds=0, retry_seconds=30)
                self.assertEqual(policy.evaluate(state, now=254).reason, "retry_wait")
                self.assertTrue(policy.evaluate(state, now=255).should_speak)
                self.assertEqual(self.episodes[0].at, "1970-01-01T00:03:45+00:00")
                self.assertEqual(state.proactive_attempts, 1)

    async def test_bad_completion_clock_cannot_lose_confirmed_delivery(self):
        for value in (90, float("inf"), OSError("clock unavailable")):
            with self.subTest(value=value):
                self.setUp()
                self.runtime.schedule_proactive("s1", 0, now=105)

                def clock():
                    if isinstance(value, Exception):
                        raise value
                    return value

                self.runtime.clock = clock
                result = await self.runtime.dispatch_proactive(
                    self.context, ProactiveDecision(True, "due"), now=105,
                )
                self.assertTrue(result.delivered)
                self.assertEqual(result.error, "")
                self.assertEqual(self.store.get("s1").last_proactive_at, 105)
                self.assertEqual(len(self.episodes), 1)

    async def test_deferred_timeout_survives_unavailable_completion_clock(self):
        async def timeout(*args):
            raise asyncio.TimeoutError()

        def unavailable():
            raise OSError("clock unavailable")

        self.runtime.clock = unavailable
        self.runtime.model_gateway.complete = timeout
        result = await self.runtime.dispatch_deferred(self.context, now=105)
        self.assertEqual(result.error, asyncio.TimeoutError.__name__)
        self.assertEqual(self.store.get("s1").next_retry_at, 107)

    async def test_proactive_writeback_failure_keeps_new_schedule(self):
        self.runtime.schedule_proactive("s1", 0, now=105)
        async def send(*args):
            self.sends += 1
            self.now = 110
            self.runtime.accept_user(RuntimeInput("s1", "new", event_time=110), event_id="u2")
            self.runtime.schedule_proactive("s1", 20, now=110)
            return True
        self.runtime.message_sender.send = send
        self.failure_stage = "audit"
        result = await self.runtime.dispatch_proactive(
            self.context, ProactiveDecision(True, "due"),
        )
        self.assertTrue(result.delivered)
        self.assertEqual(result.error, "writeback_pending")
        self.failure_stage = ""
        self.runtime.retry_writebacks()
        self.assertEqual(self.store.get("s1").proactive_due_at, 130)
        self.assertEqual((self.calls, self.sends), (1, 1))

    async def test_trace_failure_does_not_hide_delivery_or_retry(self):
        self.runtime.trace = SimpleNamespace(record=lambda *a, **k: (_ for _ in ()).throw(OSError()))
        result = await self.runtime.dispatch_deferred(self.context)
        self.assertTrue(result.delivered)
        self.assertEqual(result.error, "")

    async def test_proactive_cancel_propagates_when_state_write_fails(self):
        async def cancel(*args):
            self.store.put = lambda state: (_ for _ in ()).throw(OSError("state busy"))
            raise asyncio.CancelledError()
        self.runtime.model_gateway.complete = cancel
        with self.assertRaises(asyncio.CancelledError):
            await self.runtime.dispatch_proactive(self.context, ProactiveDecision(True, "due"))
        self.assertEqual(self.sends, 0)


class StorageFailureTest(unittest.TestCase):
    def test_json_replace_failure_preserves_disk_and_loaded_state(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "state.json"
            store = JsonStateStore(str(path))
            store.put(SessionState("s1", unread_count=1))
            before = path.read_bytes()
            with patch("app.runtime.state.os.replace", side_effect=OSError("busy")):
                with self.assertRaises(OSError):
                    store.put(SessionState("s1", unread_count=9))
            self.assertEqual(path.read_bytes(), before)
            self.assertEqual(store.get("s1").unread_count, 1)
            self.assertEqual(JsonStateStore(str(path)).get("s1").unread_count, 1)
            store.put(SessionState("s1", unread_count=9))
            self.assertEqual(store.last_error, "")

    def test_episode_retry_after_write_then_exception_uses_same_id(self):
        db = open_store(":memory:")
        self.addCleanup(db.close)
        original = db.runtime_episodes.append
        def append(payload):
            original(payload)
            raise OSError("acknowledgment lost")
        episode = EpisodeRecord("s1", "t", "reply", "direct", "reply", True, run_id="r1")
        sink = RepoEpisodeStore(db.runtime_episodes)
        with patch.object(db.runtime_episodes, "append", side_effect=append):
            with self.assertRaises(OSError):
                sink.append(episode)
        sink.append(episode)
        self.assertEqual(len(db.runtime_episodes.list("s1")), 1)
        self.assertEqual(sink.last_error, "")

    def test_jsonl_failures_are_observable(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "not-a-directory"
            path.write_text("file", encoding="utf-8")
            sink = JsonlEpisodeStore(str(path / "runs.jsonl"))
            with self.assertRaises(OSError):
                sink.append(EpisodeRecord("s1", "t", "x", "y", "reply", True))
            self.assertTrue(sink.last_error)

    def test_jsonl_uncertain_append_and_new_instance_keep_one_run(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "runs.jsonl"
            sink = JsonlEpisodeStore(str(path))
            episode = EpisodeRecord("s1", "t", "reply", "direct", "reply", True, run_id="r1")
            original = Path.open
            @contextmanager
            def uncertain(file, *args, **kwargs):
                with original(file, *args, **kwargs) as handle:
                    yield handle
                if args and args[0] == "a":
                    raise OSError("ack lost after append")
            with patch.object(Path, "open", uncertain):
                with self.assertRaises(OSError):
                    sink.append(episode)
            sink.append(episode)
            JsonlEpisodeStore(str(path)).append(episode)
            self.assertEqual(len(path.read_text(encoding="utf-8").splitlines()), 1)
            self.assertEqual(sink.last_error, "")


if __name__ == "__main__":
    unittest.main()
