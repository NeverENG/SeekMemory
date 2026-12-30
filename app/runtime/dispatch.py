"""Coordinate background execution through ports and pure state transitions.

通过端口及纯状态变化编排后台执行；不持有 AgentRuntime 或管理资源生命周期。
"""

from __future__ import annotations

import asyncio
import datetime
from dataclasses import replace
from typing import Awaitable, Callable

from . import followups, transitions
from .contracts import (
    ActionKind, ActionRequest, MemoryContext, MemoryContextRecorder, MemoryContextPort, MemoryContextRequest,
    MessageSender, ModelGateway, ProactiveDecision, RunContext, RunResult,
    RuntimeInput, SessionState, SessionStateStore, TraceSink,
)
from .actions import ActionExecutor
from .recorder import RunRecorder
from .runs import RunHandle
from .scheduler import TimingPolicy
from .send_claim import SendBlocked, SendClaim
from .unread_context import UnreadSourceReader, assemble_unread_input
from .topics import TopicCandidate
from .policy.followup import requested_followup
from .writeback import DeliveryReceipt, DeliveryWritebacks


def save_state(store: SessionStateStore, state: SessionState) -> None:
    """Persist the next revision of a detached state / 保存独立状态的下一版本。"""
    state.revision = max(0, int(state.revision or 0)) + 1
    store.put(state)


def build_context(port: MemoryContextPort | None, event: RuntimeInput,
                  moment: float, reason: str) -> MemoryContext:
    """Read context through the existing recall port / 通过已有召回端口读取上下文。"""
    if port is None:
        return MemoryContext()
    return port.build_context(MemoryContextRequest(
        session_id=event.session_id, query=event.text, speaker_id=event.speaker_id,
        private=event.private, event_time=event.event_time,
        received_at=event.received_at, now=moment, reason=reason,
    ))


class StateOperations:
    """Apply pure transitions to the injected store / 将纯状态变化保存到注入的存储。"""

    def __init__(self, store: SessionStateStore) -> None:
        self.store = store

    def apply(self, session_id: str, transition: Callable, *args, **kwargs) -> SessionState:
        """Read current state, compute and save its successor / 读取当前状态，计算并保存后继。"""
        state = self.store.get(session_id)
        updated = transition(state, *args, **kwargs)
        if updated is not state:
            save_state(self.store, updated)
        return updated


class Dispatch:
    """Own generation, delivery and their path-specific retries / 管理生成、交付及各路径的重试。"""

    def __init__(self, *, store: SessionStateStore, clock: Callable[[], float],
                 memory_context: MemoryContextPort | None, model_gateway: ModelGateway | None,
                 action_executor: ActionExecutor | None, message_sender: MessageSender | None,
                 recorder: RunRecorder | None, trace: TraceSink | None,
                 writebacks: DeliveryWritebacks,
                 context_recorder: MemoryContextRecorder | None = None,
                 source_reader: UnreadSourceReader | None = None) -> None:
        self.store = store
        self.clock = clock
        self.memory_context = memory_context
        self.model_gateway = model_gateway
        self.action_executor = action_executor
        self.message_sender = message_sender
        self.recorder = recorder
        self.trace = trace
        self.writebacks = writebacks
        self.context_recorder = context_recorder
        self.source_reader = source_reader
        self.states = StateOperations(store)

    def build_context(self, event: RuntimeInput, *, now: float, reason: str) -> MemoryContext:
        """Resolve context without knowing the host / 获取上下文，不依赖宿主。"""
        return build_context(self.memory_context, event, now, reason)

    def record_context_injection(self, context: MemoryContext) -> None:
        """Record actual context before calling the model; ordinary failures stay isolated.

        在调用模型前记录实际上下文，普通记录失败保持隔离。
        """
        if self.context_recorder is not None:
            try:
                self.context_recorder.record_context_injection(context)
            except Exception:
                self._trace("runtime", "context_record_failed", {})

    def clear_wait(self, session_id: str, now: float | None) -> SessionState:
        """Persist cleared wait/retry deadlines / 保存已清理的等待及重试期限。"""
        return self.states.apply(session_id, transitions.clear_wait, self.clock() if now is None else now)

    def claim_dispatch(self, session_id: str, source_id: str, now: float) -> int:
        """Persist an attempt before asynchronous work / 异步执行前保存尝试次数。"""
        return self.states.apply(session_id, transitions.claim_dispatch, source_id, now).dispatch_attempts

    def schedule_retry(self, session_id: str, now: float, attempts: int, **kwargs) -> SessionState:
        """Persist bounded retry without overwriting newer work / 保存有界重试，不覆盖新任务。"""
        return self.states.apply(session_id, transitions.schedule_retry, now, attempts, **kwargs)

    def mark_delivered(self, session_id: str, now: float, **kwargs) -> SessionState:
        """Persist a bounded delivery acknowledgement / 保存有界交付确认。"""
        return self.states.apply(session_id, transitions.mark_delivered, now, **kwargs)

    def _save(self, state: SessionState) -> None:
        save_state(self.store, state)

    def _completion_time(self, started: float) -> float:
        """Use a recordable end time without losing an outcome to clock faults / 时钟异常不应丢失运行结果。"""
        try:
            ended = float(self.clock())
            # Reject times that cannot be written to the UTC episode timeline.
            # 排除无法写入 UTC 审计时间线的时间值。
            datetime.datetime.fromtimestamp(ended, datetime.timezone.utc)
            return max(started, ended)
        except Exception:
            return started

    def _record_failure(self, error: BaseException, run_id: str, session_id: str,
                        user_source_id: str, moment: float, decision: str = "wait",
                        reason: str = "deferred_wait") -> None:
        """Preserve the dispatch error only if audit recovery is possible / 仅在审计可补写时保留派发原错误。"""
        at = datetime.datetime.fromtimestamp(moment, datetime.timezone.utc).isoformat(timespec="seconds")
        try:
            self.recorder.record_deferred_error(
                run_id=run_id, session_id=session_id, user_source_id=user_source_id,
                error=error, decision=decision, reason=reason, at=at,
            )
        except Exception as exc:
            pending = getattr(self.recorder, "has_pending_episode", None)
            if not callable(pending) or not pending(run_id, session_id=session_id):
                raise
            self._trace("runtime", "failure_audit_pending", {"error": type(exc).__name__})

    def _supersession_result(
        self, exc: BaseException, guard: RunHandle | None, *, run_id: str,
        session_id: str, user_source_id: str, moment: float,
        decision: str = "wait", reason: str = "deferred_wait",
    ) -> RunResult | None:
        """Separate obsolete work from actual started-action failures / 区分旧计划与已开始动作的真实失败。"""
        if guard is None or guard.is_valid():
            return None
        if isinstance(exc, asyncio.CancelledError):
            # Host cancellation propagates; supersession alone cannot retry old work.
            # 宿主取消继续上抛，覆盖状态不能为旧计划安排重试。
            raise exc
        if guard.action_started:
            self._record_failure(exc, run_id, session_id, user_source_id,
                                 self._completion_time(moment), decision, reason)
            return RunResult(run_id, session_id, False, error=type(exc).__name__)
        return RunResult(run_id, session_id, False, error="superseded")

    async def _send_text(
        self, session_id: str, text: str, *, run_id: str, callback_key: str,
        guard: SendClaim | None = None,
    ) -> bool:
        if self.action_executor is not None:
            options = {"guard": guard} if guard is not None else {}
            result = await self.action_executor.execute(
                ActionRequest(
                    session_id=session_id,
                    kind=ActionKind.SEND_TEXT,
                    text=text,
                ),
                run_id=run_id,
                callback_key=callback_key,
                at=self.clock(),
                **options,
            )
            if not result.ok:
                raise RuntimeError(result.reason or "send_failed")
            return True
        if self.message_sender is not None:
            if guard is not None:
                guard.mark_action_started()
            if not await self.message_sender.send(session_id, text):
                raise RuntimeError("send_failed")
            return True
        raise RuntimeError("runtime_port_missing")


    async def _send_claimed(
        self, claim: SendClaim, reply: str, callback_key: str,
        before_send: Callable[[], Awaitable[None]] | None,
    ) -> RunResult | None:
        """Only this claim can suppress the send. Provider errors retain their usual path."""
        if claim.handle is not None and before_send is not None:
            await before_send()
            claim.handle.raise_if_invalid()
        try:
            self.writebacks.reserve_send(self.recorder)
        except OSError:
            return RunResult(claim.run_id, claim.lane_id, False, error="writeback_pending")
        try:
            await self._send_text(
                claim.lane_id, reply, run_id=claim.run_id, callback_key=callback_key, guard=claim,
            )
        except SendBlocked as exc:
            if exc.claim is not claim:
                raise
            return RunResult(claim.run_id, claim.lane_id, False, error=exc.code)
        finally:
            self.writebacks.release_send()
        return None

    async def dispatch_deferred(
        self,
        context: RunContext,
        *,
        now: float | None = None,
        max_attempts: int = 3,
        base_seconds: float = 2.0,
        guard: RunHandle | None = None,
        before_send: Callable[[], Awaitable[None]] | None = None,
        exclusive: bool = True,
        interrupted: asyncio.Event | None = None,
        send_enabled: Callable[[], bool] | None = None,
    ) -> RunResult:
        """Claim, generate and send; retain a receipt before fallible write-back. Model/send failures retain bounded retries and cancellation propagation.

        领取、生成及发送，在可能失败的写回前保留凭据；模型或发送失败保留有界重试和取消传播。
        """
        session_id = str(context.session_id or "")
        source_id = str(context.source_id or "")
        text = str(context.text or "").strip()
        moment = self.clock() if now is None else float(now)
        run_id = str(context.run_id or "")
        state = self.store.get(session_id)
        if TimingPolicy().evaluate(state, moment) is None:
            return RunResult(run_id, session_id, False, error="not_due")
        if not text and (guard is None or self.source_reader is None):
            self.clear_wait(session_id, now)
            return RunResult(run_id, session_id, False, error="empty_source")
        if self.model_gateway is None or (
            self.action_executor is None and self.message_sender is None
        ):
            return RunResult(run_id, session_id, False, error="runtime_port_missing")
        if self.recorder is None:
            return RunResult(run_id, session_id, False, error="recorder_missing")
        if guard is not None:
            if guard.lane_id != session_id or guard.run_id != run_id:
                raise ValueError("dispatch guard does not match run")
            guard.raise_if_invalid()
        if not run_id:
            run_id = self.recorder.new_run_id()
        read_through_seq = state.last_unread_seq
        if context.retry_cursor is not None:
            read_through_seq = min(read_through_seq, max(0, context.retry_cursor))
        if guard is not None and self.source_reader is not None:
            try:
                prepared = assemble_unread_input(state, self.source_reader)
            except Exception:  # Source lookup failures must not send partial context / 读取失败不得发送残缺上下文。
                self._trace("runtime", "unread_context_unavailable", {"unread": state.unread_count})
                return RunResult(run_id, session_id, False, error="unread_context_unavailable")
            text, source_id = prepared.text, prepared.latest_source_id
            read_through_seq = prepared.read_through_seq

        if (state.last_dispatched_source_id == source_id
                and state.dispatch_attempts >= max(1, int(max_attempts))):
            self.schedule_retry(session_id, moment, state.dispatch_attempts,
                                max_attempts=max_attempts)
            return RunResult(run_id, session_id, False, error="dispatch_dead")
        attempts = self.claim_dispatch(session_id, source_id, moment)
        # Snapshot live store values to distinguish old claims from newer work.
        # 对存储原对象建立快照，以区分旧领取与新任务。
        claimed = transitions.snapshot(self.store.get(session_id))
        runtime_input = RuntimeInput(
            session_id=session_id,
            text=text,
            private=False,
            event_time=context.event_time,
            received_at=context.received_at,
        )
        generating = True
        try:
            memory = self.build_context(
                runtime_input, now=moment, reason="deferred"
            )
            if guard is not None:
                guard.raise_if_invalid()
            self.record_context_injection(memory)
            if guard is not None:
                guard.raise_if_invalid()
            reply = await self.model_gateway.complete(
                session_id, text, memory.text or None
            )
            if guard is not None:
                guard.raise_if_invalid()
            if not str(reply or "").strip():
                raise RuntimeError("empty_response")
            generating = False
            blocked = await self._send_claimed(
                SendClaim(self.store, self.writebacks, session_id, claimed, run_id, guard,
                          through=read_through_seq, enabled=send_enabled, interrupted=interrupted),
                reply, f"deferred:{run_id}", before_send,
            )
            if blocked is not None:
                # Reuse only a claim that never reached the host and cannot
                # make an older concurrent attempt valid again.
                # 仅归还未进入宿主且不会使旧并发请求重新生效的尝试。
                if exclusive and blocked.error in {"disabled", "state_unavailable", "writeback_pending"}:
                    try:
                        self.states.apply(session_id, transitions.release_unsent_attempt, claimed)
                    except Exception:
                        return RunResult(run_id, session_id, False, error="state_unavailable")
                return blocked
        except (Exception, asyncio.CancelledError) as exc:
            # A late model failure belongs to the interrupted batch, never to its replacement.
            # 旧批次生成被中断后，迟到的模型错误不能为新批次记失败或安排重试。
            if generating and interrupted is not None and interrupted.is_set():
                if isinstance(exc, asyncio.CancelledError):
                    raise
                return RunResult(run_id, session_id, False, error="superseded")
            superseded = self._supersession_result(
                exc, guard, run_id=run_id, session_id=session_id,
                user_source_id=source_id, moment=moment,
            )
            if superseded is not None:
                return superseded
            try:
                # Refresh after model/send; explicit start time remains the lower bound.
                # 模型或发送结束后刷新时间，显式开始时间仍为下界。
                moment = self._completion_time(moment)
                self.schedule_retry(
                    session_id,
                    moment,
                    attempts,
                    max_attempts=max_attempts,
                    base_seconds=base_seconds,
                    claimed=claimed,
                )
                self._record_failure(exc, run_id, session_id, source_id, moment)
                if self.trace is not None:
                    self._trace(
                        "runtime",
                        "deferred_failed",
                        {"error": type(exc).__name__, "attempt": attempts},
                    )
            finally:
                if isinstance(exc, asyncio.CancelledError):
                    raise exc
            return RunResult(
                run_id,
                session_id,
                False,
                error=type(exc).__name__,
            )

        receipt = self.writebacks.remember(DeliveryReceipt(
            run_id=run_id, session_id=session_id, moment=moment, mode="deferred",
            decision="wait", reason="deferred_wait", text=reply,
            speaker_id=str(context.bot_id or "bot"), user_source_id=source_id,
            response_chars=len(str(reply).strip()), claimed=claimed,
            read_through_seq=read_through_seq,
        ))
        # The receipt exists before reading a fallible clock or writing anything.
        # 在读取可能失败的时钟或执行写入前，交付凭据已经存在。
        receipt.moment = self._completion_time(moment)
        self.writebacks.retry(self.store, self.recorder, session_id)
        return receipt.result(self.writebacks.pending(session_id, run_id) is not None)


    async def dispatch_proactive(
        self,
        context: RunContext,
        decision: ProactiveDecision,
        *,
        topic: TopicCandidate | None = None,
        now: float | None = None,
        guard: RunHandle | None = None,
        before_send: Callable[[], Awaitable[None]] | None = None,
        send_enabled: Callable[[], bool] | None = None,
        topic_current: Callable[[], bool] | None = None,
    ) -> RunResult:
        """Generate a due proactive reply using its own prompt; retain confirmed delivery for write-back.

        使用独立提示生成到期主动回复，保留已确认交付以便补写。
        """
        moment = self.clock() if now is None else float(now)
        session_id = str(context.session_id or "")
        run_id = str(context.run_id or "")
        if not decision.should_speak:
            return RunResult(run_id, session_id, False, error="not_due")
        claimed = transitions.snapshot(self.store.get(session_id))
        key = followups.first(claimed)
        if key:
            if (topic is None or topic.kind != "requested_followup" or topic.memory_ids != (key,)
                    or self.source_reader is None or not 0 <= moment - claimed.followup_due[key] <= followups.EXPIRY):
                return RunResult(run_id, session_id, False, error="superseded")
            source = self.source_reader.sources_by_ids([key]).get(key)
            if not source or source.id != key or source.session_id != session_id or source.role != "user":
                return RunResult(run_id, session_id, False, error="superseded")
            context = replace(context, text=source.text, source_id=key)
        request = None
        if topic is not None and topic.kind == "requested_followup":
            request = requested_followup(context.text)
            if (request is None or not context.source_id or topic.memory_ids != (context.source_id,)
                    or request.message != topic.text):
                return RunResult(run_id, session_id, False, error="superseded")
        if (request is None and self.model_gateway is None) or (
            self.action_executor is None and self.message_sender is None
        ):
            return RunResult(run_id, session_id, False, error="runtime_port_missing")
        if self.recorder is None:
            return RunResult(run_id, session_id, False, error="recorder_missing")
        if guard is not None:
            if guard.lane_id != session_id or guard.run_id != run_id:
                raise ValueError("dispatch guard does not match run")
            guard.raise_if_invalid()
        if not run_id:
            run_id = self.recorder.new_run_id()
        topic_text = str(topic.text if topic is not None else "").strip()
        runtime_input = RuntimeInput(
            session_id=session_id,
            text=topic_text or context.text,
            event_time=context.event_time,
            received_at=context.received_at,
        )
        claim = SendClaim(self.store, self.writebacks, session_id, claimed, run_id, guard,
                          enabled=send_enabled, topic_current=topic_current)
        generating = request is None
        try:
            if request is not None:
                # Never pass a reminder or related private memories into a model prompt.
                reply = request.message
            else:
                memory = self.build_context(runtime_input, now=moment, reason="proactive")
                prompt = (memory.text or "").strip()
                if topic_text:
                    prompt = (
                        f"{prompt}\n\n主动由头（来自记忆）：{topic_text}"
                    ).strip()
                if guard is not None:
                    guard.raise_if_invalid()
                self.record_context_injection(memory)
                if guard is not None:
                    guard.raise_if_invalid()
                reply = await self.model_gateway.complete(
                    session_id, prompt or context.text, None
                )
                if guard is not None:
                    guard.raise_if_invalid()
                if not str(reply or "").strip():
                    raise RuntimeError("empty_response")
            generating = False
            blocked = await self._send_claimed(claim, reply, f"proactive:{run_id}", before_send)
            if blocked is not None:
                return blocked
        except (Exception, asyncio.CancelledError) as exc:
            superseded = self._supersession_result(
                exc, guard, run_id=run_id, session_id=session_id,
                user_source_id=context.source_id, moment=moment,
                decision="proactive", reason=decision.reason,
            )
            if superseded is not None:
                return superseded
            try:
                # A model failure belongs only to the topic that is still eligible.
                # 生成失败只消耗仍有效的原话题机会，已进入发送的动作按实际结果处理。
                if generating and topic_current is not None:
                    try:
                        claim.raise_if_invalid()
                    except SendBlocked as revoked:
                        return RunResult(run_id, session_id, False, error=revoked.code)
                moment = self._completion_time(moment)
                state = transitions.snapshot(self.store.get(session_id))
                if not transitions.proactive_changed(state, claimed):
                    state.last_proactive_at = max(state.last_proactive_at, moment)
                    state.proactive_attempts = int(state.proactive_attempts or 0) + 1
                    state.last_action = "wait"
                    state.last_reason = decision.reason
                    self._save(state)
                self._record_failure(exc, run_id, session_id, context.source_id,
                                     moment, "proactive", decision.reason)
            finally:
                if isinstance(exc, asyncio.CancelledError):
                    raise exc
            return RunResult(run_id, session_id, False, error=type(exc).__name__)

        receipt = self.writebacks.remember(DeliveryReceipt(
            run_id=run_id, session_id=session_id, moment=moment, mode="proactive",
            decision="proactive", reason=decision.reason, text=reply,
            speaker_id=str(context.bot_id or "bot"), user_source_id=context.source_id,
            response_chars=len(str(reply).strip()), claimed=claimed,
        ))
        receipt.moment = self._completion_time(moment)
        self.writebacks.retry(self.store, self.recorder, session_id)
        return receipt.result(self.writebacks.pending(session_id, run_id) is not None)

    def _trace(self, *args, **kwargs) -> None:
        """Keep diagnostics outside business failure handling / 诊断不影响业务失败处理。"""
        try:
            if self.trace is not None:
                self.trace.record(*args, **kwargs)
        except Exception:
            pass
