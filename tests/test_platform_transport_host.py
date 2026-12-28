"""Drive AstrBot's actual platform codecs against local HTTP and passive reply buffers."""
from __future__ import annotations

import asyncio
import json
import logging
from pathlib import Path
import re
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch

import test_webui_host as host

PEER = "12345"


@unittest.skipIf(host.Main is None, "Install AstrBot 4.30.5 to exercise platform transports")
class TransportTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        from aiohttp import web
        from aiohttp.test_utils import TestServer

        self.addCleanup(logging.disable, logging.root.manager.disable)
        logging.disable(logging.CRITICAL)
        metrics = patch("astrbot.core.platform.astr_message_event.Metric.upload", new=AsyncMock())
        metrics.start()
        self.addCleanup(metrics.stop)
        self.reject = self.tool_status = False
        self.out = []
        self.queue = asyncio.Queue()
        app = web.Application()
        app.router.add_post("/{path:.*}", self.receive)
        self.server = TestServer(app, host="127.0.0.1")
        await self.server.start_server()
        self.addAsyncCleanup(self.server.close)
        self.url = str(self.server.make_url("/")).rstrip("/")
        self.case = host.HostTests()
        await self.case.asyncSetUp()
        self.addAsyncCleanup(self.case.asyncTearDown)
        from astrbot.core.config.astrbot_config import AstrBotConfig

        await self.case.plugin.terminate()
        path = Path(self.case.temp.name)
        cfg = AstrBotConfig(str(path / "plugin.json"), default_config={
            "db_path": str(path / "memory.db"), "owner_umo": "",
        })
        self.case.plugin = host.Main(self.case.context, cfg)
        await self.case.plugin.initialize()

    async def receive(self, request):
        from aiohttp import web

        if request.path.endswith("/getMe"):
            return web.json_response({"ok": True, "result": {
                "id": 99, "is_bot": True, "first_name": "Test", "username": "fixture_bot"}})
        if request.path.endswith("/sendMessageDraft"):
            return web.json_response({"ok": True, "result": True})
        if request.path.endswith("/sendMessage"):
            data = await request.post()
            if data["chat_id"] != PEER:
                raise web.HTTPBadRequest()
            if self.reject:
                return web.json_response({"ok": False, "error_code": 403, "description": "Forbidden"}, status=403)
            self.out.append(data["text"])
            return web.json_response({"ok": True, "result": {
                "message_id": 0 if getattr(self, "invalid_id", False) else 100,
                "date": 1800000000, "chat": {"id": int(PEER), "type": "private"}}})
        data = await request.json()
        if request.path == f"/v2/users/{PEER}/messages" and data.get("stream"):
            text = data.get("content") or (data.get("markdown") or {}).get("content", "")
            self.out.append(text)
            if self.reject and data["stream"]["state"] == 10:
                return web.json_response({})
            return web.json_response({"id": "local"})
        if request.path == f"/v2/users/{PEER}/messages" and self.tool_status:
            self.out.append(data.get("content") or data["markdown"]["content"])
            return web.json_response({"id": "tool"})
        if request.path == f"/v2/users/{PEER}/messages" and data.get("msg_id") == str(len(self.out) + 1):
            if data.get("msg_type") != 0 or "markdown" in data:
                raise web.HTTPBadRequest()
            self.out.append(data["content"])
            return web.json_response({"id": "local"})
        if request.path == "/ilink/bot/sendmessage" and data["msg"]["to_user_id"] == PEER:
            self.out.append(data["msg"]["item_list"][0]["text_item"]["text"])
            return web.json_response({"ret": 0, "message_id": "local"})
        raise web.HTTPBadRequest()

    async def bind(self, make_event) -> None:
        bind = await make_event("绑定主人", 1)
        await self.case.plugin.attention_gate(bind)
        await self.case.plugin.buffer_message(bind)
        if hasattr(bind, "message_out"):
            self.out.extend(bind.message_out.pop("cached_xml", []))
        self.assertEqual(len(self.out), 1)
        # A delayed platform retry must not replace the code already shown to the user.
        replay = await make_event("绑定主人", 1)
        with patch.object(self.case.plugin, "clock", return_value=self.case.plugin.clock() + 16):
            await self.case.plugin.attention_gate(replay)
            await self.case.plugin.buffer_message(replay)
        self.assertTrue(replay.is_stopped())
        if hasattr(replay, "message_out"):
            self.assertFalse(bool(replay.message_out.get("cached_xml")))
        self.assertEqual(len(self.out), 1)
        self.assertTrue(all(word in self.out[0] for word in ("5 分钟", "管理员", "收发验收", "不要转发")))
        ticket = re.search(r"[0-9]{8}", self.out[0])
        self.assertIsNotNone(ticket)
        result = await self.case.request("bindOwner", "POST", {"code": ticket[0]})
        self.assertEqual(result.status_code, 200)
        self.assertEqual(self.case.plugin.owner_umo, bind.unified_msg_origin)

    async def check(self, make_event, name: str, command: str = "收发验收") -> None:
        """Round-trip the actual reply, then read the admin API using host authentication."""
        await self.bind(make_event)
        for n in (2, 3):
            event = await make_event(command, n)
            await self.case.plugin.attention_gate(event)
            await self.case.plugin.buffer_message(event)
            self.assertTrue(event.is_stopped())
            if hasattr(event, "message_out"):
                self.out.extend(event.message_out.pop("cached_xml", []))
            self.assertEqual(len(self.out), n)
            status = json.loads((await self.case.request("status")).body)
            result = status["ownerCheck"]
            self.assertEqual(result["name"], name)
            self.assertEqual((result["attempted"], result["accepted"], result["confirmed"]), (1, 1, n - 2))
            self.assertEqual(status["platformChecks"], [result])
            if n == 2:
                code = re.search(r"确认收到 ([0-9]{6})", self.out[1])
                self.assertIsNotNone(code)
                command = code[0]
                # The public-account transport may wrap the reply in XML.
                self.assertIn("\n" + command, self.out[1])
                for mid, text in enumerate((f"确认收到：{code[1]}", f"“{command}”"), 4):
                    mobile = await make_event(text, mid)
                    await self.case.plugin.attention_gate(mobile)
                    await self.case.plugin.buffer_message(mobile)
                    self.assertTrue(mobile.is_stopped())
                    self.assertIsNone(mobile.get_extra("_seekmemory_source_id"))
                    if hasattr(mobile, "message_out"):
                        self.assertFalse(mobile.message_out.get("cached_xml"))
                    self.assertEqual(len(self.out), 2)
                    pending = json.loads((await self.case.request("status")).body)
                    self.assertEqual(pending["ownerCheck"], result)
        self.assertTrue("已确认" in self.out[2])

    async def telegram(self):
        from telegram import Update
        from telegram.ext import ExtBot
        from telegram.request import HTTPXRequest
        from astrbot.core.platform.platform_metadata import PlatformMetadata
        from astrbot.core.platform.sources.telegram.tg_adapter import TelegramPlatformAdapter
        from astrbot.core.platform.sources.telegram.tg_event import TelegramPlatformEvent

        client = ExtBot(token="123:fixture", base_url=self.url + "/bot",
                        request=HTTPXRequest(httpx_kwargs={"trust_env": False}))
        await client.initialize()
        self.addAsyncCleanup(client.shutdown)
        adapter = object.__new__(TelegramPlatformAdapter)
        adapter.client = client

        async def event(text, n):
            update = Update.de_json({"update_id": n, "message": {
                "text": text, "message_id": n, "date": 1800000000,
                "chat": {"id": int(PEER), "type": "private"},
                "from": {"id": int(PEER), "first_name": "Demo", "is_bot": False}}}, client)
            msg = await adapter.convert_message(update, SimpleNamespace(bot=client))
            meta = PlatformMetadata("telegram", "", "instance")
            return TelegramPlatformEvent(msg.message_str, msg, meta, msg.session_id, client)

        return event

    async def test_telegram(self) -> None:
        await self.check(await self.telegram(), "Telegram", "/sm_check")

    async def test_telegram_rejected_receipt(self) -> None:
        make_event = await self.telegram()
        await self.bind(make_event)
        self.reject = True
        event = await make_event("/sm_check", 2)
        await self.case.plugin.attention_gate(event)
        await self.case.plugin.buffer_message(event)
        self.assertTrue(event.is_stopped())
        self.assertEqual(len(self.out), 1)
        status = json.loads((await self.case.request("status")).body)
        result = status["ownerCheck"]
        self.assertEqual((result["attempted"], result["accepted"], result["confirmed"]), (1, 0, 0))

    async def qq_event(self, webhook: bool):
        from aiohttp import ClientSession
        from botpy.message import C2CMessage
        from astrbot.core.platform.message_type import MessageType
        from astrbot.core.platform.platform_metadata import PlatformMetadata
        from astrbot.core.platform.sources.qqofficial.qqofficial_platform_adapter import QQOfficialPlatformAdapter
        from astrbot.core.platform.sources.qqofficial.qqofficial_message_event import QQOfficialMessageEvent
        from astrbot.core.platform.sources.qqofficial_webhook.qo_webhook_event import QQOfficialWebhookMessageEvent

        async def request(route, **kwargs):
            async with ClientSession() as client:
                path = route.path.format_map(route.parameters)
                async with client.request(route.method, self.url + path, **kwargs) as response:
                    response.raise_for_status()
                    return await response.json()

        api = SimpleNamespace(_http=SimpleNamespace(request=request))
        kind = QQOfficialWebhookMessageEvent if webhook else QQOfficialMessageEvent
        name = "qq_official_webhook" if webhook else "qq_official"

        async def event(text, n):
            raw = C2CMessage(api, "", {"id": str(n), "author": {"user_openid": PEER}, "content": text})
            msg = await QQOfficialPlatformAdapter._parse_from_qqofficial(raw, MessageType.FRIEND_MESSAGE)
            msg.session_id = msg.sender.user_id
            return kind(msg.message_str, msg, PlatformMetadata(name, "", "instance"),
                        msg.session_id, SimpleNamespace(api=api))

        return event

    async def qq(self, webhook: bool) -> None:
        await self.check(await self.qq_event(webhook), "QQ 官方机器人")

    async def test_qq(self) -> None:
        await self.qq(False)

    async def test_qq_webhook(self) -> None:
        await self.qq(True)

    async def test_weixin_oc(self) -> None:
        from astrbot.core.platform.sources.weixin_oc.weixin_oc_adapter import WeixinOCAdapter

        adapter = WeixinOCAdapter({"id": "instance", "weixin_oc_token": "fixture",
                                   "weixin_oc_base_url": self.url}, {}, self.queue)
        self.addAsyncCleanup(adapter.client.close)

        async def event(text, n):
            await adapter._handle_inbound_message({
                "message_id": str(n), "context_token": "test", "from_user_id": PEER,
                "item_list": [{"type": 1, "text_item": {"text": text}}]})
            return self.queue.get_nowait()

        await self.check(event, "微信")

    async def test_weixin_official_account(self) -> None:
        from wechatpy import parse_message
        from astrbot.core.platform.sources.weixin_official_account.weixin_offacc_adapter import (
            WeixinOfficialAccountPlatformAdapter,
        )

        adapter = object.__new__(WeixinOfficialAccountPlatformAdapter)
        adapter.config = {"id": "instance"}
        adapter.active_send_mode = False
        adapter.client = None
        adapter.user_buffer = {PEER: {}}
        adapter._event_queue = self.queue

        async def event(text, n):
            msg = parse_message(f"<xml><FromUserName>{PEER}</FromUserName><ToUserName>bot</ToUserName>"
                                f"<MsgType>text</MsgType><MsgId>{n}</MsgId><CreateTime>1800000000</CreateTime>"
                                f"<Content>{text}</Content></xml>")
            await adapter.convert_message(msg)
            return self.queue.get_nowait()

        await self.check(event, "微信")

    async def test_stream_delivery(self):
        number = 20
        for platform in ("telegram", "qq", "webhook"):
            for scenario in ("normal", "取消回复", "reject", "late", *DISPLAY_CASES):
                with self.subTest(platform=platform, scenario=scenario):
                    await self.verify_stream(platform, scenario, number)
                number += 2

    async def test_stream_unconfirmed_when_telegram_lacks_a_final_message_id(self):
        self.invalid_id = True
        await self.verify_stream("telegram", "missing-id", 1)

    async def test_stream_requests_normal_delivery_for_unknown_transport(self):
        await self.case.restart_plugin(runtime_gate_enabled=True, open_to="everyone", proactive_enabled=False)
        make = await self.telegram()
        event = await make("早上好", 1)
        event.send_streaming = AsyncMock()
        await self.case.plugin.attention_gate(event)
        await self.case.plugin.buffer_message(event)
        self.assertIs(event.get_extra("enable_streaming"), False)
        event.send_streaming.assert_not_called()

    async def verify_stream(self, platform: str, scenario: str, number: int):
        """Actual RespondStage and HTTP clients. Do not simulate after_message_sent."""
        from astrbot.core.message.message_event_result import MessageChain, MessageEventResult, ResultContentType
        from astrbot.core.pipeline.respond.stage import RespondStage
        from telegram.error import Forbidden

        await self.case.restart_plugin(runtime_gate_enabled=True, open_to="everyone", proactive_enabled=False)
        plugin = self.case.plugin
        make = await self.telegram() if platform == "telegram" else await self.qq_event(platform == "webhook")
        self.reject = scenario in ("reject", "reasoning-reject")
        self.tool_status = scenario.startswith("tool")
        self.out.clear()
        event = await make("几点出门", number)
        await plugin.attention_gate(event)
        state = plugin.services.runtime.store
        prior = state.get(event.unified_msg_origin).read_through_seq
        if scenario in RACES:
            later = await make(scenario, number + 1)
            await plugin.attention_gate(later)
        await plugin.buffer_message(event)
        cursor = event.get_extra("_seekmemory_read_through_seq")
        self.assertIsNotNone(cursor)
        first, last = "明天", "上午"
        if scenario == "padding":
            first, last = "  明天 ", "上午  "
        if scenario == "newline":
            last += "\n"
        answer = SimpleNamespace(role="assistant", completion_text=last if scenario.startswith("tool-final") else first + last)

        async def chunks():
            if scenario.startswith("reasoning"):
                # A visible thought is never part of the assistant Source.
                yield MessageChain(type="reasoning").message(
                    "明天" if scenario == "reasoning-substitution" else "思考中")
            if scenario != "reasoning-substitution":
                yield MessageChain().message(first)
            if self.tool_status:
                yield MessageChain(chain=[], type="break")
                await event.send(MessageChain(type="tool_call").message("查询中"))
                if scenario == "tool-final-reasoning":
                    yield MessageChain(type="reasoning").message("思考中")
                if scenario == "tool-reject":
                    self.reject = True
            if scenario in ("cancel", "tool-cancel"):
                await plugin.attention_gate(await make("取消回复", number + 1))
            if scenario == "failure":
                raise OSError("synthetic upstream failure")
            if scenario != "late":
                await plugin.capture_reply(event, answer)
            if scenario in ("mismatch", "tool-mismatch", "tool-final-mismatch"):
                last_part = "下午"
            elif scenario == "interior-space":
                last_part = " 上午"
            else:
                last_part = last
            if scenario == "tool-final-substitution":
                yield MessageChain(type="reasoning").message(last_part)
            else:
                yield MessageChain().message(last_part)

        stage = RespondStage()
        stage.config = {}
        event.set_result(MessageEventResult().set_result_content_type(
            ResultContentType.STREAMING_RESULT).set_async_stream(chunks()))
        try:
            await stage.process(event)
        except Forbidden:
            self.assertTrue(platform == "telegram" and self.reject)
        except OSError:
            self.assertEqual(scenario, "failure")
        if scenario == "late":
            await plugin.capture_reply(event, answer)
        event.set_result(MessageEventResult().message(answer.completion_text).set_result_content_type(
            ResultContentType.STREAMING_FINISH))
        await stage.process(event)
        await plugin.capture_reply(event, answer)  # late duplicate must never revive an interrupted reply
        success = scenario in ("normal", "late", "padding", "newline", "tool", "reasoning",
                               "tool-final", "tool-final-reasoning")
        sent = "".join(self.out).strip()
        if success:
            expected = answer.completion_text.strip()
            if self.tool_status:
                self.assertIn("查询中", sent)
                sent = sent.replace("查询中", "").replace("\n", "")
            if scenario in ("reasoning", "tool-final-reasoning"):
                self.assertIn("思考中", sent)
                sent = sent.replace("思考中", "")
            self.assertEqual(sent.strip(), (first + last).strip())
        if scenario in RACES:
            self.assertFalse(sent)
        if scenario in ("failure", "cancel", "tool-cancel"):
            self.assertNotIn("上午", sent)
        self.assertEqual(state.get(event.unified_msg_origin).read_through_seq,
                         cursor if success else prior)
        self.assertEqual(bool(event.get_extra("_seekmemory_assistant_source_id")), success)
        if success:
            key = event.get_extra("_seekmemory_assistant_source_id")
            self.assertEqual(plugin.store.sources.sources_by_ids([key])[key].text, expected)
        self.assertIsNone(event.get_extra("_seekmemory_pending_reply"))
        self.assertIsNone(event.get_extra("_seekmemory_send_action"))


RACES = ("取消回复", "暂停回复", "不要回复", "我还没说完", "改到后天")
DISPLAY_CASES = ("newline", "padding", "tool", "reasoning", "interior-space", "reasoning-substitution",
                 "tool-mismatch", "reasoning-reject", "tool-reject", "tool-cancel",
                 "tool-final", "tool-final-reasoning", "tool-final-mismatch", "tool-final-substitution")
