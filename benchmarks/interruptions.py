"""Offline AstrBot SDK interruption matrix, no provider or transport calls.

用真实 SDK 核对私聊中断与继续，无模型或线上收发。
"""
from __future__ import annotations

import argparse
import asyncio
from importlib import import_module
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace


async def run(root: Path, directory: Path) -> dict:
    """Run identical callback sequences on the selected checkout / 对指定版本运行相同回调序列。"""
    from astrbot.core.message.message_event_result import MessageEventResult, ResultContentType
    from astrbot.core.platform.astr_message_event import (
        AstrMessageEvent, AstrBotMessage, MessageType, PlatformMetadata,
    )
    from astrbot.core.platform.astrbot_message import MessageMember

    sys.path.insert(0, str(root.parent))
    main = import_module(f"{root.name}.main").Main

    async def offline(*args, **kwargs):
        return None

    context = SimpleNamespace(get_using_provider_async=offline, register_web_api=lambda *args, **kwargs: None)
    plugin = main(context, {"db_path": str(directory / "memory.db"), "open_to": "everyone",
                            "runtime_gate_enabled": True})
    await plugin.initialize()
    outcomes = {}
    platform = PlatformMetadata("local", "synthetic", "local")

    async def incoming(lane, number, text):
        msg = AstrBotMessage()
        msg.type = MessageType.FRIEND_MESSAGE
        msg.sender = MessageMember(user_id=lane, nickname="synthetic")
        msg.self_id = "bot"
        msg.session_id = lane
        msg.message_id = f"{lane}-{number}"
        event = AstrMessageEvent(text, msg, platform, lane)
        await plugin.attention_gate(event)
        if not event.is_stopped():
            await plugin.buffer_message(event)
        return event

    try:
        for when in ("generating", "decorating", "handed_off", "stream_finish", "other_lane"):
            for text in ("改到明天", "暂停回复", "我还没说完", "取消回复", "不要回复"):
                lane = f"lane{len(outcomes)}"
                old = await incoming(lane, 1, "什么时候出门")
                if when == "generating":
                    await incoming(lane, 2, text)
                await plugin.capture_reply(old, SimpleNamespace(role="assistant", completion_text="今天"))
                kind = (ResultContentType.STREAMING_FINISH if when == "stream_finish"
                        else ResultContentType.LLM_RESULT)
                old.set_result(MessageEventResult().message("今天").set_result_content_type(kind))
                if when not in ("generating", "handed_off"):
                    await incoming(lane + "b" if when == "other_lane" else lane, 2, text)
                guard = getattr(plugin, "guard_reply", None)
                if guard:
                    await guard(old)
                if when == "handed_off":
                    await incoming(lane, 2, text)
                    if guard:
                        await guard(old)
                blocked = not old.get_result().chain
                should_block = when in ("generating", "decorating")
                if not blocked:
                    await plugin.record_delivery(old)
                state = plugin.services.runtime.store.get(old.unified_msg_origin)
                outcomes[f"{when}-{text}"] = (
                    blocked == should_block and state.read_through_seq == int(not should_block)
                    and state.last_unread_seq == (1 if when == "other_lane" else 2)
                )
        for start in ("等我讲完再回答", "暂停回复", "等我贴完再回复"):
            for end in ("我说完了", "现在可以回复了", "继续回答", "取消回复"):
                lane = f"lane{len(outcomes)}"
                parts = [await incoming(lane, i, text) for i, text in enumerate((start, "刚搬家", "没带伞"))]
                done = await incoming(lane, 3, end)
                if end == "取消回复":
                    resumed = await incoming(lane, 4, "明天呢")
                    ok = done.is_stopped() and not resumed.is_stopped()
                else:
                    req = SimpleNamespace(prompt=end, system_prompt="")
                    await plugin.inject_memory(done, req)
                    ok = not done.is_stopped() and req.prompt == "刚搬家\n没带伞\n" + end
                outcomes[f"{start}-{end}"] = all(e.is_stopped() for e in parts) and ok
    finally:
        await plugin.terminate()
    return {"passed": sum(outcomes.values()), "total": len(outcomes),
            "failed": [name for name, ok in outcomes.items() if not ok]}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    with tempfile.TemporaryDirectory() as tmp:
        print(json.dumps(asyncio.run(run(parser.parse_args().root.resolve(), Path(tmp))), ensure_ascii=False))
