"""AstrBot RespondStage and local stream sink, no provider or transport calls.

用真实 SDK 核对流式输出和迟到回执，无模型或线上收发。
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

    from astrbot.core.pipeline.respond.stage import RespondStage
    from astrbot.core.message.message_event_result import MessageChain
    stage = RespondStage()
    stage.config = {}
    try:
        for position in (0, 1, 2, 3):
            for mode in ("same", "other", "retry"):
                for text in ("改到明天", "暂停回复", "我还没说完", "取消回复", "不要回复"):
                    lane = f"lane{len(outcomes)}"
                    old = await incoming(lane, 1, "什么时候出门")
                    seen = []

                    async def sender(generator, use_fallback=False):
                        async for msg in generator:
                            seen.append(msg.get_plain_text())

                    async def chunks():
                        for index, word in enumerate(("今天", "上午", "出门")):
                            if index == position:
                                if mode == "retry":
                                    await incoming(lane, 1, "什么时候出门")
                                else:
                                    await incoming(lane if mode == "same" else lane + "x", 2, text)
                            yield MessageChain().message(word)

                    old.send_streaming = sender
                    old.set_result(MessageEventResult().set_result_content_type(
                        ResultContentType.STREAMING_RESULT).set_async_stream(chunks()))
                    await stage.process(old)
                    if position == 3:
                        await incoming(lane, 2, text)
                    await plugin.capture_reply(old, SimpleNamespace(role="assistant", completion_text="今天上午出门"))
                    await plugin.record_delivery(old)
                    state = plugin.services.runtime.store.get(old.unified_msg_origin)
                    stop = mode == "same" and position < 3
                    expected = ["今天", "上午", "出门"][:position if stop else 3]
                    outcomes[f"{mode}-{position}-{text}"] = (
                        seen == expected and state.read_through_seq == int(not stop)
                        and bool(old.get_extra("_seekmemory_assistant_source_id")) == (not stop)
                    )
    finally:
        await plugin.terminate()
    return {"passed": sum(outcomes.values()), "total": len(outcomes),
            "failed": [name for name, ok in outcomes.items() if not ok]}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    with tempfile.TemporaryDirectory() as tmp:
        print(json.dumps(asyncio.run(run(parser.parse_args().root.resolve(), Path(tmp))), ensure_ascii=False))
