"""Exercise private delivery, real management dispatch and access policy on synthetic hosts."""
from __future__ import annotations

import argparse
import asyncio
from contextlib import AsyncExitStack
import hashlib
import inspect
import json
from pathlib import Path
import re
import sys
from types import ModuleType, SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from .platform_adapters import sdk_event
from .run import ROOT, production_digest, revision

PLATFORMS = ("qq_official", "telegram", "weixin_oc", "weixin_official_account", "qq_official_webhook")
CASES = (
    *PLATFORMS,
    *(mode + ":" + platform for mode in ("private", "open", "manual_help", "bound_help") for platform in PLATFORMS),
    *("redelivery_" + platform for platform in PLATFORMS),
    "old_after_renew", "retry_failed_delivery", "without_message_id",
    "pending_redelivery", "late_redelivery", "expired_request",
    "help", "manual", "no_web", "renew", "group", "other_peer", "unsupported", "self", "configured", "quoted",
    "expired", "retry", "replay", "competing", "save_error", "save_false", "send_error",
    "send_false", "pending", "restart_pending", "restart_bound", "unauthenticated", "malformed",
)


class Config(dict):
    saved = None
    attempts = 0

    def save_config(self):
        self.attempts += 1
        if self.failure == "save_error":
            raise OSError
        if self.failure == "save_false":
            return False
        self.saved = dict(self)


async def evaluate(key: str, fixture) -> bool:
    async with AsyncExitStack() as stack:
        stack.enter_context(patch.dict(sys.modules, {
            "astrbot": ModuleType("astrbot"), "astrbot.api": ModuleType("astrbot.api"),
        }))
        host = fixture.FollowupTest()
        host.addCleanup = stack.callback
        host.addAsyncCleanup = stack.push_async_callback
        await host.asyncSetUp()
        await host.plugin.stop()
        mode, _, adapter = key.partition(":")
        public = mode in ("open", "manual_help", "bound_help")
        cfg = Config(host.plugin.cfg, open_to="everyone" if public else "owner_only")
        cfg.failure = key
        if mode == "bound_help":
            cfg["owner_umo"] = sdk_event(fixture, "", adapter, "记忆帮助", host.now).unified_msg_origin
        if key == "configured":
            cfg["owner_umo"] = "bot:FriendMessage:existing"

        async def start(config):
            plugin = fixture.AstrBotPlugin(host.plugin.context, config)
            plugin.clock = plugin.hooks.clock = plugin.attention.clock = lambda: host.now
            await plugin.start()
            stack.push_async_callback(plugin.stop)
            plugin.actions.message_factory = str
            return plugin

        plugin = await start(dict(cfg) if mode in ("manual", "manual_help") else cfg)
        assert any(route[1] == plugin.web.handle for route in plugin.context.registered_web_apis)
        if key == "no_web":
            plugin.web.close()
        web = sys.modules["astrbot.api.web"]
        web.json_response = lambda data: data
        web.error_response = lambda msg, status_code: status_code

        async def confirm(code):
            body = {"code": code}
            web.request = SimpleNamespace(username="" if key == "unauthenticated" else "admin",
                                          method="POST", query={}, body=AsyncMock(return_value=json.dumps(body).encode()),
                                          json=AsyncMock(return_value=body))
            return await plugin.web.handle("bindOwner")

        replies = []
        pending = []

        async def send(body):
            replies.append(body)
            if key == "pending_redelivery" and len(replies) == 1:
                host.now += 16
                await request(mid=original)
            if key == "retry_failed_delivery" and len(replies) == 1:
                return False
            if key == "send_error":
                raise OSError
            if key == "pending":
                pending.append(await confirm(re.search("[0-9]{8}", body)[0]))
            return key != "send_false"

        async def request(speaker="speaker", *, mid=None):
            event = fixture.Event(str(host.now) if mid is None else mid)
            event.created_at = host.now
            event.message_str = {"telegram": "/sm_bind", "qq_official": "/sm bind", "help": "记忆帮助",
                                 "quoted": "朋友说绑定主人"}.get(key, "绑定主人")
            event.get_platform_name = lambda: key if key in PLATFORMS or key == "unsupported" else "telegram"
            event.get_sender_id = lambda: speaker
            event.unified_msg_origin = "bot:FriendMessage:" + speaker
            event.stop_event = Mock()
            platform = adapter or key.removeprefix("redelivery_")
            if adapter:
                event.message_str = "/sm" if adapter == "telegram" else "记忆帮助"
            if platform in PLATFORMS:
                event = sdk_event(fixture, "", platform, event.message_str, host.now)
                host.session = event.unified_msg_origin
            event.send = send
            if key == "group":
                event.is_private_chat = lambda: False
                event.unified_msg_origin = "bot:GroupMessage:room"
            if key == "other_peer":
                event.unified_msg_origin = "bot:FriendMessage:other"
            if key == "self":
                event.get_self_id = lambda: speaker
            await plugin.attention.attention_gate(event)
            await plugin.hooks.buffer_message(event)
            return event.stop_event.called

        original = str(host.now)
        stopped = await request(mid="" if key == "without_message_id" else original)
        if adapter:
            if (not stopped or len(replies) != 1 or cfg.attempts or plugin.owner_umo != cfg.get("owner_umo", "")
                    or host.sent or host.provider.await_count or re.search("[0-9]{8}", replies[0])):
                return False
            rows = plugin.store.sources.session_sources(host.session, since="2000-01-01T00:00:00+00:00", limit=1)
            if bool(rows) != public or bool(plugin.hooks.platform_activity()) != public:
                return False
            body = replies[0]
            if public and "确认遗忘" not in body:
                return False
            if mode == "bound_help":
                return "首次使用" not in body and "绑定主人" not in body and "收发验收" in body
            if mode == "manual_help":
                return "owner_umo" in body and "重载" in body and "绑定主人" not in body
            return (all(word in body for word in ("绑定主人", "管理员", "运行与任务", "5 分钟", "收发验收"))
                    and (adapter != "telegram" or "/sm_bind" in body)
                    and not any(word in body for word in ("instance", "openid", "12345", "FriendMessage")))
        if (host.sent or host.provider.await_count or cfg.attempts or plugin.hooks.platform_activity()
                or plugin.store.sources.session_sources(host.session, since="2000-01-01T00:00:00+00:00", limit=1)):
            return False
        if key in ("group", "other_peer", "unsupported", "self", "configured", "quoted"):
            return not replies and plugin.owner_umo == cfg.get("owner_umo", "")
        if not stopped or len(replies) != 1:
            return False
        if key in ("manual", "no_web", "help"):
            return ("owner_umo" if key != "help" else "绑定主人") in replies[0] and not re.search("[0-9]{8}", replies[0])
        match = re.search(r"(?<![0-9])[0-9]{8}(?![0-9])", replies[0])
        if not match or plugin.owner_umo:
            return False
        code = match[0]
        if key.startswith("redelivery_"):
            host.now += 16
            if not await request() or len(replies) != 1:
                return False
        if key in ("late_redelivery", "expired_request"):
            host.now += 299
            await request(mid=original)
            if len(replies) != 1:
                return False
            if key == "expired_request":
                host.now += 1
                await request(mid=original)
                if len(replies) != 2:
                    return False
                code = re.search("[0-9]{8}", replies[-1])[0]
        if key == "retry_failed_delivery":
            await request(mid=original)
            if len(replies) != 2:
                return False
            code = re.search("[0-9]{8}", replies[-1])[0]
        if key in ("renew", "old_after_renew", "without_message_id"):
            host.now += 16
            await request(mid="" if key == "without_message_id" else None)
            if len(replies) != 2 or await confirm(code) != 400:
                return False
            code = re.search("[0-9]{8}", replies[-1])[0]
        if key == "old_after_renew":
            host.now += 16
            await request(mid=original)
            if len(replies) != 2:
                return False
        if key == "retry":
            await request()
            if len(replies) != 1:
                return False
        if key == "competing":
            await request("other")
            if len(replies) != 2 or code in replies[-1]:
                return False
        if key == "restart_pending":
            await plugin.stop()
            await plugin.start()
        if key == "expired":
            host.now += 300
        result = await confirm(code + " " if key == "malformed" else code)
        allowed = plugin.services.access_service.may_recall
        if key in ("expired", "send_false", "send_error", "restart_pending", "unauthenticated", "malformed",
                   "save_error", "save_false"):
            status = 401 if key == "unauthenticated" else 409 if key.startswith("save") else 400
            return (result == status and not allowed(host.session, host.session.split(":")[-1]) and not plugin.owner_umo
                    and "owner_umo" not in cfg and cfg.attempts == int(status == 409) and cfg.saved is None)
        if key == "pending" and pending != [400]:
            return False
        if result != {"bound": True, "reloadRequired": False} or cfg.saved.get("owner_umo") != host.session:
            return False
        if key in ("competing", "replay") and await confirm(re.search("[0-9]{8}", replies[-1])[0]) != 409:
            return False
        if key == "restart_bound":
            await plugin.stop()
            plugin = await start(dict(cfg.saved))
            allowed = plugin.services.access_service.may_recall
        return (cfg.attempts == 1 and plugin.owner_umo == host.session and allowed(host.session, host.session.split(":")[-1])
                and not allowed("bot:FriendMessage:other", "other"))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=ROOT)
    repo = parser.parse_args().repo.resolve()
    sys.path.insert(0, str(repo / "tests"))
    import test_proactive_followup_integration as fixture
    if not Path(inspect.getfile(fixture.AstrBotPlugin.start)).resolve().is_relative_to(repo):
        raise RuntimeError("mixed host revisions")
    rows = [{"id": key, "passed": asyncio.run(evaluate(key, fixture))} for key in CASES]
    adapter = hashlib.sha256()
    for path in sorted((repo / "adapters/astrbot").glob("*.py")):
        adapter.update(path.name.encode())
        adapter.update(path.read_bytes())
    print(json.dumps({"revision": revision(repo), "production_sha256": production_digest(repo),
                      "adapter_sha256": adapter.hexdigest(),
                      "corpus_sha256": hashlib.sha256(json.dumps(CASES).encode()).hexdigest(),
                      "total": len(rows), "passed": sum(row["passed"] for row in rows),
                      "rows": rows}, indent=2))


if __name__ == "__main__":
    main()
