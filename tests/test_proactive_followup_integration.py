"""Production AstrBot wiring and SQLite, synthetic chat events and an offline sender."""

from __future__ import annotations

import asyncio
from dataclasses import replace
import sys
import tempfile
import unittest
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import AsyncMock, patch

with patch.dict(sys.modules):
    from test_runtime_plugin import AstrBotPlugin
    from test_astrbot_delivery_integration import Event


class FollowupTest(unittest.IsolatedAsyncioTestCase):
    session = "bot:FriendMessage:speaker"

    async def asyncSetUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.now = 1_800_000_000.0
        self.sdk = patch.dict(sys.modules, {"astrbot.api.web": ModuleType("astrbot.api.web")})
        self.sdk.start()
        self.addCleanup(self.sdk.stop)
        self.sent = []
        self.provider = AsyncMock(side_effect=AssertionError("reminder cannot require a model"))

        async def send(session, text):
            self.sent.append((session, text))
            return True

        context = SimpleNamespace(registered_web_apis=[], send_message=send,
                                  get_using_provider_async=self.provider)
        context.register_web_api = lambda *route: context.registered_web_apis.append(route)
        self.plugin = AstrBotPlugin(context, {
            "db_path": str(Path(self.temp.name) / "memory.db"),
            "open_to": "everyone", "runtime_gate_enabled": True,
            "proactive_enabled": True, "proactive_idle_seconds": 1800,
        })
        self.plugin.clock = self.plugin.hooks.clock = self.plugin.attention.clock = lambda: self.now
        await self.plugin.start()
        self.addAsyncCleanup(self.plugin.stop)
        self.plugin.actions.message_factory = str

    async def accept(self, text, *, private=True):
        event = Event(str(self.now))
        event.created_at = self.now
        event.unified_msg_origin = self.session if private else "bot:GroupMessage:room"
        event.is_private_chat = lambda: private
        if not private:
            event.reply_to_self = True  # Skip the separate ambient wait path.
        event.message_str = text
        await self.plugin.hooks.buffer_message(event)

    async def tick(self, seconds):
        self.now += seconds
        await self.plugin.services.runtime_worker.tick(now=self.now)
        self.provider.assert_not_awaited()

    async def _switch_during_generation(self, key):
        await self.accept("最近我一直在准备考试")
        self.now += 3600
        worker = self.plugin.services.runtime_worker
        state = worker.runtime.store.get(self.session)
        state.proactive_due_at = self.now
        worker.runtime.store.put(state)
        plan = worker.scheduler.proactive_due([self.session], self.now, worker.proactive_policy)
        decision = plan.selected[0].decision
        started, release = asyncio.Event(), asyncio.Event()

        async def reply(*args, **kwargs):
            started.set()
            await release.wait()
            return "最近复习还顺利吗？"

        with patch.object(worker.runtime, "model_gateway", SimpleNamespace(complete=reply)):
            job = asyncio.create_task(worker.dispatch_proactive(self.session, decision, self.now))
            await asyncio.wait_for(started.wait(), 2)
            self.plugin.cfg[key] = False
            release.set()
            result = await asyncio.wait_for(job, 2)
            self.assertEqual(result.error, "disabled")
            self.assertEqual(self.sent, [])
            self.assertEqual(worker.runtime.store.get(self.session).proactive_due_at, self.now)
            self.plugin.cfg[key] = True
            result = await worker.dispatch_proactive(self.session, decision, self.now)
            self.assertTrue(result.delivered)
            self.assertEqual(len(self.sent), 1)

    async def test_memory_permission_revoked_while_preparing_check_in(self):
        await self.accept("最近我一直在准备考试")
        self.now += 3600
        worker = self.plugin.services.runtime_worker
        state = worker.runtime.store.get(self.session)
        state.proactive_due_at = self.now
        worker.runtime.store.put(state)
        started, release = asyncio.Event(), asyncio.Event()

        async def reply(*args, **kwargs):
            started.set()
            await release.wait()
            return "最近复习还顺利吗？"

        access = self.plugin.services.access_service
        with patch.object(worker.runtime, "model_gateway", SimpleNamespace(complete=reply)):
            job = asyncio.create_task(worker.tick(now=self.now))
            await asyncio.wait_for(started.wait(), 2)
            with patch.object(access, "policy", replace(access.policy, mode="owner_only")):
                release.set()
                await asyncio.wait_for(job, 2)
                self.assertFalse(access.may_remember(self.session, "speaker"))
                self.assertEqual(self.sent, [])
                pending = worker.runtime.store.get(self.session)
                self.assertEqual((pending.proactive_due_at, pending.proactive_attempts), (self.now, 0))
            await worker.tick(now=self.now)
            self.assertEqual(len(self.sent), 1)

    async def test_runtime_switch_while_model_runs(self):
        await self._switch_during_generation("runtime_gate_enabled")

    async def test_proactive_switch_while_model_runs(self):
        await self._switch_during_generation("proactive_enabled")

    async def test_uses_source_after_restart_and_sends_once(self):
        await self.accept("2小时后提醒我去取快递")
        await self.plugin.stop()
        await self.plugin.start()
        self.plugin.actions.message_factory = str
        await self.tick(7199)
        self.assertEqual(self.sent, [])
        await self.tick(1)
        await self.tick(3601)
        self.assertEqual(len(self.sent), 1)
        self.assertEqual(self.sent[0][0], self.session)
        self.assertIn("取快递", self.sent[0][1])

    async def test_cancelled_and_completed_requests_are_not_reactivated(self):
        for withdrawn in ("取消提醒", "面试已经结束了", "不用再提醒我了"):
            await self.accept("30分钟后提醒我面试")
            self.now += 60
            await self.accept(withdrawn)
            await self.tick(3600)
        self.assertEqual(self.sent, [])

    async def test_idle_floor_cooldown_and_private_wording(self):
        await self.accept("10分钟后提醒我带钥匙")
        await self.tick(601)
        self.assertEqual(self.sent, [])
        await self.tick(1199)
        self.assertEqual(len(self.sent), 1)
        self.now += 1
        await self.accept("稍后关心一下我的复诊")
        await self.tick(1800)
        self.assertEqual(len(self.sent), 1)
        await self.tick(1800)
        self.assertEqual(len(self.sent), 2)
        self.assertNotIn("复诊", self.sent[-1][1])

    async def test_disabled_after_scheduling_or_private_opt_out_with_no_buffer_callback(self):
        await self.accept("2小时后提醒我去取快递")
        self.plugin.cfg["proactive_enabled"] = False
        await self.tick(7200)
        self.plugin.cfg["proactive_enabled"] = True
        await self.accept("30分钟后提醒我面试")
        self.now += 60
        event = Event(str(self.now))
        event.created_at = self.now
        event.unified_msg_origin = self.session
        event.message_str = "不用回复了"
        event.stop_event = lambda: None
        await self.plugin.attention.attention_gate(event)
        await self.tick(7200)
        self.assertEqual(self.sent, [])

    async def test_standalone_pause_disarms_idle_chat_before_generation(self):
        runtime = self.plugin.services.runtime
        for line in ("今天先到这吧", "这个话题先放一放", "我先睡了，晚安", "改天再聊吧", "回头聊",
                     "拜拜！", "我去睡了", "今天就到这吧", "咱们今天先聊到这吧"):
            with self.subTest(line=line):
                self.now += 10
                await self.accept("这本书先放一放")
                self.assertGreater(runtime.store.get(self.session).proactive_due_at, self.now)
                self.now += 10
                await self.accept(line)
                self.assertEqual(runtime.store.get(self.session).proactive_due_at, 0)
                await self.tick(3600)
                self.assertFalse(self.sent)
        await self.accept("帮我翻译晚安")
        self.assertGreater(runtime.store.get(self.session).proactive_due_at, self.now)

    async def test_pause_during_idle_generation_prevents_delivery_and_rearming(self):
        await self.accept("最近我一直在准备考试")
        self.now += 3600
        worker = self.plugin.services.runtime_worker
        started, release = asyncio.Event(), asyncio.Event()

        async def reply(*args, **kwargs):
            started.set()
            await release.wait()
            return "最近复习还顺利吗？"

        with patch.object(worker.runtime, "model_gateway", SimpleNamespace(complete=reply)):
            job = asyncio.create_task(worker.tick(now=self.now))
            try:
                await asyncio.wait_for(started.wait(), 2)
                self.now += 1
                await self.accept("今天先到这吧")
            finally:
                release.set()
                await asyncio.wait_for(job, 2)
            self.assertEqual(worker.runtime.store.get(self.session).proactive_due_at, 0)
            await self.tick(3600)
            self.assertEqual(self.sent, [])

    async def test_signoff_leaves_requested_reminders_and_check_ins_intact(self):
        for line in ("一小时后提醒我喝水", "三小时后问问我考试", "今天先到这吧", "晚安"):
            await self.accept(line)
            self.now += 5
        await self.plugin.stop()
        await self.plugin.start()
        self.plugin.actions.message_factory = str
        await self.tick(3600)
        self.assertEqual(len(self.sent), 1)
        self.assertIn("喝水", self.sent[0][1])
        await self.tick(7200)
        self.assertEqual(len(self.sent), 2)
        self.assertIn("考试", self.sent[1][1])

    async def gated_turn(self, text: str, *, buffer: bool, gap: float = 1) -> bool:
        self.now += gap
        event = Event(str(self.now))
        event.created_at = self.now
        event.unified_msg_origin = self.session
        event.message_str = text
        stopped = []
        event.stop_event = lambda: stopped.append(True)
        await self.plugin.attention.attention_gate(event)
        if buffer:
            await self.plugin.hooks.buffer_message(event)
        return bool(stopped)

    async def test_missing_fragment_cannot_dispatch_or_acknowledge_previous_source(self):
        await self.accept("昨天去了海边")
        worker = self.plugin.services.runtime_worker
        self.assertTrue(await self.gated_turn("我还没说完", buffer=False))
        before = worker.runtime.store.get(self.session)
        self.assertGreater(before.wait_until, self.now)
        await self.tick(60)
        after = worker.runtime.store.get(self.session)
        self.assertEqual(self.sent, [])
        self.assertEqual(after.read_through_seq, before.read_through_seq)
        self.assertEqual(after.unread_count, before.unread_count)
        self.assertEqual(after.wait_until, 0)

    async def test_only_captured_fragment_can_supply_a_same_second_wait(self):
        worker = self.plugin.services.runtime_worker
        self.assertTrue(await self.gated_turn("我再补一段", buffer=True))
        self.assertTrue(await self.gated_turn("等我发完", buffer=False, gap=0.25))
        await self.tick(60)
        self.assertEqual(self.sent, [])
        self.assertTrue(await self.gated_turn("我还没说完", buffer=True))
        answer = AsyncMock(return_value="嗯。")
        with patch.object(worker.runtime, "model_gateway", SimpleNamespace(complete=answer)):
            await self.tick(60)
        self.assertEqual(len(self.sent), 1)
        self.assertEqual(answer.await_args.args[1], "我还没说完")

    async def test_wait_reads_exact_fragment_when_source_times_tie(self):
        await self.accept("昨天去了海边")
        worker = self.plugin.services.runtime_worker
        for line in ("等我发完", "我再补一段", "先别分析", "请等我说完"):
            self.assertTrue(await self.gated_turn(line, buffer=True, gap=0.1))
            self.assertEqual(worker.run_context(self.session, self.now).text, line)

    async def test_colloquial_stop_cancels_failed_reply_without_reading_or_losing_reminder(self):
        await self.accept("一小时后提醒我喝水")
        self.assertTrue(await self.gated_turn("我再补一段", buffer=True))
        answer = AsyncMock(side_effect=[RuntimeError("offline"), "嗯。"])
        runtime = self.plugin.services.runtime
        with patch.object(runtime, "model_gateway", SimpleNamespace(complete=answer)):
            await self.tick(60)
            self.assertGreater(runtime.store.get(self.session).next_retry_at, self.now)
            self.assertTrue(await self.gated_turn("别回了", buffer=False))
            await self.tick(60)
        self.assertEqual(self.sent, [])
        answer.assert_awaited_once()
        state = runtime.store.get(self.session)
        self.assertEqual((state.next_retry_at, state.read_through_seq), (0, 0))
        await self.tick(3600)
        self.assertEqual(len(self.sent), 1)
        self.assertIn("喝水", self.sent[0][1])

    async def test_private_retry_keeps_the_confirmed_fragment_when_times_tie(self):
        await self.accept("昨天去了海边")
        self.assertTrue(await self.gated_turn("等我发完", buffer=True, gap=0.1))
        worker = self.plugin.services.runtime_worker
        answer = AsyncMock(side_effect=[RuntimeError("offline"), "嗯。"])
        with patch.object(worker.runtime, "model_gateway", SimpleNamespace(complete=answer)):
            await self.tick(60)
            self.assertEqual(self.sent, [])
            await self.tick(60)
        self.assertEqual([call.args[1] for call in answer.await_args_list], ["等我发完", "等我发完"])
        self.assertEqual(len(self.sent), 1)

    async def test_private_retry_excludes_silent_inputs_across_another_failure(self):
        self.assertTrue(await self.gated_turn("我还没讲完", buffer=True))
        runtime = self.plugin.services.runtime
        answer = AsyncMock(side_effect=[RuntimeError("offline"), RuntimeError("offline"), "嗯。"])
        with patch.object(runtime, "model_gateway", SimpleNamespace(complete=answer)):
            await self.tick(60)
            self.assertTrue(await self.gated_turn("这条不用回", buffer=False))
            self.assertTrue(await self.gated_turn("不用回复", buffer=True))
            await self.tick(60)
            await self.tick(60)
            await self.tick(60)
        self.assertEqual([call.args[1] for call in answer.await_args_list], ["我还没讲完"] * 3)
        self.assertEqual(len(self.sent), 1)
        state = runtime.store.get(self.session)
        self.assertEqual((state.read_through_seq, state.unread_count), (1, 2))
        self.assertEqual((state.wait_until, state.next_retry_at), (0, 0))

    async def test_private_retry_after_restart_does_not_guess_silent_input_cursor(self):
        self.assertTrue(await self.gated_turn("我还没说完", buffer=True))
        answer = AsyncMock(side_effect=[RuntimeError("offline"), "嗯。"])
        gateway = SimpleNamespace(complete=answer)
        with patch.object(self.plugin.services.runtime, "model_gateway", gateway):
            await self.tick(60)
            self.assertTrue(await self.gated_turn("这条不用回", buffer=True))
        await self.plugin.stop()
        await self.plugin.start()
        self.plugin.actions.message_factory = str
        runtime = self.plugin.services.runtime
        with patch.object(runtime, "model_gateway", gateway):
            await self.tick(60)
            await self.tick(60)
        self.assertEqual([call.args[1] for call in answer.await_args_list], ["我还没说完"] * 2)
        self.assertEqual(len(self.sent), 1)
        state = runtime.store.get(self.session)
        self.assertEqual((state.read_through_seq, state.unread_count), (0, 2))
        self.assertEqual((state.wait_until, state.next_retry_at), (0, 0))

    async def test_silent_input_during_retry_cannot_repeat_delivery(self):
        self.assertTrue(await self.gated_turn("我还没讲完", buffer=True))
        runtime = self.plugin.services.runtime

        async def complete(*args):
            await self.gated_turn("不用回复", buffer=False)
            return "嗯。"

        with patch.object(runtime, "model_gateway", SimpleNamespace(complete=AsyncMock(side_effect=RuntimeError))):
            await self.tick(60)
        with patch.object(runtime, "model_gateway", SimpleNamespace(complete=complete)):
            await self.tick(60)
            await self.tick(60)
        self.assertEqual(len(self.sent), 1)
        state = runtime.store.get(self.session)
        self.assertEqual((state.read_through_seq, state.unread_count), (1, 1))
        self.assertEqual((state.wait_until, state.next_retry_at), (0, 0))

    async def test_restarted_retry_uses_claimed_fragment_even_when_latest_selects_previous(self):
        await self.accept("昨天去了海边")
        previous = self.plugin.store.sources.latest_user_source(self.session)
        self.assertTrue(await self.gated_turn("等我发完", buffer=True, gap=0.1))
        answer = AsyncMock(side_effect=[RuntimeError("offline"), "嗯。"])
        gateway = SimpleNamespace(complete=answer)
        with patch.object(self.plugin.services.runtime, "model_gateway", gateway):
            await self.tick(60)
        await self.plugin.stop()
        await self.plugin.start()
        self.plugin.actions.message_factory = str
        with patch.object(self.plugin.store.sources, "latest_user_source", return_value=previous), \
                patch.object(self.plugin.services.runtime, "model_gateway", gateway):
            await self.tick(60)
        self.assertEqual([call.args[1] for call in answer.await_args_list], ["等我发完", "等我发完"])
        self.assertEqual(len(self.sent), 1)

    async def test_restarted_retry_without_matching_evidence_stays_unread(self):
        await self.accept("昨天去了海边")
        previous = self.plugin.store.sources.latest_user_source(self.session)
        self.assertTrue(await self.gated_turn("等我发完", buffer=True))
        answer = AsyncMock(side_effect=RuntimeError("offline"))
        with patch.object(self.plugin.services.runtime, "model_gateway", SimpleNamespace(complete=answer)):
            await self.tick(60)
        await self.plugin.stop()
        await self.plugin.start()
        self.plugin.actions.message_factory = str
        store = self.plugin.services.runtime.store
        state = store.get(self.session)
        self.assertEqual(state.last_reason, "dispatch_retry")
        store.put(replace(state, last_dispatched_source_id=previous["id"]))
        await self.tick(60)
        self.assertEqual(self.sent, [])
        self.assertEqual(store.get(self.session).read_through_seq, state.read_through_seq)
        self.assertEqual(store.get(self.session).wait_until, 0)

    async def test_failed_attempt_does_not_bind_a_newer_private_input_to_old_source(self):
        self.assertTrue(await self.gated_turn("等我发完", buffer=True))

        async def fail(*args):
            await self.accept("说完了，帮我选一下")
            raise RuntimeError("offline")

        with patch.object(self.plugin.services.runtime, "model_gateway", SimpleNamespace(complete=fail)):
            await self.tick(60)
        answer = AsyncMock(return_value="嗯。")
        with patch.object(self.plugin.services.runtime, "model_gateway", SimpleNamespace(complete=answer)):
            await self.tick(60)
        self.assertEqual(answer.await_args.args[1], "说完了，帮我选一下")
        self.assertEqual(len(self.sent), 1)

    async def test_unconfirmed_wait_after_restart_does_not_consume_reminder(self):
        await self.accept("一小时后提醒我喝水")
        self.assertTrue(await self.gated_turn("等我发完", buffer=True))
        await self.plugin.stop()
        await self.plugin.start()
        self.plugin.actions.message_factory = str
        await self.tick(60)
        self.assertEqual(self.sent, [])
        state = self.plugin.services.runtime.store.get(self.session)
        self.assertEqual(state.read_through_seq, 0)
        self.assertEqual(len(state.followup_due), 1)
        await self.tick(3600)
        self.assertEqual(len(self.sent), 1)
        self.assertIn("喝水", self.sent[0][1])

    async def test_late_fragment_capture_does_not_confirm_newer_wait(self):
        earlier = Event(str(self.now))
        earlier.created_at = self.now
        earlier.unified_msg_origin = self.session
        earlier.message_str = "先别分析"
        earlier.stop_event = lambda: None
        await self.plugin.attention.attention_gate(earlier)
        self.assertTrue(await self.gated_turn("等我发完", buffer=False))
        await self.plugin.hooks.buffer_message(earlier)
        await self.tick(60)
        self.assertEqual(self.sent, [])
        self.assertEqual(self.plugin.services.runtime.store.get(self.session).read_through_seq, 0)

    async def test_private_wait_disarms_idle_even_when_buffer_hook_is_skipped(self):
        runtime = self.plugin.services.runtime
        for line in ("我还没说完", "先别分析", "暂停回复", "等我发完再回答"):
            for buffer in (False, True):
                with self.subTest(line=line, buffer=buffer):
                    self.now += 3600
                    self.assertFalse(await self.gated_turn("暂停回复吗？", buffer=True))
                    self.assertGreater(runtime.store.get(self.session).proactive_due_at, self.now)
                    self.assertTrue(await self.gated_turn(line, buffer=buffer))
                    self.assertEqual(runtime.store.get(self.session).proactive_due_at, 0)

    async def test_paused_segment_never_restarts_idle_chat_after_timeout(self):
        await self.accept("最近我一直在准备考试")
        self.assertTrue(await self.gated_turn("暂停回复", buffer=False))
        self.assertTrue(await self.gated_turn("还有一个细节", buffer=True))
        await self.tick(3600)
        self.assertEqual(self.sent, [])
        self.assertFalse(await self.gated_turn("帮我翻译暂停回复", buffer=True))
        self.assertGreater(self.plugin.services.runtime.store.get(self.session).proactive_due_at, self.now)

    async def test_earlier_ordinary_buffer_cannot_rearm_after_a_newer_pause(self):
        await self.assert_late_buffer_stays_idle("暂停回复")

    async def test_earlier_buffer_cannot_rearm_idle_chat_after_cancellation(self):
        await self.assert_late_buffer_stays_idle("别回了")

    async def assert_late_buffer_stays_idle(self, directive: str) -> None:
        earlier = Event(str(self.now))
        earlier.created_at = self.now
        earlier.unified_msg_origin = self.session
        earlier.message_str = "今天有点忙"
        await self.plugin.attention.attention_gate(earlier)
        self.assertTrue(await self.gated_turn(directive, buffer=False))
        await self.plugin.hooks.buffer_message(earlier)
        state = self.plugin.services.runtime.store.get(self.session)
        self.assertEqual(state.proactive_due_at, 0)
        answer = AsyncMock(return_value="嗯。")
        with patch.object(self.plugin.services.runtime, "model_gateway", SimpleNamespace(complete=answer)):
            await self.tick(3600)
        answer.assert_not_awaited()
        self.assertEqual(self.sent, [])

    async def test_paused_input_preserves_requested_reminder(self):
        await self.accept("一小时后提醒我喝水")
        self.assertTrue(await self.gated_turn("暂停回复", buffer=True))
        self.assertTrue(await self.gated_turn("还有一个细节", buffer=False))
        await self.tick(3600)
        self.assertEqual(len(self.sent), 1)
        self.assertIn("喝水", self.sent[0][1])

    async def test_cancel_reply_cannot_rearm_idle_chat_in_buffer(self):
        runtime = self.plugin.services.runtime
        runtime.schedule_proactive(self.session, 1800, now=self.now)
        await self.accept("停止回答")
        self.assertEqual(runtime.store.get(self.session).proactive_due_at, 0)

    async def test_cancel_pending_reply_keeps_explicit_reminder(self):
        await self.accept("30分钟后提醒我喝水")
        runtime = self.plugin.services.runtime
        runtime.schedule_retry(self.session, self.now, attempts=1)
        self.now += 1
        event = Event(str(self.now))
        event.created_at = self.now
        event.unified_msg_origin = self.session
        event.message_str = "取消回复"
        stopped = []
        event.stop_event = lambda: stopped.append(True)
        await self.plugin.attention.attention_gate(event)
        self.assertEqual(stopped, [True])
        self.assertEqual(runtime.store.get(self.session).next_retry_at, 0)
        await self.tick(1800)
        self.assertEqual(len(self.sent), 1)
        self.assertIn("喝水", self.sent[0][1])

    async def test_no_group_or_expired_or_unknown_request(self):
        await self.accept("明天问问我考试怎么样", private=False)
        await self.tick(86401)
        await self.accept("2小时后提醒我去取快递")
        await self.tick(7200 + 86401)
        await self.accept("2小时后提醒我去取快递，后面还有别的要求")
        await self.tick(7200)
        self.assertEqual(self.sent, [])

    async def test_restart_ordinary_turn_and_out_of_order_deadlines(self):
        await self.accept("3小时后提醒我交作业")
        self.now += 10
        await self.accept("30分钟后提醒我喝水")
        self.now += 10
        await self.accept("今天作业还没有完成，换个话题聊吧")
        await self.plugin.stop()
        await self.plugin.start()
        self.plugin.actions.message_factory = str
        await self.tick(1790)
        self.assertEqual(len(self.sent), 1)
        self.assertIn("喝水", self.sent[0][1])
        await self.tick(9000)
        await self.tick(4000)
        self.assertEqual(len(self.sent), 2)
        self.assertIn("交作业", self.sent[1][1])

    async def test_selective_cancel_completion_and_same_topic_reschedule(self):
        for text in ("30分钟后提醒我面试", "30分钟后提醒我喝水", "1小时后提醒我交作业",
                     "取消面试提醒", "我喝完水了", "3小时后提醒我交作业"):
            await self.accept(text)
            self.now += 10
        await self.tick(4000)
        self.assertEqual(self.sent, [])
        await self.tick(6800)
        await self.tick(4000)
        self.assertEqual(len(self.sent), 1)
        self.assertIn("交作业", self.sent[0][1])

    async def test_decline_one_check_in_preserves_concrete_reminder_when_disabled(self):
        for text in ("两小时后提醒我交作业", "一小时后问问我考试"):
            await self.accept(text)
            self.now += 10
        self.plugin.cfg["proactive_enabled"] = False
        await self.accept("这件事别再问了")
        self.plugin.cfg["proactive_enabled"] = True
        await self.plugin.stop()
        await self.plugin.start()
        self.plugin.actions.message_factory = str
        await self.tick(3600)
        self.assertEqual(self.sent, [])
        await self.tick(3600)
        self.assertEqual(len(self.sent), 1)
        self.assertIn("交作业", self.sent[0][1])

    async def test_ambiguous_refusal_does_not_guess_which_check_in(self):
        for text in ("一小时后问问我考试", "两小时后问问我面试", "这件事别再问了"):
            await self.accept(text)
            self.now += 10
        queue = self.plugin.store.runtime_state.get(self.session)["followup_due"]
        self.assertEqual(len(queue), 2)
        await self.accept("这件事别再问了，面试的事要保密")
        queue = self.plugin.store.runtime_state.get(self.session)["followup_due"]
        self.assertEqual(len(queue), 1)

    async def test_postponement_preserves_separate_check_in_through_restart(self):
        for text in ("一小时后问问我考试", "两个小时后问问我面试", "考试延期了"):
            await self.accept(text)
            self.now += 10
        await self.plugin.stop()
        await self.plugin.start()
        self.plugin.actions.message_factory = str
        await self.tick(3600)
        self.assertEqual(self.sent, [])
        await self.tick(3600)
        self.assertEqual(len(self.sent), 1)
        self.assertIn("面试", self.sent[0][1])
        self.assertNotIn("考试", self.sent[0][1])

    async def test_cancel_all_does_not_revive_pending_items(self):
        for text in ("1小时后提醒我喝水", "2小时后提醒我面试", "取消全部提醒"):
            await self.accept(text)
            self.now += 10
        await self.tick(8000)
        await self.tick(4000)
        self.assertEqual(self.sent, [])

    async def test_expired_head_does_not_discard_later_item(self):
        await self.accept("30分钟后提醒我面试")
        self.now += 10
        await self.accept("2天后提醒我喝水")
        await self.tick(90000)
        await self.tick(82800)
        self.assertEqual(len(self.sent), 1)
        self.assertIn("喝水", self.sent[0][1])

    async def test_legacy_single_deadline_survives_restart_without_queue_field(self):
        await self.accept("30分钟后提醒我喝水")
        repo = self.plugin.store.runtime_state
        payload = repo.get(self.session)
        self.assertNotIn("喝水", str(payload.pop("followup_due")))
        repo.put(self.session, payload)
        await self.plugin.stop()
        await self.plugin.start()
        self.plugin.actions.message_factory = str
        await self.tick(1800)
        self.assertEqual(len(self.sent), 1)
        self.assertIn("喝水", self.sent[0][1])

    async def test_exhausted_delivery_attempts_do_not_block_other_topics(self):
        await self.accept("30分钟后提醒我面试")
        self.now += 10
        await self.accept("4小时后提醒我喝水")
        failed = AsyncMock(return_value=False)
        with patch.object(self.plugin.actions.context, "send_message", failed):
            await self.tick(1800)
            await self.tick(3600)
            await self.tick(3600)
            await self.tick(3600)
        self.assertEqual(failed.await_count, 3)
        await self.tick(1800)
        self.assertEqual(len(self.sent), 1)
        self.assertIn("喝水", self.sent[0][1])

    async def test_cancel_while_disabled_and_preserve_other_item(self):
        await self.accept("1小时后提醒我面试")
        self.now += 10
        await self.accept("3小时后提醒我答辩")
        self.now += 10
        self.plugin.cfg["proactive_enabled"] = False
        await self.accept("取消面试提醒，答辩照旧")
        self.plugin.cfg["proactive_enabled"] = True
        await self.tick(3600)
        self.assertEqual(self.sent, [])
        await self.tick(7200)
        self.assertEqual(len(self.sent), 1)
        self.assertIn("答辩", self.sent[0][1])

    async def test_negative_cancellation_and_completion_questions_keep_both_items(self):
        for text in ("1小时后提醒我面试", "3小时后提醒我考试", "不要取消面试提醒", "别取消考试提醒",
                     "面试结束了吗", "没有取消提醒", "考试没有取消", "我没考完"):
            await self.accept(text)
            self.now += 10
        await self.tick(3600)
        await self.tick(7200)
        self.assertEqual(len(self.sent), 2)
        self.assertIn("面试", self.sent[0][1])
        self.assertIn("考试", self.sent[1][1])
