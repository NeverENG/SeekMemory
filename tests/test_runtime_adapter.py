"""AstrBot runtime adapter tests without importing AstrBot."""

from __future__ import annotations

import asyncio
import os
import sys
import unittest
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from adapters.astrbot.model import AstrBotModelGateway  # noqa: E402
from adapters.astrbot.runtime import AstrBotRuntimeAdapter  # noqa: E402
from app.runtime import WakeAction, RunDecision, UserRunReceipt  # noqa: E402
from core.source import make_source_id  # noqa: E402


class At:
    def __init__(self, qq: str) -> None:
        self.qq = qq


class Event:
    def __init__(self, private: bool) -> None:
        self.private = private
        self.extras = {}
        self.created_at = 0.0
        self.unified_msg_origin = "bot:GroupMessage:g1"
        self.self_id = "bot-1"
        self.at_me = False

    def is_private_chat(self) -> bool:
        return self.private

    def get_messages(self):
        return [At(self.self_id)] if self.at_me else []

    def get_sender_id(self) -> str:
        return "u1"

    def get_extra(self, key, default=None):
        return self.extras.get(key, default)

    def set_extra(self, key, value) -> None:
        self.extras[key] = value


class AdapterTest(unittest.TestCase):
    def test_private_event_maps_actual_host_direct_signal(self) -> None:
        event = Event(True)
        result = AstrBotRuntimeAdapter.from_event(
            event, "hello?", "s1", "u1", unread_count=3
        )
        self.assertTrue(result.private)
        self.assertFalse(result.mentioned)
        self.assertTrue(result.question)
        self.assertEqual(result.unread_count, 3)
        event.at_me = True
        direct = AstrBotRuntimeAdapter.from_event(event, "hello", "s1", "u1")
        self.assertTrue(direct.mentioned)
        self.assertTrue(direct.addressed)

    def test_source_event_time_parses_iso_and_defaults_to_zero(self) -> None:
        self.assertEqual(
            AstrBotRuntimeAdapter.source_event_time(
                {"at": "1970-01-01T00:00:10+00:00"}
            ),
            10.0,
        )
        self.assertEqual(AstrBotRuntimeAdapter.source_event_time({}), 0.0)
        self.assertEqual(
            AstrBotRuntimeAdapter.source_event_time({"at": "not-a-time"}), 0.0
        )

    def test_source_time_without_offset_has_unknown_instant(self) -> None:
        self.assertEqual(
            AstrBotRuntimeAdapter.source_event_time({"at": "1970-01-01T08:00:10"}),
            0.0,
        )

    def test_received_at_uses_injected_host_clock(self) -> None:
        result = AstrBotRuntimeAdapter.from_event(
            Event(False), "ambient", "g1", "u1", clock=lambda: 42.5
        )
        self.assertEqual(result.received_at, 42.5)

    def test_event_timestamp_and_unread_watermark_are_mapped(self) -> None:
        event = Event(False)
        event.created_at = 123.5
        result = AstrBotRuntimeAdapter.from_event(
            event, "ambient", "g1", "u1", unread_count=4, unread_seq=9
        )
        self.assertEqual(result.event_time, 123.5)
        self.assertEqual(result.unread_count, 4)
        self.assertEqual(result.unread_seq, 9)

    def test_invalid_timestamp_and_negative_watermarks_are_clamped(self) -> None:
        event = Event(False)
        event.created_at = "not-a-timestamp"
        result = AstrBotRuntimeAdapter.from_event(
            event, "ambient", "g1", "u1", unread_count=-3, unread_seq=-2
        )
        self.assertEqual(result.event_time, 0.0)
        self.assertEqual(result.unread_count, 0)
        self.assertEqual(result.unread_seq, 0)

    def test_group_event_is_not_direct(self) -> None:
        result = AstrBotRuntimeAdapter.from_event(
            Event(False), "ambient", "g1", "u1"
        )
        self.assertFalse(result.private)
        self.assertFalse(result.mentioned)
        self.assertFalse(result.question)

    def test_wake_command_alone_is_not_a_mention(self) -> None:
        """wake_prefix 为空时每条消息都会唤醒，不能据此认为被 @。"""
        event = Event(False)
        event.is_at_or_wake_command = True
        result = AstrBotRuntimeAdapter.from_event(event, "hello", "g1", "u1")
        self.assertFalse(result.mentioned)

    def test_at_component_marks_group_message_as_direct(self) -> None:
        event = Event(False)
        event.at_me = True
        result = AstrBotRuntimeAdapter.from_event(event, "hello", "g1", "u1")
        self.assertTrue(result.mentioned)
        self.assertTrue(result.addressed)

    def test_model_gateway_resolves_provider_and_returns_text(self) -> None:
        class Provider:
            async def text_chat(self, prompt, system_prompt=None):
                self.prompt = prompt
                self.system_prompt = system_prompt
                return SimpleNamespace(completion_text="  reply  ")

        class Context:
            def __init__(self):
                self.provider = Provider()

            async def get_using_provider_async(self, session_id):
                self.session_id = session_id
                return self.provider

        context = Context()
        text = asyncio.run(
            AstrBotModelGateway(context).complete("s1", "hello", "memory")
        )
        self.assertEqual(text, "reply")
        self.assertEqual(context.session_id, "s1")
        self.assertEqual(context.provider.prompt, "hello")
        self.assertEqual(context.provider.system_prompt, "memory")

    def test_model_gateway_reports_missing_provider(self) -> None:
        class Context:
            async def get_using_provider_async(self, session_id):
                return None

        with self.assertRaises(RuntimeError):
            asyncio.run(AstrBotModelGateway(Context()).complete("s1", "hello"))

    def test_reply_turn_id_preserves_legacy_fallback(self) -> None:
        event = Event(False)
        expected = make_source_id(
            session_id="bot:GroupMessage:g1",
            speaker_id="u1",
            role="assistant",
            text="ok",
        )
        self.assertEqual(
            AstrBotRuntimeAdapter.reply_turn_id(event, "ok"), expected
        )
        event.set_extra("_seekmemory_turn_id", "turn-1")
        self.assertEqual(AstrBotRuntimeAdapter.reply_turn_id(event, "ok"), "turn-1")

    def test_decision_is_exposed_as_event_metadata(self) -> None:
        event = Event(False)
        AstrBotRuntimeAdapter.apply_decision(
            event, RunDecision(WakeAction.OBSERVE, "ambient_message"),
        )
        self.assertEqual(event.extras["_seekmemory_runtime_action"], "observe")
        self.assertEqual(event.extras["_seekmemory_runtime_reason"], "ambient_message")

    def test_input_replay_requires_stable_event_and_exact_source_identity(self) -> None:
        event = Event(False)
        event.message_id = "101"
        session = event.unified_msg_origin
        source = make_source_id(event_id="101", session_id=session, speaker_id="u1",
                                role="user", text="hello")
        receipt = UserRunReceipt(RunDecision(WakeAction.REPLY, "direct_attention"),
                                 source, "101", read_through_seq=1)
        AstrBotRuntimeAdapter.bind_user(event, receipt)
        for text, speaker, expected in (("hello", "u1", True), ("hello", "u2", False),
                                        ("changed", "u1", False)):
            turn = AstrBotRuntimeAdapter.from_event(event, text, session, speaker)
            self.assertEqual(AstrBotRuntimeAdapter.repeats_input(event, turn), expected)
        event.message_id = ""
        turn = AstrBotRuntimeAdapter.from_event(event, "hello", session, "u1")
        self.assertFalse(AstrBotRuntimeAdapter.repeats_input(event, turn))

    def test_accepted_cursor_survives_reply_metadata_binding(self) -> None:
        event = Event(False)
        receipt = UserRunReceipt(
            RunDecision(WakeAction.REPLY, "direct_attention"),
            "u1", "t1", read_through_seq=7,
        )
        AstrBotRuntimeAdapter.bind_user(event, receipt)
        AstrBotRuntimeAdapter.bind_reply(event, SimpleNamespace(
            turn_id="t1", assistant_source_id="a1", response_chars=2,
        ))
        self.assertEqual(AstrBotRuntimeAdapter.read_through_seq(event), 7)

    def test_missing_or_invalid_cursor_is_not_an_acknowledgement(self) -> None:
        event = Event(False)
        for value in (None, "7", -1, True):
            event.set_extra("_seekmemory_read_through_seq", value)
            self.assertIsNone(AstrBotRuntimeAdapter.read_through_seq(event))


if __name__ == "__main__":
    unittest.main()
