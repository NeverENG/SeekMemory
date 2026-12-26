"""Production AstrBot wiring and SQLite, synthetic chat events and an offline sender."""

from __future__ import annotations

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

    async def test_no_group_or_expired_or_unknown_request(self):
        await self.accept("明天问问我考试怎么样", private=False)
        await self.tick(86401)
        await self.accept("2小时后提醒我去取快递")
        await self.tick(7200 + 86401)
        await self.accept("2小时后提醒我去取快递，后面还有别的要求")
        await self.tick(7200)
        self.assertEqual(self.sent, [])
