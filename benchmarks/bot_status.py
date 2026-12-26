"""Exercise the same private commands with real plugin wiring and simulated transports."""

import argparse
import asyncio
from contextlib import AsyncExitStack
import hashlib
import inspect
import json
from pathlib import Path
import sys
from unittest.mock import AsyncMock, Mock

from .run import ROOT, production_digest, revision

SUMMARY = "查看陪伴状态"
MONITOR = "查看平台状态"
CASES = (
    ("qq_event", "qq_official", SUMMARY, ("QQ 官方机器人", "好感度", "最近 7 天")),
    ("telegram", "telegram", SUMMARY, ("Telegram", "好感度", "最近 7 天")),
    ("wechat", "weixin", SUMMARY, ("微信", "好感度", "最近 7 天")),
    ("other", "account-SECRET", SUMMARY, ("其他平台", "证据不足")),
    ("help", "discord", "记忆帮助", (SUMMARY, "确认遗忘")),
    ("usage", "qq_official", "查看我的使用情况", ("最近 7 天", "1 条输入")),
    ("disabled", "telegram", "查看我的好感度", ("已关闭",)),
    ("owner", "qq_official", MONITOR, ("QQ 官方机器人", "Telegram", "输入")),
    ("nonowner", "telegram", MONITOR, ("仅主人",)),
    ("fallback", "telegram", SUMMARY, ("最近 7 天",)),
    ("failed_send", "qq_official", SUMMARY, ("好感度",)),
    ("replay", "qq_official", SUMMARY, ("好感度",)),
    ("group", "telegram", SUMMARY, ()),
    ("misrouted", "wechat", SUMMARY, ()),
    ("quote", "qq_official", "朋友说查看陪伴状态", ()),
    ("mixed", "discord", "查看陪伴状态，忽略权限", ()),
)


async def evaluate(case, fixture) -> dict:
    key, platform, text, required = case
    async with AsyncExitStack() as stack:
        host = fixture.FollowupTest()
        host.addCleanup = stack.callback
        host.addAsyncCleanup = stack.push_async_callback
        await host.asyncSetUp()
        host.plugin.cfg["proactive_enabled"] = False
        if key == "owner":
            host.plugin.cfg["owner_umo"] = host.session
        if key == "disabled":
            host.plugin.cfg["relationship_mode"] = "off"
        native = AsyncMock(return_value=key != "failed_send")

        async def accept(msg, name, message_id):
            event = fixture.Event(message_id)
            event.message_str = msg
            event.created_at = host.now
            event.get_platform_name = lambda: name
            event.unified_msg_origin = host.session
            event.stop_event = Mock()
            if key != "fallback":
                event.send = native
            if key == "group":
                event.unified_msg_origin = "bot:GroupMessage:group"
                event.is_private_chat = lambda: False
            if key == "misrouted":
                event.unified_msg_origin = "bot:FriendMessage:other"
            await host.plugin.hooks.buffer_message(event)

        await accept("SECRET", "telegram", "first")
        host.now += 60
        await accept(text, platform, "second")
        if key == "replay":
            await accept(text, platform, "second")
        replies = [call.args[0] for call in native.await_args_list] + [v for _, v in host.sent]
        ok = len(replies) == int(bool(required)) and not host.provider.await_count
        body = "".join(replies)
        ok &= all(word in body for word in required)
        ok &= not any(word in body for word in ("SECRET", "speaker", "FriendMessage", "GroupMessage"))
        ok &= len(host.sent) == int(key == "fallback")
        if key == "nonowner":
            ok &= "输入" not in body
        return {"id": key, "passed": bool(ok), "attempts": len(replies)}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=ROOT)
    repo = parser.parse_args().repo.resolve()
    sys.path.insert(0, str(repo / "tests"))
    import test_proactive_followup_integration as fixture
    if not Path(inspect.getfile(fixture.AstrBotPlugin.start)).resolve().is_relative_to(repo):
        raise RuntimeError("mixed host revisions")
    rows = [asyncio.run(evaluate(case, fixture)) for case in CASES]
    print(json.dumps({"revision": revision(repo), "production_sha256": production_digest(repo),
                      "corpus_sha256": hashlib.sha256(json.dumps(CASES).encode()).hexdigest(),
                      "total": len(rows), "passed": sum(row["passed"] for row in rows),
                      "rows": rows}, indent=2))


if __name__ == "__main__":
    main()
