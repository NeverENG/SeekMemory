"""End-to-end check command privacy and races through production hooks and SQLite."""

from __future__ import annotations

import re
import unittest
from types import SimpleNamespace

from benchmarks.platform_adapters import ACCOUNT, QQ, TG, WEBHOOK, WX, sdk_event
import test_proactive_followup_integration as fixture


class PlatformChecksTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        await fixture.FollowupTest.asyncSetUp(self)
        self.hooks = self.plugin.hooks
        self.session = self.event("收发验收").unified_msg_origin
        self.plugin.cfg["owner_umo"] = self.session

    def event(self, text, mid="101"):
        event = sdk_event(fixture, "", QQ, text, self.now)
        event.message_obj.message_id = mid
        return event

    async def deliver(self, event):
        await self.plugin.attention.attention_gate(event)
        event.stop_event.assert_not_called()
        await self.hooks.buffer_message(event)
        event.stop_event.assert_called_once()
        self.assertIsNone(event.get_extra("_seekmemory_source_id"))
        self.assertFalse(self.sent)
        self.provider.assert_not_awaited()

    async def issue(self, mid="101"):
        event = self.event("/sm_check", mid)
        await self.deliver(event)
        event.send.assert_awaited_once()
        return re.search(r"确认收到 ([0-9]{6})", event.send.await_args.args[0])[1]

    async def test_confirmation_and_late_host_callbacks_never_become_memory(self):
        code = await self.issue()
        expected = dict(name="QQ 官方机器人", attempted=1, accepted=1, confirmed=0, lastAttempt=self.now)
        self.assertEqual(self.hooks.platform_checks(), [expected])
        self.assertEqual(self.hooks.owner_check(), expected)
        malformed = self.event(f"确认收到 {code}。", "102")
        await self.deliver(malformed)
        malformed.send.assert_not_awaited()
        self.assertEqual(self.hooks.owner_check(), expected)
        ack = self.event(f"确认收到 {code}", "103")
        await self.deliver(ack)
        await self.hooks.capture_reply(ack, SimpleNamespace(completion_text="private"))
        await self.hooks.record_delivery(ack)
        self.assertEqual(self.hooks.owner_check(), dict(expected, confirmed=1))
        self.assertEqual(self.hooks.platform_activity(), [])
        self.assertEqual(self.plugin.store.sources.session_sources(
            self.session, since="2000-01-01T00:00:00+00:00", limit=10), [])

    async def test_mobile_receipt_formats_stay_private_without_confirming(self):
        code = await self.issue()
        variants = (f"确认收到　{code}", f"确认收到：{code}", f"/sm_ack\t{code}",
                    f"确认收到 {code[:3]} {code[3:]}", "确认收到 １２３４５６。")
        for index, text in enumerate(variants):
            with self.subTest(variant=index):
                event = self.event(text, str(200 + index))
                await self.deliver(event)
                event.send.assert_not_awaited()
                await self.hooks.capture_reply(event, SimpleNamespace(completion_text="private"))
                await self.hooks.record_delivery(event)
                self.assertEqual(self.hooks.owner_check()["confirmed"], 0)
        self.assertEqual(self.plugin.store.sources.session_sources(
            self.session, since="2000-01-01T00:00:00+00:00", limit=20), [])
        await self.deliver(self.event(f"确认收到 {code}", "300"))
        self.assertEqual(self.hooks.owner_check()["confirmed"], 1)

    async def test_mobile_receipt_isolation_across_adapters(self):
        for index, name in enumerate((QQ, WEBHOOK, TG, WX, ACCOUNT)):
            with self.subTest(platform=name):
                event = sdk_event(fixture, "", name, "/sm ack：１２３ ４５６", self.now)
                event.message_obj.message_id = str(400 + index)
                self.plugin.cfg["owner_umo"] = event.unified_msg_origin
                await self.deliver(event)
                event.send.assert_not_awaited()
                self.assertEqual(self.hooks.platform_checks(), [])

    async def test_pasted_receipts_are_private_but_only_the_command_line_confirms(self):
        event = self.event("收发验收")
        await self.deliver(event)
        receipt = event.send.await_args.args[0]
        command = receipt.splitlines()[-1]
        self.assertRegex(command, r"^确认收到 [0-9]{6}$")
        for i, text in enumerate((receipt, f"“{command}”", f"「{command}」", f'"{command}"',
                                  f"`{command}`", f"『{command}』", receipt.replace("\n", " "),
                                  f"“{command}”。", f"「{receipt}」")):
            pasted = self.event(text, str(700 + i))
            await self.deliver(pasted)
            await self.hooks.capture_reply(pasted, SimpleNamespace(completion_text="private"))
            await self.hooks.record_delivery(pasted)
            pasted.send.assert_not_awaited()
            self.assertEqual(self.hooks.owner_check()["confirmed"], 0)
        self.assertEqual(self.plugin.store.sources.session_sources(
            self.session, since="2000-01-01T00:00:00+00:00", limit=20), [])
        await self.deliver(self.event(command, "800"))
        self.assertEqual(self.hooks.owner_check()["confirmed"], 1)

    async def test_receipt_words_with_ordinary_text_remain_conversation(self):
        for index, text in enumerate(("确认收到 123 元了", "确认收到：周五出发", "我已确认收到 123456",
                                      "他说「确认收到 123456」", "“确认收到 123 元”")):
            event = self.event(text, str(500 + index))
            await self.hooks.buffer_message(event)
            event.stop_event.assert_not_called()
            self.assertIsNotNone(event.get_extra("_seekmemory_source_id"))

    async def test_reentrant_ack_cannot_confirm_a_pending_or_failed_send(self):
        start = self.event("收发验收")

        pending = []

        async def failed(body):
            ack = self.event(re.search("确认收到 [0-9]{6}", body)[0], "102")
            await self.deliver(ack)
            pending.append((self.hooks.owner_check(), ack.send.await_count))
            return False

        start.send.side_effect = failed
        await self.deliver(start)
        start.send.assert_awaited_once()
        expected = dict(name="QQ 官方机器人", attempted=1, accepted=0, confirmed=0, lastAttempt=self.now)
        self.assertEqual(pending, [(expected, 0)])
        self.assertEqual(self.hooks.owner_check(), expected)

    async def test_failed_chain_creation_is_not_an_sdk_attempt(self):
        def broken(text):
            raise ValueError

        self.plugin.actions.message_factory = broken
        event = self.event("收发验收")
        await self.deliver(event)
        event.send.assert_not_awaited()
        self.assertIsNone(self.hooks.owner_check())
        self.assertEqual(self.hooks.platform_checks(), [])

    async def test_new_attempt_resets_owner_status_and_replayed_start_is_silent(self):
        code = await self.issue()
        await self.deliver(self.event("/sm_ack " + code, "102"))
        self.assertEqual(self.hooks.owner_check()["confirmed"], 1)
        self.now += 14
        await self.deliver(self.event("收发验收", "103"))
        self.now += 1
        await self.deliver(self.event("收发验收", "101"))
        self.assertEqual(self.hooks.platform_checks()[0]["attempted"], 1)
        await self.issue("104")
        self.assertEqual(self.hooks.owner_check()["confirmed"], 0)
        self.assertEqual(self.hooks.platform_checks()[0]["confirmed"], 1)
        self.now += 285
        self.assertEqual(self.hooks.platform_checks()[0]["confirmed"], 0)
        self.now += 15
        self.assertEqual(self.hooks.platform_checks(), [])

    async def test_three_wrong_confirmations_require_a_new_check(self):
        code = await self.issue()
        wrong = f"{(int(code) + 1) % 1_000_000:06d}"
        for mid in ("102", "103", "104"):
            await self.deliver(self.event("/sm ack " + wrong, mid))
        await self.deliver(self.event("/sm ack " + code, "105"))
        self.assertEqual(self.hooks.owner_check()["confirmed"], 0)
