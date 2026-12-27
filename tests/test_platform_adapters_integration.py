"""Exercise the real plugin with simulated AstrBot private messages and transports."""

import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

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
