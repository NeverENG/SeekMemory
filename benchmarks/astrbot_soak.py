"""Local AstrBot ProcessStage + SQLite soak with synthetic model and delivery boundaries."""
from __future__ import annotations

import argparse
import asyncio
import gc
import json
import os
import tempfile
import time
from unittest.mock import patch
import weakref
from pathlib import Path
from types import SimpleNamespace

from adapters.astrbot.runtime import AstrBotRuntimeAdapter
from adapters.astrbot.time import AstrBotBuffer, AstrBotRunRecorder
from app.runtime import AgentRuntime, RepoStateStore, RuntimeInput
from app.runtime.episode import EpisodeRecorder, RepoEpisodeStore
from benchmarks.runtime_million import rss_kib
from store import open_store


class Model:
    calls = 0

    async def process(self, event):
        self.calls += 1
        yield None


async def run(folder: Path, seconds: float, interval: float, warmup: int) -> None:
    """Exercise the real SDK event lifecycle, pressure and duplicate delivery locally."""
    from astrbot.core.pipeline.process_stage.stage import ProcessStage
    from astrbot.core.platform.astr_message_event import (
        AstrMessageEvent, AstrBotMessage, MessageType, PlatformMetadata, event_context,
    )
    from astrbot.core.platform.astrbot_message import MessageMember

    files = weakref.WeakSet()
    create = tempfile.TemporaryFile

    def tracked(*args, **kwargs):
        file = create(*args, **kwargs)
        files.add(file)
        return file

    db = open_store(str(folder / "memory.db"))
    stage = ProcessStage()
    stage.ctx = SimpleNamespace(astrbot_config={"provider_settings": {"enable": True}})
    model = Model()
    stage.agent_sub_stage = model
    platform = PlatformMetadata("local", "synthetic", "local")
    pressure = False
    buffer = AstrBotBuffer(extraction=db.extraction, clock=time.time, defer_reply=lambda: pressure)
    recorder = AstrBotRunRecorder(sources=db.sources, buffer=buffer, checkpoint=None, clock=time.time,
                                  episodes=EpisodeRecorder(RepoEpisodeStore(db.runtime_episodes)))
    states = RepoStateStore(db.runtime_state)
    runtime = AgentRuntime(states, recorder=recorder, clock=time.time)
    start = time.monotonic()
    i = 0

    def drain() -> None:
        db.extraction.release_deferred(512)
        buffer.reload()
        while buffer.items:
            if not buffer.mark_succeeded(list(buffer.items)):
                raise AssertionError("no progress draining synthetic extraction")
        if db.extraction.queue_counts().get("extracted", 0) != 2 * i:
            raise AssertionError("lost evidence projection")
        db.runtime_episodes.prune()

    def sample() -> None:
        gc.collect()
        sizes = [os.fstat(f.fileno()).st_size for f in files if not f.closed]
        queue = db.extraction.queue_counts()
        # The main database grows with immutable evidence. Track it separately
        # from journal files and the four rolling receipt windows.
        disk = {file.name: file.stat().st_size for file in folder.glob("memory.db*")}
        print(json.dumps(dict(
            scratch_bytes=sum(sizes), scratch_files=len(sizes), largest_scratch=max(sizes, default=0),
            sqlite_bytes=disk, pid=os.getpid(), elapsed=round(time.monotonic() - start),
            turns=i, models=model.calls, rss_kib=rss_kib(), buffer=len(buffer.items), queue=queue,
        )), flush=True)
        if len(sizes) > 12 or max(sizes, default=0) > 24 * 1024**2:
            raise AssertionError("receipt storage exceeded rotation budget")
        if queue.get("dead"):
            raise AssertionError("dead extraction during soak")

    tracker = patch.object(tempfile, "TemporaryFile", tracked)
    tracker.start()
    try:
        while i < warmup or time.monotonic() - start < seconds:
            pressure = i % 1024 < 64
            lane = f"lane-{i % 16}"
            msg = AstrBotMessage()
            msg.type = MessageType.FRIEND_MESSAGE
            msg.sender = MessageMember(user_id=lane, nickname="synthetic")
            msg.message_id = f"m{i}"
            event = AstrMessageEvent("synthetic", msg, platform, lane)
            event.is_at_or_wake_command = True
            event.set_extra("activated_handlers", [])
            with event_context(event):
                turn = runtime.accept_user(RuntimeInput(lane, event.message_str, speaker_id=lane,
                                           private=True, mentioned=True), event_id=msg.message_id,
                                           deferred=pressure)
                AstrBotRuntimeAdapter.apply_llm_gate(event, turn.decision, True)
                async for _ in stage.process(event):
                    pass
                if model.calls != i + 1:
                    raise AssertionError("unexpected host model dispatch count")
                run_id = f"r{i}"
                reply = runtime.record_reply(run_id=run_id, session_id=lane, text="synthetic",
                                             speaker_id="bot", turn_id=f"a{i}", reply_to=turn.source_id)
                for _ in range(2):
                    runtime.record_delivery(session_id=lane, run_id=run_id, decision="reply",
                                            reason="direct", read_through_seq=turn.read_through_seq,
                                            assistant_source_id=reply.assistant_source_id)
                if not runtime.delivery_completed(lane, run_id) or states.get(lane).unread_count:
                    raise AssertionError("delivery did not settle")
            i += 1
            if i % 1024 == 0:
                drain()
            if len(buffer.items) > 512:
                raise AssertionError("projection overflow")
            if i in (1, 64, 512, 513, warmup) or i % 1024 == 0 or i % (256 if i <= warmup else 15) == 0:
                sample()
            if i >= warmup and seconds:
                await asyncio.sleep(min(interval, max(0, seconds - (time.monotonic() - start))))
        if i % 1024:
            drain()
            sample()
        print("PASS", i, flush=True)
    finally:
        tracker.stop()
        db.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seconds", type=float, default=0)
    parser.add_argument("--interval", type=float, default=20)
    parser.add_argument("--warmup", type=int, default=2048)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as root:
        asyncio.run(run(Path(root), args.seconds, args.interval, args.warmup))
