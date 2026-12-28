"""A withdrawn background opportunity must not start an external send."""

from __future__ import annotations

import asyncio
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.runtime import (ActionExecutor, ActionLedger, ActionResult, ActionStatus, AgentRuntime,
                         InMemoryStateStore, ProactiveDecision, RunContext, RunRecorder, RuntimeInput)


class SendClaimTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.sent, self.episodes, self.actions = [], [], []
        self.store = InMemoryStateStore()
        self.context = RunContext("a", "pending", source_id="src")
        self.runtime = self.make_runtime(False)

    def make_runtime(self, enabled):
        return AgentRuntime(
            self.store, wait_seconds=5, clock=lambda: 105,
            recorder=RunRecorder(sources=None, buffer=None, checkpoint=None,
                                 episodes=SimpleNamespace(record=self.episodes.append)),
            model_gateway=SimpleNamespace(complete=self.complete),
            message_sender=SimpleNamespace(send=self.send), run_control_enabled=enabled,
        )

    async def complete(self, *_):
        return "reply"

    async def send(self, session_id, text):
        self.sent.append((session_id, text))
        return True

    def wait(self):
        return self.runtime.accept_user(RuntimeInput("a", "pending"), event_id="first", now=100)

    async def test_private_opt_out_during_generation_clears_ordinary_wait(self):
        self.wait()

        async def complete(*_):
            self.runtime.accept_user(RuntimeInput("a", "不用回复", private=True), event_id="second", now=106)
            return "obsolete"

        self.runtime.model_gateway.complete = complete
        result = await self.runtime.dispatch_deferred(self.context)
        self.assertEqual(result.error, "superseded")
        self.assertEqual((self.sent, self.episodes), ([], []))
        self.assertEqual(self.store.get("a").unread_count, 2)
        self.assertEqual(self.store.get("a").next_retry_at, 0)

    async def test_private_cancel_precedes_unavailable_or_disabled_send_gate(self):
        async def complete(*_):
            self.runtime.accept_user(RuntimeInput("a", "取消回复", private=True),
                                     event_id="cancel", now=106)
            self.runtime.accept_user(RuntimeInput("a", "new"), event_id="new", now=107)
            return "obsolete"

        def unavailable():
            raise OSError("offline")

        for gate in (unavailable, lambda: False):
            with self.subTest(gate=gate.__name__):
                self.store = InMemoryStateStore()
                self.runtime = self.make_runtime(False)
                self.wait()
                self.runtime.model_gateway.complete = complete
                result = await self.runtime.dispatch_deferred(self.context, send_enabled=gate)
                self.assertEqual(result.error, "superseded")
                state = self.store.get("a")
                self.assertEqual((state.wait_until, state.next_retry_at, state.unread_count), (112, 0, 3))
                self.assertEqual((self.sent, self.episodes), ([], []))
                self.runtime.model_gateway.complete = self.complete
                resumed = await self.runtime.dispatch_deferred(RunContext("a", "new", source_id="new"), now=112)
                self.assertTrue(resumed.delivered)
                self.assertEqual(self.sent, [("a", "reply")])
                self.sent.clear()
                self.episodes.clear()

    async def test_unfinished_turn_during_generation_prevents_old_reply(self):
        self.wait()

        async def complete(*_):
            self.runtime.accept_user(RuntimeInput("a", "先别回答，我还没说完", private=True),
                                     event_id="second", now=106)
            return "obsolete"

        self.runtime.model_gateway.complete = complete
        result = await self.runtime.dispatch_deferred(self.context)
        self.assertEqual((result.delivered, result.error), (False, "superseded"))
        self.assertEqual((self.sent, self.episodes), ([], []))
        state = self.store.get("a")
        self.assertEqual((state.wait_until, state.next_retry_at, state.unread_count), (111, 0, 2))

    async def test_unfinished_turn_at_action_boundary_stops_before_host(self):
        self.wait()

        def append(record):
            self.actions.append(record.status)
            if record.status == ActionStatus.ATTEMPTED:
                self.runtime.accept_user(RuntimeInput("a", "我再补一段", mentioned=True),
                                         event_id="second", now=106)

        async def execute(request):
            self.sent.append(request)
            return ActionResult(True)

        self.runtime.action_executor = ActionExecutor(
            SimpleNamespace(execute=execute), ActionLedger(SimpleNamespace(append=append)),
        )
        result = await self.runtime.dispatch_deferred(self.context)
        self.assertEqual(result.error, "superseded")
        self.assertEqual(self.actions, [ActionStatus.ATTEMPTED, ActionStatus.CANCELLED])
        self.assertEqual((self.sent, self.episodes), ([], []))
        self.assertEqual(self.store.get("a").wait_until, 111)

    async def test_ordinary_extension_still_acknowledges_only_original_batch(self):
        self.wait()

        async def complete(*_):
            self.runtime.accept_user(RuntimeInput("a", "今天下雨了"), event_id="second", now=106)
            return "original"

        self.runtime.model_gateway.complete = complete
        result = await self.runtime.dispatch_deferred(self.context)
        self.assertTrue(result.delivered, result.error)
        state = self.store.get("a")
        self.assertEqual((state.wait_until, state.read_through_seq, state.unread_count), (111, 1, 1))

    async def test_normal_delivery_while_waiting_for_send_consumes_old_input(self):
        self.runtime = self.make_runtime(True)
        receipt = self.wait()

        async def before_send():
            self.runtime.record_delivery(run_id="normal", session_id="a", decision="reply",
                                         reason="direct", read_through_seq=receipt.read_through_seq)

        result = await self.runtime.dispatch_deferred(self.context, before_send=before_send)
        self.assertEqual(result.error, "superseded")
        self.assertEqual(self.sent, [])
        self.assertEqual([e.run_id for e in self.episodes], ["normal"])
        self.assertEqual(self.store.get("a").unread_count, 0)

    async def test_proactive_reschedule_or_clear_preserves_new_marker(self):
        async def complete(*_):
            if delay:
                self.runtime.schedule_proactive("a", delay, now=106)
            else:
                self.runtime.clear_proactive("a")
            return "obsolete"

        self.runtime.model_gateway.complete = complete
        for delay in (0, 20):
            self.runtime.schedule_proactive("a", 0, now=105)
            result = await self.runtime.dispatch_proactive(self.context, ProactiveDecision(True, "due"))
            self.assertEqual(result.error, "superseded")
            self.assertEqual(self.store.get("a").proactive_due_at, 126 if delay else 0)
            self.assertEqual(self.store.get("a").proactive_attempts, 0)
        self.assertEqual((self.sent, self.episodes), ([], []))

    async def test_revoke_after_action_attempt_stops_before_port(self):
        self.wait()

        def append(record):
            self.actions.append(record.status)
            if record.status == ActionStatus.ATTEMPTED:
                self.runtime.clear_wait("a")

        async def execute(request):
            self.sent.append(request)
            return ActionResult(True)

        self.runtime.action_executor = ActionExecutor(
            SimpleNamespace(execute=execute), ActionLedger(SimpleNamespace(append=append)),
        )
        result = await self.runtime.dispatch_deferred(self.context)
        self.assertEqual(result.error, "superseded")
        self.assertEqual(self.actions, [ActionStatus.ATTEMPTED, ActionStatus.CANCELLED])
        self.assertEqual((self.sent, self.episodes), ([], []))

    async def test_other_lane_does_not_interfere_and_started_send_is_acknowledged(self):
        self.wait()

        async def complete(*_):
            self.runtime.clear_wait("b")
            return "current"

        async def send(*_):
            self.runtime.clear_wait("a")
            self.runtime.accept_user(RuntimeInput("a", "new"), event_id="new", now=109)
            return True

        self.runtime.model_gateway.complete = complete
        self.runtime.message_sender.send = send
        result = await self.runtime.dispatch_deferred(self.context)
        self.assertTrue(result.delivered)
        self.assertEqual(self.store.get("a").unread_count, 1)
        self.assertEqual(self.store.get("a").wait_until, 114)
        self.assertEqual(len(self.episodes), 1)

    async def test_pending_host_delivery_blocks_send_until_state_is_repaired(self):
        receipt = self.wait()
        put = self.store.put

        def unavailable(_):
            raise OSError("store unavailable")

        async def complete(*_):
            self.store.put = unavailable
            self.runtime.record_delivery(run_id="normal", session_id="a", decision="reply",
                                         reason="direct", read_through_seq=receipt.read_through_seq)
            self.store.put = put
            return "obsolete"

        self.runtime.model_gateway.complete = complete
        result = await self.runtime.dispatch_deferred(self.context)
        self.assertEqual(result.error, "writeback_pending")
        self.assertFalse(result.delivered)
        self.assertEqual(self.sent, [])
        self.runtime.retry_writebacks()
        self.assertEqual([e.run_id for e in self.episodes], ["normal"])
        self.assertEqual(self.store.get("a").unread_count, 0)

    async def test_unrelated_audit_pending_does_not_exhaust_last_attempt(self):
        self.wait()

        def busy(episode):
            raise OSError("audit busy")

        async def complete(*_):
            self.runtime.recorder.episodes.record = busy
            self.runtime.record_delivery(run_id="other", session_id="a", decision="reply",
                                         reason="direct", read_through_seq=0)
            return "blocked"

        self.runtime.model_gateway.complete = complete
        result = await self.runtime.dispatch_deferred(self.context, max_attempts=1)
        self.assertEqual((result.delivered, result.error), (False, "writeback_pending"))
        self.assertEqual(self.sent, [])
        self.runtime.recorder.episodes.record = self.episodes.append
        self.runtime.model_gateway.complete = self.complete
        self.runtime.retry_writebacks()
        result = await self.runtime.dispatch_deferred(self.context, max_attempts=1)
        self.assertTrue(result.delivered, result.error)
        self.assertEqual(self.sent, [("a", "reply")])
        self.assertEqual(self.store.get("a").unread_count, 0)

    async def test_transient_state_check_preserves_previous_failures(self):
        self.runtime = self.make_runtime(True)
        self.wait()
        state = self.store.get("a")
        state.dispatch_attempts = 2
        state.last_dispatched_source_id = "src"
        state.next_retry_at = 105
        self.store.put(state)
        original = self.store.get

        def fail_once(*_):
            self.store.get = original
            raise OSError("state busy")

        async def before_send():
            self.store.get = fail_once

        result = await self.runtime.dispatch_deferred(self.context, before_send=before_send)
        self.assertEqual(result.error, "state_unavailable")
        self.assertEqual(self.sent, [])
        state = self.store.get("a")
        self.assertEqual((state.dispatch_attempts, state.next_retry_at), (2, 105))
        self.assertTrue((await self.runtime.dispatch_deferred(self.context)).delivered)

    async def test_unavailable_state_prevents_send_without_leaking_exception_or_clearing_wait(self):
        self.wait()
        original = self.store.get

        def fail(*_):
            raise OSError("private failure")

        async def complete(*_):
            self.store.get = fail
            return "obsolete"

        self.runtime.model_gateway.complete = complete
        result = await self.runtime.dispatch_deferred(self.context)
        self.assertEqual(result.error, "state_unavailable")
        self.assertEqual((self.sent, self.episodes), ([], []))
        self.assertEqual(original("a").wait_until, 105)

    async def test_cancellation_does_not_consume_replacement_proactive_opportunity(self):
        self.runtime.schedule_proactive("a", 0, now=105)

        async def complete(*_):
            self.runtime.schedule_proactive("a", 50, now=106)
            raise asyncio.CancelledError()

        self.runtime.model_gateway.complete = complete
        with self.assertRaises(asyncio.CancelledError):
            await self.runtime.dispatch_proactive(self.context, ProactiveDecision(True, "due"))
        self.assertEqual(self.sent, [])
        self.assertEqual(self.store.get("a").proactive_attempts, 0)
        self.assertEqual(self.store.get("a").proactive_due_at, 156)
