"""Runtime facade for input, state, execution and write-back.

输入、状态、执行与写回的运行时入口；资源由组装方管理。
"""

from __future__ import annotations

import asyncio
import datetime
from dataclasses import dataclass, replace
from typing import Awaitable, Callable

from . import followups
from .contracts import (
    ActionKind,
    ActionRequest,
    MemoryContext,
    MemoryContextRecorder,
    MemoryContextPort,
    MemoryContextRequest,
    MessageSender,
    ProactiveDecision,
    ModelGateway,
    RunContext,
    AttentionDecision,
    AttentionLevel,
    RunDecision,
    RunPolicy,
    RunResult,
    RunKind,
    RunTrigger,
    RuntimeInput,
    SessionState,
    UserRunReceipt,
    SessionStateStore,
    TraceSink,
    WakeAction,
)
from .actions import ActionExecutor
from .admission import RunAdmission
from .foreground import ForegroundScheduler
from .contracts.scheduling import SchedulingPolicy
from .recorder import RecordedReply, RunRecorder
from .policy.attention import DefaultAttentionPolicy
from .runs import RunHandle
from .unread_context import UnreadSourceReader
from .topics import TopicCandidate
from .writeback import DeliveryReceipt, DeliveryWritebacks
from .episode import normalize_tool_calls

from . import transitions
from .transitions import MAX_FOLLOWUP_SPEAKERS
from .dispatch import Dispatch, StateOperations, build_context, save_state


@dataclass(frozen=True)
class _Observation:
    """Attention result and its saved state / 注意力结果及其已保存状态。"""

    state: SessionState
    decision: RunDecision


class AgentRuntime:
    """Keep caller-facing input, state and execution methods; internal dispatch owns no facade reference.

    保留对外输入、状态及执行方法，内部执行不持有整个入口对象。
    """

    def __init__(
        self,
        store: SessionStateStore,
        policy: DefaultAttentionPolicy | None = None,
        trace: TraceSink | None = None,
        clock: Callable[[], float] | None = None,
        memory_context: MemoryContextPort | None = None,
        wait_seconds: float = 0.0,
        model_gateway: ModelGateway | None = None,
        action_executor: ActionExecutor | None = None,
        message_sender: MessageSender | None = None,
        recorder: RunRecorder | None = None,
        *, context_recorder: MemoryContextRecorder | None = None,
        run_control_enabled: bool = False,
        run_policy: RunPolicy | None = None,
        scheduling_policy: SchedulingPolicy | None = None,
        source_reader: UnreadSourceReader | None = None,
    ) -> None:
        self.store = store
        self.policy = policy or DefaultAttentionPolicy()
        self.trace = trace
        self.clock = clock or (lambda: 0.0)
        self.memory_context = memory_context
        self.wait_seconds = max(0.0, float(wait_seconds))
        self.model_gateway = model_gateway
        self.action_executor = action_executor
        self.message_sender = message_sender
        self.recorder = recorder
        self.source_reader = source_reader
        self.context_recorder = context_recorder
        self._writebacks = DeliveryWritebacks()
        self._active_deferred: dict[str, set[asyncio.Event]] = {}
        self.foreground = ForegroundScheduler(scheduling_policy)
        if run_control_enabled and recorder is None:
            raise ValueError("run control requires a recorder for Source identity")
        self._run_admission = RunAdmission(run_policy, trace) if run_control_enabled else None

    def begin_run(self, lane_id: str, trigger: RunTrigger, *, receipt: UserRunReceipt | None = None) -> RunHandle | None:
        """Admit execution on an isolated lane; user runs require the original acceptance receipt.

        为隔离的 lane 准入执行；用户运行须提供原始接纳回执。
        """
        if self._run_admission is None:
            return None
        return self._run_admission.begin(self.store.get(lane_id), trigger, receipt)

    def current_run(self, lane_id: str) -> RunHandle | None:
        """Read current work without creating a run / 只读当前运行，不创建运行。"""
        return self._run_admission.current(lane_id) if self._run_admission is not None else None

    def finish_run(self, handle: RunHandle) -> None:
        """Release only the exact active handle / 仅释放当前同一句柄。"""
        if self._run_admission is not None:
            self._run_admission.finish(handle)

    def supersede_run(self, lane_id: str, run_id: str, reason: str = "superseded") -> bool:
        """Logically supersede matching work without aborting a host task / 逻辑覆盖匹配运行，不终止宿主任务。"""
        return (self._run_admission.supersede(lane_id, run_id, reason)
                if self._run_admission is not None else False)

    def build_context(self, event: RuntimeInput, *, now: float | None = None,
                      reason: str = "inbound") -> MemoryContext:
        """Build read-only memory context / 构建只读记忆上下文。"""
        moment = self.clock() if now is None else float(now)
        return build_context(self.memory_context, event, moment, reason)

    def record_context_injection(self, context: MemoryContext) -> None:
        """Forward actual context inclusion through the optional generic capability.

        通过可选通用能力转发实际上下文包含情况，不包含记忆领域规则。
        """
        if self.context_recorder is not None:
            try:
                self.context_recorder.record_context_injection(context)
            except Exception:
                self._trace("runtime", "context_record_failed", {})

    def _save(self, state: SessionState) -> None:
        save_state(self.store, state)

    async def _send_text(self, session_id: str, text: str, *, run_id: str, callback_key: str) -> bool:
        return await self._dispatcher()._send_text(session_id, text, run_id=run_id, callback_key=callback_key)

    def observe(self, event: RuntimeInput, *, now: float | None = None) -> RunDecision:
        """Evaluate a non-stale event and persist the decision / 判断非过期事件并保存决策。"""
        moment = self.clock() if now is None else float(now)
        return self._observe(event, moment).decision

    def observe_with_cursor(self, event: RuntimeInput, *, now: float | None = None) -> UserRunReceipt:
        """Freeze the observed cursor before a host buffers the input / 在宿主缓冲前固定本次观察的游标。"""
        observed = self._observe(event, self.clock() if now is None else float(now))
        cursor = None if observed.decision.reason == "stale_event" else observed.state.last_unread_seq
        return UserRunReceipt(observed.decision, read_through_seq=cursor)

    def _observe(self, event: RuntimeInput, moment: float, *, source_id: str = "") -> _Observation:
        """Return the saved snapshot without another store read / 返回已保存快照，不再次读取存储。"""
        state = self.store.get(event.session_id)
        if source_id and source_id in state.unread_sources.values():
            return _Observation(state, RunDecision(WakeAction.IGNORE, "replayed_event"))
        event_time = float(event.event_time or 0.0)
        if event_time > 0 and state.last_event_at > event_time:
            if self.trace is not None:
                self._trace("runtime", "stale_event", {
                    "event_time": event_time, "last_event_at": state.last_event_at,
                })
            return _Observation(state, RunDecision(WakeAction.IGNORE, "stale_event"))
        state = transitions.observe_event(state, event, moment)
        if source_id:
            state.unread_sources[str(state.last_unread_seq)] = source_id
        decision = self.policy.evaluate(event, state, moment)
        state = transitions.apply_attention(state, decision, moment, self.wait_seconds)
        self._save(state)
        # Later segments can replace last_reason, but cannot revive a cancelled send.
        # 后续分段可以改变最近原因，不能让已失效的旧回复重新生效。
        if decision.reason in ("unfinished_turn", "reply_paused") or (
            decision.reason in ("no_reply_requested", "reply_cancelled")
            and decision.attention is AttentionLevel.PRIVATE
            and not state.next_retry_at
        ):
            self._interrupt_deferred(event.session_id)
        result = decision.runtime_decision()
        if self.trace is not None:
            self._trace("runtime", result.action.value, {
                "reason": result.reason, "unread": state.unread_count,
                "ignored_streak": state.ignored_streak,
            })
        return _Observation(state, result)

    def accept_user(
        self,
        event: RuntimeInput,
        *,
        event_id: str = "",
        deferred: bool = False,
        now: float | None = None,
        decision: RunDecision | UserRunReceipt | None = None,
    ) -> UserRunReceipt:
        """Record user evidence and projection, then evaluate attention; return the accepted read cursor.

        记录用户证据及投影后判断注意力，返回接收时的已读确认位置。
        """
        admission = self._run_admission
        if admission is not None and not str(event.text or "").strip():
            return UserRunReceipt(RunDecision(WakeAction.IGNORE, "empty_text"))
        if admission is not None:
            if decision is not None:
                raise ValueError("run admission owns attention evaluation")
            if not (event_id or event.event_id):
                raise ValueError("run admission requires a stable event ID")
        recorded = None
        if self.recorder is not None:
            seen_at = event.event_time or event.received_at
            at = (
                datetime.datetime.fromtimestamp(
                    float(seen_at), datetime.timezone.utc
                ).isoformat(timespec="seconds")
                if float(seen_at or 0.0) > 0
                else ""
            )
            recorded = self.recorder.record_user(
                session_id=event.session_id,
                text=event.text,
                speaker_id=event.speaker_id,
                event_id=event_id or (event.event_id if admission is not None else ""),
                at=at,
                deferred=deferred,
            )
        if admission is None:
            if decision is None:
                decision = self.observe_with_cursor(event, now=now)
            if isinstance(decision, UserRunReceipt):
                cursor = decision.read_through_seq
                decision = decision.decision
            else:
                # Legacy hosts supply a bare decision / 兼容只传决策的旧宿主。
                cursor = None if decision.reason == "stale_event" else self.store.get(event.session_id).last_unread_seq
            return UserRunReceipt(
                decision, recorded.source_id if recorded else "", recorded.turn_id if recorded else "", cursor,
            )
        if not admission.prepare(recorded):
            return UserRunReceipt(
                RunDecision(WakeAction.IGNORE, "replayed_event"), recorded.source_id, recorded.turn_id,
            )
        moment = self.clock() if now is None else float(now)
        observed = self._observe(event, moment, source_id=recorded.source_id)
        admission.complete(recorded.source_id)
        receipt = UserRunReceipt(observed.decision, recorded.source_id, recorded.turn_id)
        if observed.decision.reason not in ("stale_event", "replayed_event"):
            receipt = replace(receipt, read_through_seq=observed.state.last_unread_seq)
            admission.accept(observed.state, RunTrigger(RunKind.USER, event, moment), receipt)
        return receipt

    def record_reply(
        self,
        *,
        run_id: str,
        session_id: str,
        text: str,
        speaker_id: str,
        turn_id: str = "",
        reply_to: str = "",
        at: str = "",
        recall_ids=(),
    ) -> RecordedReply | None:
        """Write assistant stages through the single recorder / 通过唯一记录器写入助手各阶段。"""
        if self.recorder is None:
            return None
        try:
            return self.recorder.record_reply(
                run_id=run_id, session_id=session_id, text=text, speaker_id=speaker_id,
                turn_id=turn_id, reply_to=reply_to, at=at, recall_ids=recall_ids,
            )
        except Exception:
            # Bind host delivery to the prepared ID even when persistence failed.
            # 持久写入失败时仍把宿主交付关联到已准备编号。
            prepared = getattr(self.recorder, "prepared_reply", None)
            reply = prepared(run_id, session_id=session_id) if callable(prepared) else None
            if reply is None:
                raise
            return reply

    def delivery_completed(self, session_id: str, run_id: str) -> bool:
        """Check the completed receipt without retrying pending writes or reading the clock."""
        return self._writebacks.completed(session_id, run_id) is not None

    def record_delivery(
        self,
        *,
        run_id: str,
        session_id: str,
        decision: str,
        reason: str,
        response_chars: int = 0,
        tool_calls=(),
        user_source_id: str = "",
        assistant_source_id: str = "",
        read_through_seq: int | None = None,
        now: float | None = None,
    ) -> None:
        """Retain confirmed delivery before state/audit writes; failures remain retryable / 状态及审计写入前保留已确认交付，失败可补写。"""
        if self.delivery_completed(session_id, run_id):
            return
        if self._writebacks.pending(session_id, run_id) is not None:
            # Replay repairs the original receipt even if the clock is now unavailable.
            # 重复确认只补写原凭据，不依赖当前时钟和回调内容。
            self._writebacks.retry(self.store, self.recorder, session_id)
            return
        if run_id:
            self._writebacks.ensure_capacity()
        moment = self.clock() if now is None else float(now)
        self._writebacks.remember(DeliveryReceipt(
            run_id=run_id, session_id=session_id, moment=moment, mode="normal",
            decision=decision, reason=reason, response_chars=response_chars,
            tool_calls=normalize_tool_calls(tool_calls), user_source_id=user_source_id,
            assistant_source_id=assistant_source_id, read_through_seq=read_through_seq,
        ))
        self._writebacks.retry(self.store, self.recorder, session_id)

    def record_error(
        self,
        *,
        run_id: str,
        session_id: str,
        decision: str,
        reason: str,
        error: object = "",
        user_source_id: str = "",
        assistant_source_id: str = "",
    ) -> None:
        """Write safe normal-run failure metadata through the recorder / 通过记录器写入安全的普通运行失败信息。"""
        if self.recorder is None:
            return
        self.recorder.record_error(
            run_id=run_id,
            session_id=session_id,
            decision=decision,
            reason=reason,
            error=error,
            user_source_id=user_source_id,
            assistant_source_id=assistant_source_id,
        )

    async def dispatch_deferred(self, context: RunContext, *, now: float | None = None,
                                max_attempts: int = 3, base_seconds: float = 2.0,
                                before_send: Callable[[], Awaitable[None]] | None = None,
                                send_enabled: Callable[[], bool] | None = None) -> RunResult:
        """Execute one deferred run through injected ports / 通过注入端口执行一次延迟回复。"""
        pending = self._retry_before_dispatch(context)
        if pending is not None:
            return pending
        lane = context.session_id
        handle = None
        if self._run_admission is not None:
            now = self.clock() if now is None else float(now)
            handle = self.begin_run(lane, RunTrigger(RunKind.DEFERRED, None, now))
            if handle is None:
                return RunResult(context.run_id, lane, False, error="run_busy")
        active = self._active_deferred.setdefault(lane, set())
        interrupted = asyncio.Event()
        active.add(interrupted)
        try:
            # Without admission, reusing an older live attempt number revives a stale reply.
            # 无准入时复用并发旧任务的尝试编号，会让它重新通过发送检查。
            return await self._dispatcher().dispatch_deferred(
                replace(context, run_id=handle.run_id) if handle else context,
                now=now, max_attempts=max_attempts, base_seconds=base_seconds,
                guard=handle, before_send=before_send, send_enabled=send_enabled,
                exclusive=handle is not None or len(active) == 1, interrupted=interrupted,
            )
        finally:
            active.remove(interrupted)
            if not active:
                del self._active_deferred[lane]
            if handle is not None:
                self.finish_run(handle)

    def _interrupt_deferred(self, session_id: str) -> None:
        """Disarm only runs already in flight / 仅撤销当前正在执行的发送资格。"""
        for interrupted in self._active_deferred.get(session_id, ()):
            interrupted.set()

    async def dispatch_proactive(self, context: RunContext, decision: ProactiveDecision, *,
                                 topic: TopicCandidate | None = None, now: float | None = None,
                                 before_send: Callable[[], Awaitable[None]] | None = None,
                                 send_enabled: Callable[[], bool] | None = None,
                                 topic_current: Callable[[], bool] | None = None) -> RunResult:
        """Execute one proactive run with its own policy / 按主动策略执行一次主动发言。"""
        pending = self._retry_before_dispatch(context)
        if pending is not None:
            return pending
        if self._run_admission is None:
            return await self._dispatcher().dispatch_proactive(
                context, decision, topic=topic, now=now, send_enabled=send_enabled, topic_current=topic_current,
            )
        moment = self.clock() if now is None else float(now)
        handle = self.begin_run(context.session_id, RunTrigger(RunKind.PROACTIVE, None, moment))
        if handle is None:
            return RunResult(context.run_id, context.session_id, False, error="run_busy")
        try:
            return await self._dispatcher().dispatch_proactive(
                replace(context, run_id=handle.run_id), decision, topic=topic, now=moment, guard=handle,
                before_send=before_send, send_enabled=send_enabled, topic_current=topic_current,
            )
        finally:
            self.finish_run(handle)

    def schedule_proactive(self, session_id: str, delay_seconds: float, *, now: float | None = None) -> SessionState:
        """Persist an explicit proactive due time / 保存明确的主动发言时间。"""
        moment = self.clock() if now is None else float(now)
        return StateOperations(self.store).apply(session_id, transitions.schedule_proactive, delay_seconds, moment)

    def update_followups(self, session_id: str, *, text: str, speaker: str, source_id: str,
                         idle: float, now: float) -> SessionState:
        """Apply an authorized private message to this session's independent requests."""
        if self.source_reader is None:
            return self.store.get(session_id)
        return StateOperations(self.store).apply(session_id, followups.update, self.source_reader,
                                                 text=text, speaker=speaker, source_id=source_id,
                                                 idle=idle, now=now)

    def discard_proactive(self, session_id: str) -> SessionState:
        """Discard an expired or invalid opportunity without cancelling later items."""
        state = self.store.get(session_id)
        if state.followup_due:
            return StateOperations(self.store).apply(session_id, followups.consume, followups.first(state))
        return self.clear_proactive(session_id)

    def clear_proactive(self, session_id: str) -> SessionState:
        """Cancel the proactive marker / 取消主动发言标记。"""
        return StateOperations(self.store).apply(session_id, transitions.clear_proactive)

    def clear_wait(self, session_id: str, now: float | None = None) -> SessionState:
        """Clear wait/retry deadlines / 清理等待和重试期限。"""
        moment = self.clock() if now is None else now
        state = StateOperations(self.store).apply(session_id, transitions.clear_wait, moment)
        self._interrupt_deferred(session_id)
        return state

    def claim_dispatch(self, session_id: str, source_id: str, now: float | None = None) -> int:
        """Persist the attempt before any await / 在异步执行之前保存尝试次数。"""
        moment = self.clock() if now is None else now
        return StateOperations(self.store).apply(session_id, transitions.claim_dispatch, source_id, moment).dispatch_attempts

    def schedule_retry(self, session_id: str, now: float, attempts: int,
                       max_attempts: int = 3, base_seconds: float = 2.0,
                       cap_seconds: float = 60.0, claimed: SessionState | None = None) -> SessionState:
        """Retry old work without replacing newer deadlines / 重试旧任务，不替换新期限。"""
        return StateOperations(self.store).apply(session_id, transitions.schedule_retry, now, attempts,
            max_attempts=max_attempts, base_seconds=base_seconds, cap_seconds=cap_seconds, claimed=claimed)

    @staticmethod
    def _pending_changed(state: SessionState, claimed: SessionState) -> bool:
        return transitions.pending_changed(state, claimed)

    def mark_delivered(self, session_id: str, now: float | None = None, *,
                       claimed: SessionState | None = None, read_through_seq: int | None = None) -> SessionState:
        """Acknowledge delivered input without clearing newer work / 确认已交付输入，不清除新任务。"""
        moment = self.clock() if now is None else now
        return StateOperations(self.store).apply(session_id, transitions.mark_delivered, moment,
                                                 claimed=claimed, read_through_seq=read_through_seq)

    def _dispatcher(self) -> Dispatch:
        """Bind current ports without exposing this facade / 绑定当前端口，不传递整个入口对象。"""
        return Dispatch(store=self.store, clock=self.clock, memory_context=self.memory_context,
                        model_gateway=self.model_gateway, action_executor=self.action_executor,
                        message_sender=self.message_sender, recorder=self.recorder, trace=self.trace,
                        writebacks=self._writebacks, context_recorder=self.context_recorder,
                        source_reader=self.source_reader)

    def retry_writebacks(self) -> int:
        """Retry writes without model/send access, including with speaking disabled.

        只补写，不调用模型或发送；关闭后台发言时仍可调用，返回完成项数。
        """
        completed = 0
        retry = getattr(self.recorder, "retry_pending", None)
        if callable(retry):
            completed += retry()
        return completed + self._writebacks.retry(self.store, self.recorder)

    def _retry_before_dispatch(self, context: RunContext) -> RunResult | None:
        """Finish old delivery before starting new background work / 后台新任务开始前补完旧交付。"""
        session_id, run_id = context.session_id, context.run_id
        # Anonymous retries only repair the previous delivery on this pass.
        # 未指定运行编号的重试沿用旧行为，本轮只补写已有交付。
        previous = self._writebacks.for_session(session_id) if not run_id else None
        self.retry_writebacks()
        if previous is not None:
            return previous.result(self._writebacks.pending(session_id, previous.run_id) is not None)
        if run_id:
            completed = self._writebacks.completed(session_id, run_id)
            if completed is not None:
                return completed
            own = self._writebacks.pending(session_id, run_id)
            if own is not None:
                return own.result(True)
        if self._writebacks.for_session(session_id) is not None:
            return RunResult(run_id, session_id, False, error="writeback_pending")
        try:
            self._writebacks.ensure_capacity(self.recorder)
        except OSError:
            return RunResult(run_id, session_id, False, error="writeback_pending")
        return None

    def _trace(self, *args, **kwargs) -> None:
        """Keep diagnostic failures separate from state changes / 诊断失败与状态变化分开。"""
        try:
            if self.trace is not None:
                self.trace.record(*args, **kwargs)
        except Exception:
            pass
