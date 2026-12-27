"""TimingPolicy and Scheduler due-selection tests."""

from __future__ import annotations

import asyncio
import os
import sys
import unittest
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.runtime import (  # noqa: E402
    DefaultProactivePolicy,
    DueRun,
    InMemoryStateStore,
    ProactiveDecision,
    RunContext,
    RuntimeWorker,
    Scheduler,
    SessionState,
    TimingPolicy,
)


class Store:
    def __init__(self, states):
        self.states = states

    def get(self, session_id):
        if session_id == "broken":
            raise RuntimeError("broken state")
        return self.states.get(session_id, SessionState(session_id=session_id))

    def put(self, state):
        self.states[state.session_id] = state


class TimingPolicyTest(unittest.TestCase):
    def setUp(self):
        self.policy = TimingPolicy()

    def test_wait_due(self):
        state = SessionState("s1", wait_until=100)
        self.assertEqual(
            self.policy.evaluate(state, 100),
            DueRun("s1", "wait", 100),
        )

    def test_retry_due(self):
        state = SessionState("s1", wait_until=100, next_retry_at=100)
        self.assertEqual(
            self.policy.evaluate(state, 101),
            DueRun("s1", "retry", 100),
        )

    def test_wait_and_retry_must_both_mature_before_dispatch(self):
        for wait, retry in ((100, 150), (150, 100)):
            with self.subTest(wait=wait, retry=retry):
                state = SessionState("s1", wait_until=wait, next_retry_at=retry)
                self.assertIsNone(self.policy.evaluate(state, 149))
                self.assertEqual(self.policy.evaluate(state, 150), DueRun("s1", "retry", 150))

    def test_retry_only_due(self):
        state = SessionState("s1", next_retry_at=80)
        self.assertEqual(
            self.policy.evaluate(state, 100),
            DueRun("s1", "retry", 80),
        )

    def test_not_due(self):
        state = SessionState("s1", wait_until=200, next_retry_at=300)
        self.assertIsNone(self.policy.evaluate(state, 100))

    def test_scheduler_isolates_broken_sessions(self):
        store = Store({
            "s1": SessionState("s1", wait_until=100),
            "s2": SessionState("s2", wait_until=300),
        })
        due = Scheduler(store).due(["s1", "broken", "s2"], 150)
        self.assertEqual(due, (DueRun("s1", "wait", 100),))


class RuntimeWorkerTest(unittest.TestCase):
    def _worker(self, enabled=True, clock=None):
        class Runtime:
            def __init__(self):
                self.contexts = []

            async def dispatch_deferred(self, context, **kwargs):
                self.contexts.append((context, kwargs))
                return object()

        store = InMemoryStateStore()
        state = store.get("s1")
        state.wait_until = 100
        store.put(state)
        runtime = Runtime()
        worker = RuntimeWorker(
            runtime=runtime,
            scheduler=Scheduler(store),
            enabled=lambda: enabled,
            session_ids=lambda limit: ["s1"],
            run_context=lambda session_id, now: RunContext(
                session_id=session_id, text="hello", event_time=now
            ),
            interval_seconds=lambda: 1,
            max_attempts=lambda: 3,
            base_seconds=lambda: 2,
            clock=clock,
        )
        return worker, runtime

    def test_due_session_dispatches_through_runtime(self) -> None:
        worker, runtime = self._worker()
        dispatched = asyncio.run(worker.tick(now=100))
        self.assertEqual(dispatched, 1)
        self.assertEqual(runtime.contexts[0][0].session_id, "s1")

    def test_gate_off_is_a_hard_no_op(self) -> None:
        worker, runtime = self._worker(enabled=False)
        self.assertEqual(asyncio.run(worker.tick(now=100)), 0)
        self.assertIsNone(asyncio.run(worker.dispatch("s1", 100)))
        self.assertEqual(runtime.contexts, [])

    def test_tick_dispatches_different_sessions_concurrently(self) -> None:
        class Runtime:
            def __init__(self):
                self.started = []
                self.both_started = None
                self.release = None

            async def dispatch_deferred(self, context, **kwargs):
                self.started.append(context.session_id)
                if len(self.started) == 2:
                    self.both_started.set()
                await self.release.wait()
                return object()

        async def run():
            store = InMemoryStateStore()
            for session_id in ("s1", "s2"):
                state = store.get(session_id)
                state.wait_until = 100
                store.put(state)
            runtime = Runtime()
            runtime.both_started = asyncio.Event()
            runtime.release = asyncio.Event()
            worker = RuntimeWorker(
                runtime=runtime,
                scheduler=Scheduler(store),
                enabled=lambda: True,
                session_ids=lambda limit: ["s1", "s2"],
                run_context=lambda session_id, now: RunContext(
                    session_id=session_id, text="hello", event_time=now
                ),
                interval_seconds=lambda: 1,
                max_attempts=lambda: 3,
                base_seconds=lambda: 2,
            )
            task = asyncio.create_task(worker.tick(now=100))
            await asyncio.wait_for(runtime.both_started.wait(), timeout=1)
            self.assertEqual(sorted(runtime.started), ["s1", "s2"])
            runtime.release.set()
            self.assertEqual(await task, 2)

        asyncio.run(run())

    def test_tick_respects_max_concurrency(self) -> None:
        class Runtime:
            def __init__(self):
                self.active = 0
                self.max_active = 0
                self.started = None
                self.release = None

            async def dispatch_deferred(self, context, **kwargs):
                self.active += 1
                self.max_active = max(self.max_active, self.active)
                self.started.set()
                await self.release.wait()
                self.active -= 1
                return object()

        async def run():
            store = InMemoryStateStore()
            for session_id in ("s1", "s2"):
                state = store.get(session_id)
                state.wait_until = 100
                store.put(state)
            runtime = Runtime()
            runtime.started = asyncio.Event()
            runtime.release = asyncio.Event()
            worker = RuntimeWorker(
                runtime=runtime,
                scheduler=Scheduler(store),
                enabled=lambda: True,
                session_ids=lambda limit: ["s1", "s2"],
                run_context=lambda session_id, now: RunContext(
                    session_id=session_id, text="hello", event_time=now
                ),
                interval_seconds=lambda: 1,
                max_attempts=lambda: 3,
                base_seconds=lambda: 2,
                max_concurrency=1,
            )
            task = asyncio.create_task(worker.tick(now=100))
            await asyncio.wait_for(runtime.started.wait(), timeout=1)
            await asyncio.sleep(0)
            self.assertEqual(runtime.active, 1)
            runtime.release.set()
            self.assertEqual(await task, 2)
            self.assertEqual(runtime.max_active, 1)

        asyncio.run(run())

    def test_tick_uses_injected_clock_when_now_is_omitted(self) -> None:
        worker, runtime = self._worker(clock=lambda: 100)
        dispatched = asyncio.run(worker.tick())
        self.assertEqual(dispatched, 1)
        self.assertEqual(runtime.contexts[0][0].event_time, 100)

    def test_overlapping_ticks_share_max_concurrency(self) -> None:
        class Runtime:
            def __init__(self):
                self.active = 0
                self.max_active = 0
                self.started = None
                self.release = None

            async def dispatch_deferred(self, context, **kwargs):
                self.active += 1
                self.max_active = max(self.max_active, self.active)
                self.started.set()
                await self.release.wait()
                self.active -= 1
                return object()

        async def run():
            store = InMemoryStateStore()
            for session_id in ("s1", "s2"):
                state = store.get(session_id)
                state.wait_until = 100
                store.put(state)
            runtime = Runtime()
            runtime.started = asyncio.Event()
            runtime.release = asyncio.Event()
            worker = RuntimeWorker(
                runtime=runtime,
                scheduler=Scheduler(store),
                enabled=lambda: True,
                session_ids=lambda limit: ["s1", "s2"],
                run_context=lambda session_id, now: RunContext(
                    session_id=session_id, text="hello", event_time=now
                ),
                interval_seconds=lambda: 1,
                max_attempts=lambda: 3,
                base_seconds=lambda: 2,
                max_concurrency=1,
            )
            first = asyncio.create_task(worker.tick(now=100))
            second = asyncio.create_task(worker.tick(now=100))
            await asyncio.wait_for(runtime.started.wait(), timeout=1)
            await asyncio.sleep(0)
            self.assertEqual(runtime.active, 1)
            runtime.release.set()
            await asyncio.gather(first, second)
            self.assertEqual(runtime.max_active, 1)

        asyncio.run(run())

    def test_tick_dispatches_due_proactive_through_runtime(self) -> None:
        class Runtime:
            def __init__(self):
                self.proactive = []

            async def dispatch_proactive(self, context, decision, **kwargs):
                self.proactive.append(
                    (context.session_id, decision.reason, kwargs.get("topic"))
                )
                return object()

        store = InMemoryStateStore()
        state = store.get("s1")
        state.proactive_due_at = 100.0
        store.put(state)
        runtime = Runtime()
        worker = RuntimeWorker(
            runtime=runtime,
            scheduler=Scheduler(store),
            enabled=lambda: True,
            session_ids=lambda limit: ["s1"],
            run_context=lambda session_id, now: RunContext(
                session_id=session_id, text="hello", event_time=now
            ),
            interval_seconds=lambda: 1,
            max_attempts=lambda: 3,
            base_seconds=lambda: 2,
            proactive_policy=DefaultProactivePolicy(enabled=True),
        )
        self.assertEqual(asyncio.run(worker.tick(now=100)), 1)
        self.assertEqual(runtime.proactive, [("s1", "due", None)])

    def test_tick_attaches_memory_topic_to_proactive_dispatch(self) -> None:
        from app.runtime.topics import TopicCandidate

        class Runtime:
            def __init__(self):
                self.topics = []

            async def dispatch_proactive(self, context, decision, **kwargs):
                self.topics.append(kwargs.get("topic"))
                return object()

        class Topics:
            def candidates(self, session_id, *, now, limit=1):
                return [TopicCandidate("未聊完的话题", memory_ids=("m1",))]

        store = InMemoryStateStore()
        state = store.get("s1")
        state.proactive_due_at = 100.0
        store.put(state)
        runtime = Runtime()
        worker = RuntimeWorker(
            runtime=runtime,
            scheduler=Scheduler(store),
            enabled=lambda: True,
            session_ids=lambda limit: ["s1"],
            run_context=lambda session_id, now: RunContext(
                session_id=session_id, text="hello", event_time=now
            ),
            interval_seconds=lambda: 1,
            max_attempts=lambda: 3,
            base_seconds=lambda: 2,
            proactive_policy=DefaultProactivePolicy(enabled=True),
            topic_source=Topics(),
        )
        self.assertEqual(asyncio.run(worker.tick(now=100)), 1)
        self.assertEqual(runtime.topics[0].text, "未聊完的话题")
        self.assertEqual(runtime.topics[0].memory_ids, ("m1",))

    def test_tick_clears_due_proactive_when_no_memory_topic_exists(self) -> None:
        class Runtime:
            def __init__(self):
                self.cleared = []

            def clear_proactive(self, session_id):
                self.cleared.append(session_id)

            async def dispatch_proactive(self, *args, **kwargs):
                raise AssertionError("must not dispatch without topic")

        class Topics:
            def candidates(self, session_id, *, now, limit=1):
                return []

        store = InMemoryStateStore()
        state = store.get("s1")
        state.proactive_due_at = 100.0
        store.put(state)
        runtime = Runtime()
        trace = SimpleNamespace(rows=[])
        trace.record = lambda kind, status, context: trace.rows.append((kind, status, context))
        worker = RuntimeWorker(
            runtime=runtime,
            scheduler=Scheduler(store),
            enabled=lambda: True,
            session_ids=lambda limit: ["s1"],
            run_context=lambda session_id, now: RunContext(
                session_id=session_id, text="hello", event_time=now
            ),
            interval_seconds=lambda: 1,
            max_attempts=lambda: 3,
            base_seconds=lambda: 2,
            proactive_policy=DefaultProactivePolicy(enabled=True),
            topic_source=Topics(),
            trace=trace,
        )
        self.assertEqual(asyncio.run(worker.tick(now=100)), 0)
        self.assertEqual(runtime.cleared, ["s1"])
        self.assertEqual(trace.rows, [
            ("runtime", "proactive_no_topic", {"error": "RuntimeError"}),
        ])

    def test_tick_records_scheduler_failure(self) -> None:
        class Trace:
            def __init__(self):
                self.rows = []

            def record(self, kind, status, context=None):
                self.rows.append((kind, status, context or {}))

        class BrokenScheduler:
            def due(self, session_ids, now):
                raise RuntimeError("scheduler boom")

        trace = Trace()
        worker = RuntimeWorker(
            runtime=object(),
            scheduler=BrokenScheduler(),
            enabled=lambda: True,
            session_ids=lambda limit: ["s1"],
            run_context=lambda session_id, now: RunContext(
                session_id=session_id, text="hello", event_time=now
            ),
            interval_seconds=lambda: 1,
            max_attempts=lambda: 3,
            base_seconds=lambda: 2,
            trace=trace,
        )
        self.assertEqual(asyncio.run(worker.tick(now=100)), 0)
        self.assertEqual(trace.rows[0][:2], ("runtime", "scheduler_failed"))
        self.assertEqual(trace.rows[0][2]["error"], "RuntimeError")

    def test_tick_records_dispatch_failure_and_continues(self) -> None:
        class Trace:
            def __init__(self):
                self.rows = []

            def record(self, kind, status, context=None):
                self.rows.append((kind, status, context or {}))

        class Runtime:
            async def dispatch_deferred(self, context, **kwargs):
                if context.session_id == "s1":
                    raise RuntimeError("boom")
                return object()

        store = InMemoryStateStore()
        for session_id in ("s1", "s2"):
            state = store.get(session_id)
            state.wait_until = 100
            store.put(state)
        trace = Trace()
        worker = RuntimeWorker(
            runtime=Runtime(),
            scheduler=Scheduler(store),
            enabled=lambda: True,
            session_ids=lambda limit: ["s1", "s2"],
            run_context=lambda session_id, now: RunContext(
                session_id=session_id, text="hello", event_time=now
            ),
            interval_seconds=lambda: 1,
            max_attempts=lambda: 3,
            base_seconds=lambda: 2,
            trace=trace,
        )
        self.assertEqual(asyncio.run(worker.tick(now=100)), 1)
        self.assertEqual(trace.rows[0][:2], ("runtime", "dispatch_failed"))
        self.assertEqual(trace.rows[0][2], {"error": "RuntimeError"})

    def test_direct_dispatch_dedupes_one_in_flight_session(self) -> None:
        class Runtime:
            def __init__(self):
                self.calls = 0
                self.started = None
                self.release = None

            async def dispatch_deferred(self, context, **kwargs):
                self.calls += 1
                self.started.set()
                await self.release.wait()
                return object()

        async def run():
            runtime = Runtime()
            runtime.started = asyncio.Event()
            runtime.release = asyncio.Event()
            store = InMemoryStateStore()
            store.put(SessionState("s1", wait_until=100))
            worker = RuntimeWorker(
                runtime=runtime,
                scheduler=Scheduler(store),
                enabled=lambda: True,
                session_ids=lambda limit: [],
                run_context=lambda session_id, now: RunContext(
                    session_id=session_id, text="hello", event_time=now
                ),
                interval_seconds=lambda: 1,
                max_attempts=lambda: 3,
                base_seconds=lambda: 2,
            )
            first = asyncio.create_task(worker.dispatch("s1", 100))
            await asyncio.wait_for(runtime.started.wait(), timeout=1)
            second = await worker.dispatch("s1", 100)
            self.assertIsNone(second)
            runtime.release.set()
            await first
            self.assertEqual(runtime.calls, 1)

        asyncio.run(run())


if __name__ == "__main__":
    unittest.main()
