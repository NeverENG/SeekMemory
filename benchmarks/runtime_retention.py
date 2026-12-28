"""Measure retained Python allocations and replay safety after many completed turns.

Run python -m benchmarks.runtime_retention --turns 50000. Synthetic data only.
This measures one live runtime, not process RSS or crash recovery.
"""

from __future__ import annotations

import argparse
import asyncio
import gc
import json
import tracemalloc
from dataclasses import dataclass

from app.runtime import AgentRuntime, InMemoryStateStore, RunContext, RunRecorder, RuntimeInput


@dataclass
class _Counters:
    """Count effects without keeping text or accumulating test-side rows."""

    writes: int = 0
    projections: int = 0
    audits: int = 0
    models: int = 0
    sends: int = 0

    def append_sources(self, sources: list) -> int:
        self.writes += len(sources)
        return len(sources)

    def add(self, *args, **kwargs) -> None:
        self.projections += 1

    def record(self, episode) -> None:
        self.audits += 1

    async def complete(self, *args) -> str:
        self.models += 1
        return "synthetic"

    async def send(self, *args) -> bool:
        self.sends += 1
        return True


async def measure(turns: int) -> dict:
    """Confirm the oldest receipt stays effective after a long series of writes."""
    if turns < 2:
        raise ValueError("at least two turns required")
    sink = _Counters()
    recorder = RunRecorder(sources=sink, buffer=sink, checkpoint=None, episodes=sink)
    store = InMemoryStateStore()
    runtime = AgentRuntime(store, recorder=recorder, wait_seconds=1, model_gateway=sink,
                           message_sender=sink, clock=lambda: 100.0)
    session = "synthetic"

    def complete_turn(index: int):
        run = f"run-{index}"
        turn = recorder.record_user(session_id=session, text="question", speaker_id="user",
                                    event_id=f"user-{index}")
        reply = recorder.record_reply(run_id=run, session_id=session, text="answer",
                                      speaker_id="bot", turn_id=f"reply-{index}")
        runtime.record_delivery(session_id=session, run_id=run, decision="reply", reason="direct",
                                assistant_source_id=reply.assistant_source_id,
                                response_chars=reply.response_chars, read_through_seq=index + 1)
        return turn, reply

    samples = {}
    gc.collect()
    tracemalloc.start()
    try:
        first = complete_turn(0)
        for index in range(1, turns):
            complete_turn(index)
            if index + 1 in (turns // 2, turns):
                gc.collect()
                samples[index + 1] = tracemalloc.get_traced_memory()[0]
    finally:
        tracemalloc.stop()

    # A new, due wait makes loss of the old receipt observable as a second send.
    runtime.observe(RuntimeInput(session, "new input"), now=101)
    revision = store.get(session).revision
    replay = complete_turn(0)
    result = await runtime.dispatch_deferred(RunContext(session, "old", run_id="run-0"), now=103)
    state = store.get(session)
    checks = {
        "original_identity": first == replay and replay[0].replayed,
        "original_delivery": (result.delivered and result.assistant_source_id == first[1].assistant_source_id
                              and result.response_chars == first[1].response_chars and not result.error),
        "no_duplicate_writes": (sink.writes, sink.projections, sink.audits) == (2 * turns, 2 * turns, turns),
        "no_resend": sink.models == sink.sends == 0,
        "new_wait_preserved": (state.revision, state.unread_count, state.wait_until) == (revision, 1, 102),
    }
    # Leave headroom for allocator variance and dictionary resizing after warmup.
    if turns >= 20_000:
        checks["retained_growth_below_1_mib"] = samples[turns] - samples[turns // 2] < 1024 * 1024
    return {"turns": turns, "retained_bytes": samples, "bytes_per_turn": round(samples[turns] / turns, 1),
            "checks": checks, "ok": all(checks.values())}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--turns", default=50_000, type=int)
    report = asyncio.run(measure(parser.parse_args().turns))
    print(json.dumps(report, indent=2))
    raise SystemExit(0 if report["ok"] else 1)
