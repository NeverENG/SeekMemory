"""Rotate completed replies while confirmed background deliveries await audit.

保持默认临时文件配额，用长合成编号推动回执轮换，再隔离验证审计补写。
"""
from __future__ import annotations

import argparse
import asyncio
import inspect
import json
from pathlib import Path
import sys


async def run(repo: Path, *, long_ids: bool) -> dict:
    """Use the production writeback state machine and synthetic boundary sinks."""
    sys.path.insert(0, str(repo / "tests"))
    import test_runtime_writeback as fixture

    if not Path(inspect.getfile(fixture.AgentRuntime)).resolve().is_relative_to(repo):
        raise RuntimeError("mixed revisions")
    outcomes = {}
    for mode in ("deferred", "proactive"):
        for blocked in ("", "source", "projection"):
            case = fixture.WritebackTest()
            case.setUp()
            runtime = case.runtime
            recorder = runtime.recorder
            case.failure_stage = "audit"
            if mode == "proactive":
                runtime.schedule_proactive("s1", 0, now=case.now)
                first = await runtime.dispatch_proactive(case.context, fixture.ProactiveDecision(True, "due"))
            else:
                first = await runtime.dispatch_deferred(case.context)
            if first.error != "writeback_pending" or not first.delivered:
                raise AssertionError("missing audit failure")
            source_id = case.sources[-1].id
            # Rotate the reply window alone, without retrying the pending audit.
            turn = "x" * 100000 if long_ids else "short"
            for i in range(1300):
                recorder.record_reply(run_id=f"other-{i}", session_id="other", text=str(i),
                                      turn_id=turn, speaker_id="bot")
            # Compare against older recorders with a process-wide run namespace.
            scope = ({"session_id": case.context.session_id}
                     if "session_id" in inspect.signature(recorder.prepared_reply).parameters else {})
            expired = recorder.prepared_reply(case.context.run_id, **scope) is None
            if expired != long_ids:
                raise AssertionError("unexpected rotation boundary")
            case.failure_stage = blocked
            runtime.retry_writebacks()
            settled = runtime.delivery_completed(case.context.session_id, case.context.run_id)
            case.failure_stage = ""
            runtime.retry_writebacks()
            outcomes[f"{mode}_{blocked or 'available'}"] = (
                settled and case.calls == case.sends == 1
                and sum(source.id == source_id for source in case.sources) == 1
                and sum(row[3] == source_id for row in case.projections) == 1
                and len(case.episodes) == 1 and case.episodes[0].assistant_source_id == source_id
                and runtime.retry_writebacks() == 0
            )
    return outcomes


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path(__file__).resolve().parents[1])
    args = parser.parse_args()
    checks = {}
    for long_ids in (False, True):
        group = "rotated" if long_ids else "retained"
        checks[group] = asyncio.run(run(args.repo.resolve(), long_ids=long_ids))
    print(json.dumps({k: {"passed": sum(v.values()), "total": len(v),
                          "failed": [name for name, ok in v.items() if not ok]} for k, v in checks.items()}))
