"""Multipart messages must not revive an earlier deferred reply."""

from __future__ import annotations

import asyncio
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.runtime import (ActionExecutor, ActionLedger, ActionResult, ActionStatus, AgentRuntime,
                         InMemoryStateStore, RunContext, RunRecorder, RuntimeInput)


class MultipartTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.sent, self.episodes, self.actions = [], [], []
        self.store = InMemoryStateStore()
        self.context = RunContext("a", "pending", source_id="src")
        self.runtime = AgentRuntime(
            self.store, wait_seconds=5, clock=lambda: 105,
            recorder=RunRecorder(sources=None, buffer=None, checkpoint=None,
                                 episodes=SimpleNamespace(record=self.episodes.append)),
            model_gateway=SimpleNamespace(complete=self.complete),
            message_sender=SimpleNamespace(send=self.send), run_control_enabled=False,
        )

    async def complete(self, *_):
        return "reply"

    async def send(self, session_id, text):
        self.sent.append((session_id, text))
        return True

    def wait(self):
        return self.runtime.accept_user(RuntimeInput("a", "pending"), event_id="first", now=100)

    async def test_interrupted_model_timeout_does_not_fail_the_replacement(self):
        self.wait()

        async def complete(*_):
            self.runtime.observe(RuntimeInput("a", "等我说完"), now=106)
            self.runtime.observe(RuntimeInput("a", "第二段"), now=107)
            raise asyncio.TimeoutError()

        self.runtime.model_gateway.complete = complete
        result = await self.runtime.dispatch_deferred(self.context)
        self.assertEqual(result.error, "superseded")
        self.assertEqual((self.episodes, self.sent), ([], []))
        state = self.store.get("a")
        self.assertEqual((state.wait_until, state.next_retry_at, state.unread_count), (112, 0, 3))
        self.runtime.model_gateway.complete = self.complete
        current = RunContext("a", "第二段", source_id="next")
        self.assertTrue((await self.runtime.dispatch_deferred(current, now=112)).delivered)
        self.assertEqual(self.sent, [("a", "reply")])

    async def test_cancel_interrupted_generation_propagates_without_failure_audit(self):
        self.wait()
        started = asyncio.Event()

        async def complete(*_):
            started.set()
            await asyncio.Event().wait()

        self.runtime.model_gateway.complete = complete
        old = asyncio.create_task(self.runtime.dispatch_deferred(self.context))
        await asyncio.wait_for(started.wait(), 1)
        self.runtime.clear_wait("a", now=106)
        old.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await old
        self.assertEqual((self.episodes, self.sent), ([], []))
        state = self.store.get("a")
        self.assertEqual((state.wait_until, state.next_retry_at, state.unread_count), (0, 0, 1))

    async def test_interruption_during_send_keeps_real_timeout(self):
        self.wait()

        async def send(*_):
            self.runtime.observe(RuntimeInput("a", "等我说完"), now=106)
            raise asyncio.TimeoutError()

        self.runtime.message_sender.send = send
        result = await self.runtime.dispatch_deferred(self.context)
        self.assertEqual(result.error, asyncio.TimeoutError.__name__)
        self.assertEqual(len(self.episodes), 1)
        state = self.store.get("a")
        self.assertEqual((state.wait_until, state.next_retry_at, state.unread_count), (111, 0, 2))

    async def test_following_segment_cannot_revive_interrupted_reply(self):
        self.wait()

        async def complete(*_):
            self.runtime.accept_user(RuntimeInput("a", "等我发完"), event_id="second", now=106)
            self.runtime.accept_user(RuntimeInput("a", "这是第二段"), event_id="third", now=107)
            return "obsolete"

        self.runtime.model_gateway.complete = complete
        result = await self.runtime.dispatch_deferred(self.context)
        self.assertEqual((result.delivered, result.error), (False, "superseded"))
        self.assertEqual((self.sent, self.episodes), ([], []))
        state = self.store.get("a")
        self.assertEqual((state.wait_until, state.unread_count), (112, 3))
        self.runtime.model_gateway.complete = self.complete
        current = RunContext("a", "这是第二段", source_id="third")
        self.assertTrue((await self.runtime.dispatch_deferred(current, now=112)).delivered)
        self.assertEqual(self.sent, [("a", "reply")])

    async def test_private_opt_out_then_new_wait_cannot_restore_old_reply(self):
        self.wait()

        async def complete(*_):
            self.runtime.accept_user(RuntimeInput("a", "不用回复", private=True), event_id="stop", now=106)
            self.runtime.accept_user(RuntimeInput("a", "另一个话题"), event_id="next", now=107)
            return "obsolete"

        self.runtime.model_gateway.complete = complete
        result = await self.runtime.dispatch_deferred(self.context)
        self.assertEqual(result.error, "superseded")
        self.assertEqual(self.sent, [])
        self.assertEqual(self.store.get("a").wait_until, 112)

    async def test_multipart_input_between_attempt_and_host_prevents_send(self):
        self.wait()

        def append(record):
            self.actions.append(record.status)
            if record.status == ActionStatus.ATTEMPTED:
                self.runtime.observe(RuntimeInput("a", "先别回答"), now=106)
                self.runtime.observe(RuntimeInput("a", "还有这段"), now=107)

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

    async def test_unrelated_or_stale_interruption_does_not_cancel_current_send(self):
        self.runtime.accept_user(RuntimeInput("a", "pending", event_time=100), event_id="first", now=100)

        async def complete(*_):
            self.runtime.observe(RuntimeInput("b", "先别回答"), now=106)
            self.runtime.observe(RuntimeInput("a", "等我说完", event_time=99), now=106)
            self.runtime.observe(RuntimeInput("a", "不用回复", private=False), now=107)
            return "current"

        self.runtime.model_gateway.complete = complete
        self.assertTrue((await self.runtime.dispatch_deferred(self.context)).delivered)
        self.assertEqual(self.sent, [("a", "current")])

    async def test_explicit_clear_then_fresh_wait_does_not_rearm_claim(self):
        self.wait()

        async def complete(*_):
            self.runtime.clear_wait("a", now=106)
            self.runtime.observe(RuntimeInput("a", "另一个话题"), now=107)
            return "obsolete"

        self.runtime.model_gateway.complete = complete
        result = await self.runtime.dispatch_deferred(self.context)
        self.assertEqual(result.error, "superseded")
        self.assertEqual(self.sent, [])
        self.assertEqual(self.store.get("a").wait_until, 112)

    async def test_clear_at_guarded_send_boundary_survives_rearming(self):
        self.runtime = AgentRuntime(
            self.store, wait_seconds=5, clock=lambda: 105, recorder=self.runtime.recorder,
            model_gateway=self.runtime.model_gateway, message_sender=self.runtime.message_sender,
            run_control_enabled=True,
        )
        self.wait()

        async def before_send():
            self.runtime.clear_wait("a", now=106)
            self.runtime.observe(RuntimeInput("a", "新的话题"), now=107)

        result = await self.runtime.dispatch_deferred(self.context, before_send=before_send)
        self.assertEqual(result.error, "superseded")
        self.assertEqual(self.sent, [])
        self.assertEqual(self.store.get("a").wait_until, 112)

    async def test_interruption_after_send_started_keeps_actual_acknowledgement(self):
        self.wait()

        async def send(*args):
            self.runtime.observe(RuntimeInput("a", "等我发完"), now=106)
            self.runtime.observe(RuntimeInput("a", "这是第二段"), now=107)
            return True

        self.runtime.message_sender.send = send
        result = await self.runtime.dispatch_deferred(self.context)
        self.assertTrue(result.delivered, result.error)
        state = self.store.get("a")
        self.assertEqual((state.read_through_seq, state.unread_count, state.wait_until), (1, 2, 112))

    async def test_new_batch_can_finish_while_interrupted_model_is_still_running(self):
        self.wait()
        started, release = asyncio.Event(), asyncio.Event()

        async def complete(*_):
            if not started.is_set():
                started.set()
                await release.wait()
                return "obsolete"
            return "fresh"

        self.runtime.model_gateway.complete = complete
        old = asyncio.create_task(self.runtime.dispatch_deferred(self.context))
        try:
            await asyncio.wait_for(started.wait(), 1)
            self.runtime.observe(RuntimeInput("a", "等我发完"), now=106)
            self.runtime.observe(RuntimeInput("a", "这是第二段"), now=107)
            current = RunContext("a", "这是第二段", source_id="third")
            result = await self.runtime.dispatch_deferred(current, now=112)
            self.assertTrue(result.delivered, result.error)
        finally:
            release.set()
            previous = await asyncio.wait_for(old, 1)
        self.assertEqual(previous.error, "superseded")
        self.assertEqual(self.sent, [("a", "fresh")])
