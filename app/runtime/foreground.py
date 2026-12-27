"""Single-owner, process-local foreground admission / 单所有者的进程内前台准入。"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field, replace
from uuid import uuid4

from .contracts.scheduling import SchedulingPolicy, TaskPriority, TaskStatus, TaskView
from .policy.scheduling import DefaultSchedulingPolicy


@dataclass
class _Task:
    task_id: str
    agent_id: str
    lane_id: str
    priority: TaskPriority
    status: TaskStatus = TaskStatus.READY
    generation: int = 0
    yield_requests: set[str] = field(default_factory=set)

    def view(self) -> TaskView:
        return TaskView(self.task_id, self.agent_id, self.lane_id, self.priority, self.status, self.generation)


class ForegroundScheduler:
    """Manage cooperative steps on one event-loop thread, without executing or persisting work.

    A caller saves its own progress and checks external actions before acknowledging yield.
    Waiting for external I/O does not imply a safe point or release the slot.
    """

    def __init__(self, policy: SchedulingPolicy | None = None) -> None:
        self._policy = policy or DefaultSchedulingPolicy()
        self._tasks: dict[str, _Task] = {}
        self._ready: list[str] = []
        self._current: str | None = None
        self._consecutive_interactive = 0
        self._changed = asyncio.Event()

    def _notify(self) -> None:
        self._changed.set()
        self._changed = asyncio.Event()

    def submit(self, agent_id: str, lane_id: str, priority: TaskPriority) -> TaskView:
        """Register a pending unit; higher-priority arrivals request, but do not perform, yield."""
        if not agent_id or not lane_id or not isinstance(priority, TaskPriority):
            raise ValueError("agent, lane and priority are required")
        task = _Task(uuid4().hex, agent_id, lane_id, priority)
        # Consult the policy before publishing work that the caller cannot yet identify.
        self._request_if_higher(task.view())
        self._tasks[task.task_id] = task
        self._ready.append(task.task_id)
        self._notify()
        return task.view()

    def current(self) -> TaskView | None:
        task = self._tasks.get(self._current) if self._current is not None else None
        return task.view() if task is not None else None

    def view(self, task_id: str) -> TaskView | None:
        task = self._tasks.get(task_id)
        return task.view() if task is not None else None

    async def claim_when_ready(self, task_id: str, *, invalidated: asyncio.Event | None = None) -> TaskView | None:
        """Wait without polling for this task to become the next admitted task / 无轮询等待任务准入。"""
        task = self._tasks.get(task_id)
        if task is None:
            return None
        # A competing claimant can admit, yield and resume before this coroutine wakes.
        generation = task.generation
        while invalidated is None or not invalidated.is_set():
            if self._tasks.get(task_id) is not task or task.generation != generation:
                return None
            if task.status is not TaskStatus.READY:
                return None
            if self._current is None:
                ready = tuple(self._tasks[item].view() for item in self._ready)
                selected = self._pick_ready(ready)
                if selected == task_id:
                    return self._admit(selected)
            changed = self._changed
            if invalidated is None:
                await changed.wait()
                continue
            waits = [asyncio.create_task(event.wait()) for event in (changed, invalidated)]
            try:
                await asyncio.wait(waits, return_when=asyncio.FIRST_COMPLETED)
            finally:
                for waiter in waits:
                    waiter.cancel()
                await asyncio.gather(*waits, return_exceptions=True)
        return None

    def _pick_ready(self, ready: tuple[TaskView, ...]) -> str | None:
        selected = self._policy.pick(ready, self._consecutive_interactive)
        if ready and selected not in {task.task_id for task in ready}:
            raise ValueError("scheduling policy must select a ready task")
        return selected

    def claim_next(self) -> TaskView | None:
        """Grant exactly one foreground slot; a yield request alone never releases it."""
        if self._current is not None:
            return None
        ready = tuple(self._tasks[task_id].view() for task_id in self._ready)
        task_id = self._pick_ready(ready)
        if task_id is None:
            return None
        return self._admit(task_id)

    def _admit(self, task_id: str) -> TaskView:
        self._ready.remove(task_id)
        task = self._tasks[task_id]
        task.generation += 1
        task.status = TaskStatus.RUNNING
        self._current = task_id
        self._consecutive_interactive = (self._consecutive_interactive + 1
                                         if task.priority is TaskPriority.INTERACTIVE else 0)
        return task.view()

    def _request_if_higher(self, incoming: TaskView) -> None:
        active = self._tasks.get(self._current) if self._current is not None else None
        if active is None:
            return
        # Evaluate each arrival against the running owner, independently of other requests.
        running = replace(active.view(), status=TaskStatus.RUNNING)
        if self._policy.should_yield(running, incoming):
            active.yield_requests.add(incoming.task_id)
            active.status = TaskStatus.YIELD_REQUESTED

    def yield_at_checkpoint(self, task_id: str, *, generation: int | None = None) -> bool:
        """Acknowledge a safe point only for the current task; the caller retains its progress."""
        task = self._tasks.get(task_id)
        if task is None or (generation is not None and generation != task.generation):
            return False
        if self._current != task_id or task.status is not TaskStatus.YIELD_REQUESTED:
            return False
        task.yield_requests.clear()
        task.status = TaskStatus.SUSPENDED
        self._current = None
        self._notify()
        return True

    def resume(self, task_id: str, *, generation: int | None = None) -> bool:
        """Requeue only after the workload has verified its own resume cursor and external state."""
        task = self._tasks.get(task_id)
        if task is None or (generation is not None and generation != task.generation):
            return False
        if task.status is not TaskStatus.SUSPENDED:
            return False
        # Evaluate a proposed ready view while the actual task remains retryable.
        self._request_if_higher(replace(task.view(), status=TaskStatus.READY))
        task.status = TaskStatus.READY
        self._ready.append(task_id)
        self._notify()
        return True

    def finish(self, task_id: str, *, generation: int | None = None) -> bool:
        """Release the exact current task after its external effects have settled."""
        task = self._tasks.get(task_id)
        if task is None or (generation is not None and generation != task.generation):
            return False
        if self._current != task_id:
            return False
        self._current = None
        del self._tasks[task_id]
        self._notify()
        return True

    def abandon(self, task_id: str, *, generation: int | None = None) -> bool:
        """Remove non-running work; never represent an in-flight action as cancelled."""
        task = self._tasks.get(task_id)
        if task is None or (generation is not None and generation != task.generation):
            return False
        if task_id == self._current:
            return False
        if task.status is TaskStatus.READY:
            self._ready.remove(task_id)
        del self._tasks[task_id]
        active = self._tasks.get(self._current) if self._current is not None else None
        if active is not None and task_id in active.yield_requests:
            active.yield_requests.remove(task_id)
            if not active.yield_requests:
                active.status = TaskStatus.RUNNING
        self._notify()
        return True
