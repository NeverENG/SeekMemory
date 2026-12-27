"""Exercise the real plugin with simulated AstrBot private messages and transports."""

import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from adapters.astrbot.platforms import private_route, supported_platform, valid_route
from benchmarks.platform_adapters import ACCOUNT, QQ, TG, WX, sdk_event
from services.private_commands import command_name
import test_proactive_followup_integration as fixture


class PlatformAdaptersTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        await fixture.FollowupTest.asyncSetUp(self)

    def event(self, platform, text="记忆帮助"):
        return sdk_event(fixture, "", platform, text, self.now)

    async def test_owner_aliases_require_exact_input_and_platform_type(self):
        for text in ("绑定主人", "/sm bind", "/sm_bind"):
            self.assertEqual(command_name(text), "绑定主人")
        for text in ("/sm@bot", "/sm_bind@bot", "/sm bind 123", "请绑定主人", "/sm\nbind"):
            self.assertEqual(command_name(text), text)
        for platform in ("wecom", "qq", "aiocqhttp", "onebot", "instance"):
            self.assertFalse(supported_platform(self.event(platform)))

    async def test_recreated_event_does_not_rearm_reminder_or_advance_cursor(self):
        hooks = self.plugin.hooks
        first = self.event(TG, "30分钟后提醒我面试")
        await hooks.buffer_message(first)
        state = self.plugin.services.runtime.store
        before = state.get(first.unified_msg_origin)
        self.now += 60
        duplicate = self.event(TG, first.message_str)
        duplicate.should_call_llm = Mock()
        with patch.object(hooks, "_schedule_proactive") as schedule:
            await hooks.buffer_message(duplicate)
            schedule.assert_not_called()
        self.assertEqual(state.get(first.unified_msg_origin), before)
        self.assertIsNone(duplicate.get_extra("_seekmemory_read_through_seq"))
        self.assertEqual(duplicate.get_extra("_seekmemory_source_id"), first.get_extra("_seekmemory_source_id"))
        duplicate.should_call_llm.assert_called_once_with(True)

    async def test_failed_admission_does_not_block_retry(self):
        hooks = self.plugin.hooks
        with patch.object(self.plugin.services.runtime, "accept_user", side_effect=RuntimeError):
            await hooks.buffer_message(self.event(TG, "你好"))
        retry = self.event(TG, "你好")
        await hooks.buffer_message(retry)
        self.assertEqual(retry.get_extra("_seekmemory_read_through_seq"), 1)

    async def test_recreated_event_cannot_acknowledge_newer_input(self):
        hooks = self.plugin.hooks
        await hooks.buffer_message(self.event(TG, "你好"))
        newer = self.event(TG, "等等")
        newer.message_obj.message_id = "102"
        await hooks.buffer_message(newer)
        state = self.plugin.services.runtime.store
        before = state.get(newer.unified_msg_origin)
        self.assertEqual(before.unread_count, 2)
        duplicate = self.event(TG, "你好")
        await hooks.buffer_message(duplicate)
        await hooks.capture_reply(duplicate, SimpleNamespace(completion_text="late"))
        await hooks.record_delivery(duplicate)
        self.assertIsNone(duplicate.get_extra("_seekmemory_assistant_source_id"))
        self.assertEqual(state.get(newer.unified_msg_origin), before)

    async def test_delayed_buffer_cannot_acknowledge_a_later_interruption(self):
        gate = self.plugin.attention.attention_gate
        hooks = self.plugin.hooks
        runtime = self.plugin.services.runtime
        runtime.wait_seconds = 5
        first = self.event(TG, "有空吗")
        await gate(first)
        self.now += 1
        newer = self.event(TG, "等我发完")
        newer.message_obj.message_id = "102"
        await gate(newer)
        await hooks.buffer_message(first)
        await hooks.capture_reply(first, SimpleNamespace(completion_text="在"))
        await hooks.record_delivery(first)
        state = runtime.store.get(first.unified_msg_origin)
        self.assertEqual((state.read_through_seq, state.unread_count), (1, 1))
        self.assertEqual(state.wait_until, self.now + 5)

    async def test_buffer_before_gate_without_id_counts_each_envelope_once(self):
        for count in (1, 2):
            event = self.event(TG, "你好")
            event.message_obj.message_id = event.message_id = ""
            await self.plugin.hooks.buffer_message(event)
            await self.plugin.attention.attention_gate(event)
            state = self.plugin.services.runtime.store.get(event.unified_msg_origin)
            self.assertEqual(state.last_unread_seq, count)

    async def test_new_message_reusing_early_gate_envelope_gets_own_decision(self):
        gate = self.plugin.attention.attention_gate
        event = self.event(TG, "在吗")
        await gate(event)
        event.message_obj.message_id = "102"
        event.message_str = "取消回复"
        await gate(event)
        event.stop_event.assert_called_once()
        await self.plugin.hooks.buffer_message(event)
        self.assertEqual(event.get_extra("_seekmemory_read_through_seq"), 2)

    async def test_replayed_opt_out_cannot_clear_a_new_reminder(self):
        gate = self.plugin.attention.attention_gate
        first = self.event(TG, "不用回复")
        await gate(first)
        self.now += 1
        reminder = self.event(TG, "30分钟后提醒我喝水")
        reminder.message_obj.message_id = "102"
        await self.plugin.hooks.buffer_message(reminder)
        store = self.plugin.services.runtime.store
        before = store.get(first.unified_msg_origin)
        self.assertTrue(before.followup_due)
        for replay in (first, self.event(TG, first.message_str)):
            await gate(replay)
            self.assertEqual(store.get(first.unified_msg_origin), before)

    async def test_stopped_input_allows_original_capture_but_not_duplicate_evidence(self):
        gate = self.plugin.attention.attention_gate
        original = self.event(QQ, "等我发完")
        await gate(original)
        duplicate = self.event(QQ, original.message_str)
        await gate(duplicate)
        await self.plugin.hooks.buffer_message(duplicate)
        self.assertIsNone(duplicate.get_extra("_seekmemory_source_id"))
        self.assertIsNone(duplicate.get_extra("_seekmemory_read_through_seq"))
        await gate(original)
        await self.plugin.hooks.buffer_message(original)
        self.assertTrue(original.get_extra("_seekmemory_source_id"))
        self.assertEqual(original.get_extra("_seekmemory_read_through_seq"), 1)

    async def test_reused_event_does_not_carry_cancel_into_new_input(self):
        gate = self.plugin.attention.attention_gate
        event = self.event(TG, "取消回复")
        await gate(event)
        event.message_obj.message_id = "102"
        event.message_str = "我又想聊了"
        await gate(event)
        event.stop_event.assert_called_once()
        await self.plugin.hooks.buffer_message(event)
        self.assertEqual(event.get_extra("_seekmemory_read_through_seq"), 2)

    async def test_interruption_without_stable_id_does_not_block_new_cancel(self):
        runtime = self.plugin.services.runtime
        for _ in range(2):
            event = self.event(TG, "取消回复")
            event.message_obj.message_id = event.message_id = ""
            runtime.schedule_retry(event.unified_msg_origin, self.now, attempts=1)
            await self.plugin.attention.attention_gate(event)
            self.assertEqual(runtime.store.get(event.unified_msg_origin).next_retry_at, 0)

    async def test_fresh_cancel_with_identical_text_still_stops_retry(self):
        gate = self.plugin.attention.attention_gate
        first = self.event(TG, "取消回复")
        await gate(first)
        runtime = self.plugin.services.runtime
        runtime.schedule_retry(first.unified_msg_origin, self.now, attempts=1)
        again = self.event(TG, first.message_str)
        again.message_obj.message_id = "102"
        await gate(again)
        self.assertEqual(runtime.store.get(first.unified_msg_origin).next_retry_at, 0)

    async def test_recreated_input_is_stopped_before_attention(self):
        first = self.event(QQ, "我还想聊聊")
        await self.plugin.hooks.buffer_message(first)
        replay = self.event(QQ, first.message_str)
        with patch.object(self.plugin.services.runtime, "observe_with_cursor") as observe:
            await self.plugin.attention.attention_gate(replay)
            observe.assert_not_called()
        replay.stop_event.assert_called_once()
        self.assertIsNone(replay.get_extra("_seekmemory_read_through_seq"))

    async def test_recreated_input_requires_exact_identity_and_resets_with_hooks(self):
        hooks = self.plugin.hooks
        first = self.event(TG, "你好")
        await hooks.buffer_message(first)
        changed = self.event(TG, "换个话题")
        await hooks.buffer_message(changed)
        self.assertEqual(changed.get_extra("_seekmemory_read_through_seq"), 2)
        hooks.reset()
        fresh = self.event(TG, "你好")
        await hooks.buffer_message(fresh)
        self.assertEqual(fresh.get_extra("_seekmemory_read_through_seq"), 3)

    async def test_alias_preserves_evidence_and_requires_original_text(self):
        event = self.event(TG, "/sm_list")
        await self.plugin.hooks.buffer_message(event)
        event.send.assert_awaited_once()
        source_id = event.get_extra("_seekmemory_source_id")
        row = self.plugin.store.sources.sources_by_ids([source_id])[source_id]
        self.assertEqual(row.text, "/sm_list")
        self.assertEqual(row.session_id, event.unified_msg_origin)
        self.assertEqual(self.plugin.services.management_service.private_message(
            "查看我的记忆", session=row.session_id, speaker=row.speaker_id, source_id=source_id,
        ), "")
        self.provider.assert_not_awaited()

    async def test_conflicting_identity_blocks_observation_and_recall(self):
        event = self.event(TG)
        event.message_obj.raw_message.message.from_user.id += 1
        self.assertFalse(self.plugin.hooks._may_recall(event))
        await self.plugin.hooks.buffer_message(event)
        self.assertIsNone(event.get_extra("_seekmemory_source_id"))
        event.send.assert_not_awaited()
        group = sdk_event(fixture, "group", TG, "记忆帮助", self.now)
        self.assertTrue(valid_route(group))
        self.assertFalse(private_route(group, group.unified_msg_origin, group.get_sender_id()))

    async def test_native_reply_rechecks_event_identity_and_never_falls_back(self):
        event = self.event(QQ)
        def reused(text):
            event.message_obj.message_id = "102"
            return text

        self.plugin.actions.message_factory = reused
        await self.plugin.hooks.buffer_message(event)
        event.stop_event.assert_called_once()
        event.send.assert_not_awaited()
        self.assertFalse(self.sent)

    async def test_official_account_passive_only_personal_chat_still_schedules(self):
        for name in (ACCOUNT, WX):
            event = self.event(name, "2小时后提醒我去取快递")
            event.message_obj.message_id = name
            runtime = self.plugin.services.runtime
            with unittest.mock.patch.object(runtime, "update_followups") as schedule:
                await self.plugin.hooks.buffer_message(event)
                self.assertEqual(schedule.call_count, int(name == WX))
            self.now += 60

    async def test_existing_queued_send_resolves_custom_instance_id(self):
        port = self.plugin.actions
        meta = SimpleNamespace(name=ACCOUNT)
        port.context.get_platform_inst = Mock(return_value=SimpleNamespace(meta=lambda: meta))
        sender = port.context.send_message = AsyncMock(return_value=True)
        session = self.event(ACCOUNT).unified_msg_origin
        self.assertFalse(await port.send(session, "提醒"))
        port.context.get_platform_inst.assert_called_once_with("instance")
        sender.assert_not_awaited()
        meta.name = WX
        self.assertTrue(await port.send(session, "提醒"))
        sender.assert_awaited_once()
