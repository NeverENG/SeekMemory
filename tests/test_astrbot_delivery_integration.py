"""Production hook and runtime with a fake SDK event and host diagnostics."""

from __future__ import annotations

from importlib import import_module
from pathlib import Path
from types import SimpleNamespace
import sys
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT.parent))
with patch.dict(sys.modules, {
    "astrbot.api": SimpleNamespace(logger=None),
    "astrbot.api.event": SimpleNamespace(AstrMessageEvent=object, filter=None),
}):
    Hooks = import_module(f"{ROOT.name}.adapters.astrbot.hooks").AstrBotHooks
    runtime = import_module(f"{ROOT.name}.app.runtime")


class Event:
    unified_msg_origin = "session"

    def __init__(self, key: str):
        self.message_id = key
        self.message_str = "hello"
        self.extras = {}

    def get_sender_id(self):
        return "speaker"

    def get_self_id(self):
        return "bot"

    def get_extra(self, key, default=None):
        return self.extras.get(key, default)

    def set_extra(self, key, value):
        self.extras[key] = value

    def is_private_chat(self):
        return True


class AstrBotDeliveryTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.rows = []
        self.state = runtime.InMemoryStateStore()
        self.traces = []
        self.tracer = SimpleNamespace(
            run_id=lambda event: event.run,
            response=lambda *_: None,
            delivered=lambda event: self.traces.append(event.run),
        )
        recorder = runtime.RunRecorder(
            sources=None, buffer=None, checkpoint=None, episodes=SimpleNamespace(record=self.rows.append),
        )
        agent = runtime.AgentRuntime(self.state, recorder=recorder, clock=lambda: 15.0)
        self.hooks = Hooks(SimpleNamespace(
            ready=True, store=object(), clock=lambda: 15.0, _last_runtime_prune_at=0,
            services=SimpleNamespace(runtime=agent, access_service=SimpleNamespace(may_observe=lambda *_: True)),
            buffer=SimpleNamespace(save_error=""), _admit_deferred=lambda: False, run_tracer=self.tracer,
            _c=lambda _key, default: default,
        ))

    async def capture(self, key: str):
        event = Event(key)
        event.run = key
        await self.hooks.buffer_message(event)
        await self.hooks.capture_reply(event, SimpleNamespace(completion_text="reply"))
        return event

    def track_actions(self):
        self.tracer.done = Mock()
        self.tracer.response = Mock()
        self.hooks._bindings.trace = Mock()
        self.hooks._bindings.action_executor = Mock()
        return self.hooks._bindings.action_executor

    async def guarded_reply(self, *, enabled=True):
        self.hooks.host._c = lambda key, default: enabled if key == "runtime_gate_enabled" else default
        event = Event("one")
        event.unified_msg_origin = "bot:FriendMessage:speaker"
        event.run = "one"
        event.stop_event = Mock()
        event.result = SimpleNamespace(
            chain=["reply"], is_llm_result=lambda: True, get_plain_text=lambda: "reply",
        )
        event.get_result = lambda: event.result
        await self.hooks.buffer_message(event)
        await self.hooks.capture_reply(event, SimpleNamespace(completion_text="reply"))
        newer = Event("two")
        newer.unified_msg_origin = event.unified_msg_origin
        await self.hooks.buffer_message(newer)
        return event

    async def test_disabled_guard_preserves_legacy_capture(self):
        event = await self.guarded_reply(enabled=False)
        self.assertTrue(event.get_extra("_seekmemory_assistant_source_id"))
        await self.hooks.guard_reply(event)
        event.stop_event.assert_not_called()

    async def test_pending_result_invalidated_once_without_marking_read(self):
        actions = self.track_actions()
        event = await self.guarded_reply()
        self.assertIsNone(event.get_extra("_seekmemory_assistant_source_id"))
        await self.hooks.guard_reply(event)
        await self.hooks.guard_reply(event)
        await self.hooks.record_delivery(event)
        event.stop_event.assert_called_once()
        self.assertEqual(event.result.chain, [])
        actions.finish.assert_called_once()
        self.assertEqual(actions.finish.call_args.args[1].value, "cancelled")
        self.assertEqual([r.delivered for r in self.rows], [False])
        self.assertEqual(self.state.get(event.unified_msg_origin).unread_count, 2)

    async def test_guard_leaves_stream_replacement_and_started_sends_alone(self):
        event = await self.guarded_reply()
        event.result.is_llm_result = lambda: False
        await self.hooks.guard_reply(event)
        event.result.is_llm_result = lambda: True
        event.result.get_plain_text = lambda: "another plugin"
        await self.hooks.guard_reply(event)
        event.result.get_plain_text = lambda: "reply"
        event._has_send_oper = True
        await self.hooks.guard_reply(event)
        event.stop_event.assert_not_called()
        await self.hooks.record_delivery(event)
        self.assertEqual([r.delivered for r in self.rows], [True])
        self.assertEqual(self.state.get(event.unified_msg_origin).unread_count, 1)

    async def test_prior_generation_cannot_acknowledge_after_reset(self):
        event = await self.guarded_reply()
        self.hooks.reset()
        await self.hooks.record_delivery(event)
        self.assertEqual(self.rows, [])
        self.assertEqual(self.state.get(event.unified_msg_origin).unread_count, 2)

    def test_private_hold_expiry_speaker_isolation_and_capacity(self):
        turns = self.hooks.turns

        def apply(text, speaker, at):
            event = Event(f"{speaker}-{at}")
            turn = turns.prepare(runtime.RuntimeInput(
                "private", text, private=True, speaker_id=speaker,
            ), at)
            decision = self.hooks.host.services.runtime.observe_with_cursor(turn, now=at).decision
            turns.accept(event, turn, decision, at)
            return decision.reason

        self.assertEqual(apply("暂停回复", "a", 1), "reply_paused")
        self.assertEqual(apply("补充", "b", 2), "private_message")
        self.assertEqual(apply("x" * 5000, "a", 3), "reply_paused")
        self.assertEqual(len(turns.pending["private", "a"][1]), 4096)
        self.assertEqual(apply("过一会儿", "a", 123), "private_message")
        self.assertEqual(turns.pending, {})
        for i in range(65):
            apply("暂停回复", str(i), 124)
        self.assertEqual(len(turns.pending), 64)
        self.assertNotIn(("private", "0"), turns.pending)

    async def test_delivered_reply_rejects_late_response_and_error(self):
        actions = self.track_actions()
        event = await self.capture("first")
        await self.hooks.record_delivery(event)
        receipt = event.extras["_seekmemory_delivery"]
        await self.hooks.capture_reply(event, SimpleNamespace(completion_text="late reply"))
        await self.hooks.observe_agent_done(event, None, SimpleNamespace(role="err"))
        await self.hooks.record_delivery(event)
        self.assertIs(event.extras["_seekmemory_delivery"], receipt)
        self.tracer.response.assert_called_once()
        self.tracer.done.assert_not_called()
        actions.begin.assert_called_once()
        actions.finish.assert_called_once()
        self.assertEqual(len(self.rows), 1)
        self.assertEqual(self.traces, ["first"])
        await self.hooks.observe_agent_done(event, None, SimpleNamespace(role="assistant"))
        self.tracer.done.assert_called_once_with(event, "ok")

    async def test_unrelated_error_cannot_close_pending_send(self):
        actions = self.track_actions()
        event = await self.capture("first")
        for field in ("unified_msg_origin", "message_id", "run"):
            with self.subTest(field=field):
                original = getattr(event, field)
                setattr(event, field, "other")
                await self.hooks.observe_agent_done(event, None, SimpleNamespace(role="err"))
                setattr(event, field, original)
                actions.finish.assert_not_called()
                self.tracer.done.assert_not_called()
                self.assertEqual(self.rows, [])
        await self.hooks.record_delivery(event)
        actions.finish.assert_called_once()
        self.assertTrue(self.rows[0].delivered)
        self.assertEqual(self.state.get("session").unread_count, 0)

    async def test_error_blocks_late_delivery_but_new_run_can_retry(self):
        actions = self.track_actions()
        event = await self.capture("first")
        for _ in range(2):
            await self.hooks.observe_agent_done(event, None, SimpleNamespace(role="err"))
        await self.hooks.capture_reply(event, SimpleNamespace(completion_text="obsolete"))
        await self.hooks.record_delivery(event)
        actions.begin.assert_called_once()
        actions.finish.assert_called_once()
        self.tracer.done.assert_called_once_with(event, "error")
        self.assertEqual(self.traces, [])
        self.assertEqual(self.state.get("session").unread_count, 1)
        event.run = "retry"
        await self.hooks.capture_reply(event, SimpleNamespace(completion_text="retry"))
        await self.hooks.record_delivery(event)
        self.assertEqual(self.traces, ["retry"])
        self.assertEqual([(r.run_id, r.delivered) for r in self.rows],
                         [("first", False), ("retry", True)])
        self.assertEqual(self.state.get("session").unread_count, 0)

    async def test_duplicate_response_keeps_one_pending_action(self):
        actions = self.track_actions()
        event = await self.capture("first")
        await self.hooks.capture_reply(event, SimpleNamespace(completion_text="reply"))
        await self.hooks.record_delivery(event)
        actions.begin.assert_called_once()
        actions.finish.assert_called_once()

    async def test_retry_can_fail_before_response_and_retry_again(self):
        self.track_actions()
        event = await self.capture("first")
        for key in ("first", "second"):
            event.run = key
            await self.hooks.observe_agent_done(event, None, SimpleNamespace(role="err"))
        event.run = "third"
        await self.hooks.capture_reply(event, SimpleNamespace(completion_text="retry"))
        await self.hooks.record_delivery(event)
        self.assertEqual([(r.run_id, r.delivered) for r in self.rows],
                         [("first", False), ("second", False), ("third", True)])

    async def test_failed_diagnostics_cannot_turn_error_into_delivery(self):
        actions = self.track_actions()
        event = await self.capture("first")
        self.hooks._bindings.trace.record.side_effect = OSError("trace unavailable")
        await self.hooks.observe_agent_done(event, None, SimpleNamespace(role="err"))
        await self.hooks.record_delivery(event)
        actions.finish.assert_called_once()
        self.assertFalse(self.rows[0].delivered)
        self.assertEqual(self.state.get("session").unread_count, 1)
        self.assertEqual(self.traces, [])

    async def test_error_audit_outage_cannot_ack_unread_input(self):
        actions = self.track_actions()
        agent = self.hooks._bindings.services.runtime
        event = await self.capture("first")
        with patch.object(agent.recorder.episodes, "record", side_effect=OSError("offline")):
            with self.assertRaises(OSError):
                await self.hooks.observe_agent_done(event, None, SimpleNamespace(role="err"))
            await self.hooks.record_delivery(event)
            self.assertEqual(self.state.get("session").unread_count, 1)
            self.assertEqual(self.traces, [])
            self.assertEqual(agent.retry_writebacks(), 0)
        await self.hooks.observe_agent_done(event, None, SimpleNamespace(role="err"))
        actions.finish.assert_called_once()
        self.assertEqual(actions.finish.call_args.args[1].value, "failed")
        self.assertEqual(agent.retry_writebacks(), 1)
        self.assertEqual(agent.retry_writebacks(), 0)
        self.assertEqual([row.delivered for row in self.rows], [False])
        event.run = "retry"
        await self.hooks.capture_reply(event, SimpleNamespace(completion_text="retry"))
        await self.hooks.record_delivery(event)
        self.assertEqual(self.traces, ["retry"])
        self.assertEqual(self.state.get("session").unread_count, 0)

    async def test_retry_can_succeed_before_failed_audit_recovers(self):
        actions = self.track_actions()
        agent = self.hooks._bindings.services.runtime
        event = await self.capture("first")
        with patch.object(agent.recorder.episodes, "record", side_effect=OSError("offline")):
            with self.assertRaises(OSError):
                await self.hooks.observe_agent_done(event, None, SimpleNamespace(role="err"))
        event.run = "retry"
        await self.hooks.capture_reply(event, SimpleNamespace(completion_text="retry"))
        await self.hooks.record_delivery(event)
        self.assertEqual(self.traces, ["retry"])
        self.assertEqual(agent.retry_writebacks(), 1)
        self.assertEqual([(r.run_id, r.delivered) for r in self.rows],
                         [("retry", True), ("first", False)])
        self.assertEqual([call.args[1].value for call in actions.finish.call_args_list],
                         ["failed", "succeeded"])

    async def test_confirmed_delivery_survives_state_outage_and_late_error(self):
        actions = self.track_actions()
        agent = self.hooks._bindings.services.runtime
        event = await self.capture("first")
        with patch.object(self.state, "put", side_effect=OSError("offline")):
            await self.hooks.record_delivery(event)
            await self.hooks.observe_agent_done(event, None, SimpleNamespace(role="err"))
            self.assertEqual(self.rows, [])
            self.assertEqual(agent.retry_writebacks(), 0)
        await self.capture("second")
        self.assertEqual(agent.retry_writebacks(), 1)
        self.assertEqual(self.state.get("session").unread_count, 1)
        self.assertEqual([row.delivered for row in self.rows], [True])
        self.assertEqual(self.traces, ["first"])
        actions.finish.assert_called_once()
        self.assertEqual(actions.finish.call_args.args[1].value, "succeeded")

    async def test_input_replay_during_generation_cannot_ack_newer_message(self):
        first = Event("first")
        first.run = "first"
        await self.hooks.buffer_message(first)
        await self.hooks.buffer_message(Event("second"))
        await self.hooks.buffer_message(first)
        await self.hooks.capture_reply(first, SimpleNamespace(completion_text="original reply"))
        await self.hooks.record_delivery(first)
        state = self.state.get("session")
        self.assertEqual((state.read_through_seq, state.unread_count), (1, 1))
        self.assertEqual([row.run_id for row in self.rows], ["first"])

    async def test_replayed_callback_without_cached_attention_does_not_reopen_unread(self):
        first = await self.capture("first")
        await self.hooks.record_delivery(first)
        first.extras.pop("_seekmemory_attention_decision")
        await self.hooks.buffer_message(first)
        self.assertEqual(self.state.get("session").unread_count, 0)

    async def test_input_replay_does_not_repeat_side_effects(self):
        event = Event("first")
        with patch.object(self.hooks, "_correct_profile") as correct:
            await self.hooks.buffer_message(event)
            await self.hooks.buffer_message(event)
            correct.assert_called_once()

    async def test_distinct_message_reusing_event_metadata_gets_its_own_cursor(self):
        event = Event("first")
        await self.hooks.buffer_message(event)
        original = event.extras["_seekmemory_source_id"]
        event.message_id = "second"
        event.message_str = "another message"
        await self.hooks.buffer_message(event)
        self.assertNotEqual(event.extras["_seekmemory_source_id"], original)
        self.assertEqual(event.extras["_seekmemory_read_through_seq"], 2)

    async def test_reused_event_cannot_attach_an_unrelated_reply_to_old_input(self):
        event = Event("first")
        event.run = "first"
        await self.hooks.buffer_message(event)
        event.unified_msg_origin = "other"
        await self.hooks.capture_reply(event, SimpleNamespace(completion_text="different reply"))
        await self.hooks.record_delivery(event)
        self.assertEqual(self.rows, [])
        self.assertEqual(self.state.get("session").unread_count, 1)

    async def test_mismatched_callback_cannot_ack_another_session_message_or_run(self):
        event = await self.capture("first")
        for field in ("unified_msg_origin", "message_id", "run"):
            with self.subTest(field=field):
                original = getattr(event, field)
                setattr(event, field, "other")
                await self.hooks.record_delivery(event)
                self.assertEqual(self.rows, [])
                self.assertEqual(self.traces, [])
                setattr(event, field, original)
        await self.hooks.record_delivery(event)
        self.assertEqual([row.run_id for row in self.rows], ["first"])

    async def test_late_confirmation_is_bounded_and_idempotent_even_if_diagnostics_fail(self):
        def unavailable(*args):
            raise OSError("trace unavailable")

        self.tracer.response = self.tracer.delivered = unavailable
        first = await self.capture("first")
        second = await self.capture("second")
        self.assertEqual(self.state.get("session").unread_count, 2)
        first.set_extra("_seekmemory_read_through_seq", 2)
        await self.hooks.record_delivery(first)
        await self.hooks.record_delivery(first)
        self.assertEqual(self.state.get("session").unread_count, 1)
        self.assertEqual([row.run_id for row in self.rows], ["first"])
        await self.hooks.record_delivery(second)
        self.assertEqual(self.state.get("session").unread_count, 0)
        self.assertEqual([row.run_id for row in self.rows], ["first", "second"])
