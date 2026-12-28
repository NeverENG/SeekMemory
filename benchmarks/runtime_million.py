"""Exercise intake, reply and delivery at scale. Only the sinks are synthetic."""
from __future__ import annotations

import argparse
import gc
import json
import os
import subprocess
import tempfile
import time
import weakref
from unittest.mock import patch

from app.runtime import AgentRuntime, InMemoryStateStore, RunRecorder, RuntimeInput


class Sink:
    writes = 0
    audits = 0

    def append_sources(self, items):
        self.writes += len(items)
        return len(items)

    def record(self, episode):
        self.audits += 1


def rss_kib() -> int | None:
    if os.name != "posix":
        return None
    return int(subprocess.check_output(["ps", "-p", str(os.getpid()), "-o", "rss="]))


def measure(turns: int) -> dict:
    """Report sampled resident memory, open scratch files and receipt replay checks."""
    if turns < 100:
        raise ValueError("at least 100 turns required")
    files = weakref.WeakSet()
    create = tempfile.TemporaryFile

    def tracked(*args, **kwargs):
        file = create(*args, **kwargs)
        files.add(file)
        return file

    samples = []
    start = time.monotonic()

    def sample(n):
        gc.collect()
        sizes = [os.fstat(f.fileno()).st_size for f in files if not f.closed]
        point = dict(turns=n, rss_kib=rss_kib(), files=len(sizes), temp_bytes=sum(sizes),
                     largest=max(sizes, default=0), seconds=round(time.monotonic() - start, 3))
        samples.append(point)
        print(json.dumps(point), flush=True)

    sink = Sink()
    recorder = RunRecorder(sources=sink, buffer=None, checkpoint=None, episodes=sink)
    runtime = AgentRuntime(InMemoryStateStore(), recorder=recorder, clock=lambda: 101.0)
    def replay(start: int) -> None:
        for i in range(start, start + 100):
            lane = f"s{i % 16}"
            if not runtime.delivery_completed(lane, f"r{i}"):
                raise AssertionError(f"lost retained delivery {i}")
            recorder.record_user(session_id=lane, text="synthetic", speaker_id="", event_id=f"t{i}")
            runtime.record_reply(run_id=f"r{i}", session_id=lane, text="synthetic",
                                 speaker_id="bot", turn_id=f"a{i}")

    with patch.object(tempfile, "TemporaryFile", tracked):
        for i in range(turns):
            lane = f"s{i % 16}"
            turn = runtime.accept_user(RuntimeInput(lane, "synthetic"), event_id=f"t{i}")
            reply = runtime.record_reply(run_id=f"r{i}", session_id=lane, text="synthetic",
                                         speaker_id="bot", turn_id=f"a{i}")
            runtime.record_delivery(session_id=lane, run_id=f"r{i}", decision="reply", reason="direct",
                                    read_through_seq=turn.read_through_seq,
                                    assistant_source_id=reply.assistant_source_id)
            if i + 1 in (512, 513, 10000, turns // 2, turns) or (i + 1) % 100000 == 0:
                sample(i + 1)
            if i + 1 == 1_000_000:
                # Preserve the original million-turn check before rotation.
                replay(0)
            if i + 1 >= 300_000 and (i + 1) % 100_000 == 0:
                # These short IDs use less than 80 bytes per receipt. A full
                # sealed 24 MiB generation holds more than 300k such records.
                replay(i + 1 - 300_000)
        cold = max(0, turns - 300_000)
        replay(cold)
        replay(turns - 100)
        # Track older deliveries without re-inserting expired receipts.
        retention = {age: runtime.delivery_completed(f"s{(turns-age) % 16}", f"r{turns-age}")
                     for age in range(100_000, turns + 1, 100_000)}
        print(json.dumps(dict(replay_from=cold, replay_tail=turns - 100,
                              delivery_by_age=retention)), flush=True)
    del runtime, recorder
    gc.collect()
    checks = dict(exact_writes=sink.writes == 2 * turns, exact_audits=sink.audits == turns,
                  cleanup=all(f.closed for f in files),
                  scratch_bound=all(s["largest"] <= 24 * 1024**2 and s["files"] <= 12
                                    and s["temp_bytes"] <= 288 * 1024**2 for s in samples))
    if turns >= 20000 and samples[-1]["rss_kib"] is not None:
        mid = next(s for s in samples if s["turns"] == turns // 2)
        checks["rss_growth"] = samples[-1]["rss_kib"] - mid["rss_kib"] <= 8192
    return {"ok": all(checks.values()), "checks": checks, "turns": turns}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--turns", type=int, default=1000000)
    result = measure(parser.parse_args().turns)
    print(json.dumps(result))
    raise SystemExit(int(not result["ok"]))
