"""Run SDK-shaped events through the selected checkout's real plugin and SQLite."""

from __future__ import annotations

import argparse
import asyncio
from contextlib import AsyncExitStack
import hashlib
import inspect
import json
from pathlib import Path
import sys
from types import SimpleNamespace as Obj
from unittest.mock import AsyncMock, Mock

from .run import ROOT, production_digest, revision

QQ = "qq_official"
WEBHOOK = "qq_official_webhook"
TG = "telegram"
WX = "weixin_oc"
ACCOUNT = "weixin_official_account"
STATUS = "查看陪伴状态"
CASES = (
    ("qq_c2c", QQ, STATUS, "QQ 官方机器人"),
    ("qq_direct", WEBHOOK, STATUS, "QQ 官方机器人"),
    ("telegram", TG, STATUS, "Telegram"),
    ("wx_personal", WX, STATUS, "微信"),
    ("wx_account", ACCOUNT, STATUS, "微信"),
    ("help", TG, "/sm", "记忆帮助"),
    ("usage", TG, "/sm usage", "最近 7 天"),
    ("list", TG, "/sm_list", "查看记忆来源"),
    ("monitor", WEBHOOK, "/sm platforms", "仅主人"),
    ("status", QQ, "/sm_status", "好感度"),
    ("affinity", TG, "/sm_affinity", "证据不足"),
    ("wx_status", WX, "陪伴状态", "好感度"),
    ("wx_affinity", WX, "好感度", "证据不足"),
    ("wx_list", ACCOUNT, "我的记忆", "查看记忆来源"),
    ("wx_usage", ACCOUNT, "使用情况", "最近 7 天"),
    ("wx_platforms", WX, "平台状态", "仅主人"),
    ("other_bot", TG, "/sm@otherbot", ""),
    ("quoted", WX, "朋友说我的记忆", ""),
    ("extra", QQ, "/sm status all", ""),
    ("group", TG, STATUS, ""),
    ("instance", QQ, STATUS, ""),
    ("wrong_session", WX, STATUS, ""),
    ("other_sender", ACCOUNT, STATUS, ""),
    ("other_type", WEBHOOK, STATUS, ""),
    ("group_id", QQ, STATUS, ""),
    ("native_group", TG, STATUS, ""),
    ("native_sender", TG, STATUS, ""),
    ("bot_sender", TG, STATUS, ""),
    ("qq_group", WEBHOOK, STATUS, ""),
    ("qq_sender", QQ, STATUS, ""),
    ("wx_sender", WX, STATUS, ""),
    ("account_sender", ACCOUNT, STATUS, ""),
    ("replay", QQ, STATUS, "好感度"),
    *((f"late_replay_{platform}", platform, STATUS, "好感度")
      for platform in (QQ, WEBHOOK, TG, WX, ACCOUNT)),
    *((f"recreated_{platform}", platform, STATUS, "好感度")
      for platform in (QQ, WEBHOOK, TG, WX, ACCOUNT)),
    *((f"cancel_replay_{platform}", platform, "取消回复", "")
      for platform in (QQ, WEBHOOK, TG, WX, ACCOUNT)),
    *((f"interleaved_{platform}", platform, "想聊聊", "")
      for platform in (QQ, WEBHOOK, TG, WX, ACCOUNT)),
    ("send_failure", ACCOUNT, STATUS, "好感度"),
)


def sdk_event(fixture, key, name, text, now):
    """Faithful subset of AstrBot 16734c67, no external transport or SDK required."""
    peer = "12345" if name == TG else "openid@peer"
    group = key == "group"
    event = fixture.Event("101")
    event.message_str = text
    event.created_at = now
    event.get_platform_name = lambda: name
    event.get_platform_id = lambda: "other" if key == "instance" else "instance"
    event.get_session_id = lambda: "other" if key == "wrong_session" else peer
    event.get_group_id = lambda: "room" if group or key == "group_id" else ""
    event.get_sender_id = lambda: peer
    event.is_private_chat = lambda: not group
    event.get_message_type = lambda: Obj(value="GroupMessage" if group or key == "other_type" else "FriendMessage")
    event.unified_msg_origin = "instance:GroupMessage:room" if group else f"instance:FriendMessage:{peer}"
    event.stop_event = Mock()
    event.send = AsyncMock(return_value=False if key == "send_failure" else None)
    if name == TG:
        chat = Obj(type="supergroup" if group or key == "native_group" else "private", id=int(peer))
        sender = Obj(id=67890 if key == "native_sender" else int(peer), is_bot=key == "bot_sender")
        raw = Obj(message=Obj(chat=chat, from_user=sender))
    elif name == WX:
        raw = {"from_user_id": "other" if key == "wx_sender" else peer}
    elif name == ACCOUNT:
        raw = {"message": Obj(source="other" if key == "account_sender" else peer), "active_send_mode": False}
    else:
        author = Obj(id=peer) if key == "qq_direct" else Obj(user_openid="other" if key == "qq_sender" else peer)
        raw = Obj(author=author, group_openid="room" if key == "qq_group" else None)
    event.message_obj = Obj(message_id="101", raw_message=raw, session_id=peer,
                            sender=Obj(user_id="other" if key == "other_sender" else peer))
    return event


async def evaluate(case, fixture) -> dict:
    key, platform, text, expected = case
    async with AsyncExitStack() as stack:
        host = fixture.FollowupTest()
        host.addCleanup = stack.callback
        host.addAsyncCleanup = stack.push_async_callback
        await host.asyncSetUp()
        host.plugin.cfg["proactive_enabled"] = False
        event = sdk_event(fixture, key, platform, text, host.now)
        bounded = True
        if key.startswith("interleaved_"):
            gate = host.plugin.attention.attention_gate
            hooks = host.plugin.hooks
            await gate(event)
            host.now += 1
            newer = sdk_event(fixture, key, platform, "我还有个问题", host.now)
            newer.message_obj.message_id = "102"
            await gate(newer)
            await hooks.buffer_message(newer)
            await hooks.buffer_message(event)
            await hooks.capture_reply(event, Obj(completion_text="我在听"))
            await hooks.record_delivery(event)
            state = host.plugin.services.runtime.store.get(event.unified_msg_origin)
            bounded = (event.get_extra("_seekmemory_read_through_seq") == 1
                       and newer.get_extra("_seekmemory_read_through_seq") == 2
                       and state.read_through_seq == 1 and state.unread_count == 1
                       and not newer.send.await_count)
        elif key.startswith("cancel_replay_"):
            gate = host.plugin.attention.attention_gate
            runtime = host.plugin.services.runtime
            runtime.wait_seconds = 5
            await gate(event)  # stop_event prevents the normal buffer callback
            host.now += 1
            newer = sdk_event(fixture, key, platform, "等我发完", host.now)
            newer.message_obj.message_id = "102"
            await gate(newer)
            before = runtime.store.get(event.unified_msg_origin)
            host.now += 1
            duplicate = sdk_event(fixture, key, platform, text, host.now)
            await gate(duplicate)
            bounded = (event.stop_event.called and duplicate.stop_event.called
                       and before.wait_until > host.now and before.last_unread_seq == 2
                       and runtime.store.get(event.unified_msg_origin) == before
                       and not duplicate.send.await_count and not newer.send.await_count)
        else:
            await host.plugin.hooks.buffer_message(event)
        if key.startswith("late_replay_"):
            cursor = event.get_extra("_seekmemory_read_through_seq")
            newer = sdk_event(fixture, key, platform, "新的消息", host.now + 1)
            newer.message_obj.message_id = "102"
            await host.plugin.hooks.buffer_message(newer)
            await host.plugin.hooks.buffer_message(event)
            bounded = (cursor == 1 and newer.get_extra("_seekmemory_read_through_seq") == 2
                       and event.get_extra("_seekmemory_read_through_seq") == cursor
                       and event.stop_event.call_count == 2 and not newer.send.await_count)
        if key.startswith("recreated_"):
            duplicate = sdk_event(fixture, key, platform, text, host.now + 1)
            await host.plugin.attention.attention_gate(duplicate)
            await host.plugin.hooks.buffer_message(duplicate)
            state = host.plugin.services.runtime.store.get(event.unified_msg_origin)
            bounded = (state.last_unread_seq == 1 and duplicate.stop_event.called
                       and duplicate.get_extra("_seekmemory_read_through_seq") is None
                       and not duplicate.send.await_count)
        if key == "replay":
            await host.plugin.hooks.buffer_message(event)
        replies = [call.args[0] for call in event.send.await_args_list]
        body = "".join(replies)
        ok = (bounded and len(replies) == int(bool(expected)) and expected in body
              and not host.sent and not host.provider.await_count
              and not any(word in body for word in ("instance", "12345", "openid", "FriendMessage")))
        return {"id": key, "passed": ok, "attempts": len(replies) + len(host.sent)}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=ROOT)
    repo = parser.parse_args().repo.resolve()
    sys.path.insert(0, str(repo / "tests"))
    import test_proactive_followup_integration as fixture
    if not Path(inspect.getfile(fixture.AstrBotPlugin.start)).resolve().is_relative_to(repo):
        raise RuntimeError("mixed host revisions")
    rows = [asyncio.run(evaluate(case, fixture)) for case in CASES]
    adapter = hashlib.sha256()
    for path in sorted((repo / "adapters" / "astrbot").rglob("*.py")):
        adapter.update(path.relative_to(repo).as_posix().encode())
        adapter.update(path.read_bytes().replace(b"\r\n", b"\n"))
    print(json.dumps({"revision": revision(repo), "production_sha256": production_digest(repo),
                      "adapter_sha256": adapter.hexdigest(),
                      "corpus_sha256": hashlib.sha256(json.dumps(CASES).encode()).hexdigest(),
                      "total": len(rows), "passed": sum(row["passed"] for row in rows),
                      "rows": rows}, indent=2))


if __name__ == "__main__":
    main()
