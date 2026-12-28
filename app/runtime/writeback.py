"""Process-local delivery receipts and retryable write-back, with no model/send access.

进程内交付凭据及可重试写回；无法调用模型或发送，不新增持久化格式。
"""

from __future__ import annotations

import datetime
from dataclasses import dataclass, field
from typing import Literal

from . import transitions
from .contracts import RunResult, SessionState, SessionStateStore
from .recorder import RunRecorder
from .replay_index import ReceiptWindow


@dataclass
class DeliveryReceipt:
    """Confirmed delivery and unfinished stages; reply text never enters diagnostics.

    已确认交付及未完成阶段；回复正文不进入诊断，完成后释放。
    """

    run_id: str
    session_id: str
    moment: float
    mode: Literal["normal", "deferred", "proactive"]
    decision: str
    reason: str
    text: str = field(default="", repr=False)
    speaker_id: str = ""
    user_source_id: str = ""
    assistant_source_id: str = ""
    response_chars: int = 0
    tool_calls: tuple[str, ...] = ()
    claimed: SessionState | None = field(default=None, repr=False)
    read_through_seq: int | None = None
    state_done: bool = False
    recorder_done: bool = False
    reply_done: bool = False

    def result(self, pending: bool) -> RunResult:
        """Keep delivery true even if writes are pending / 待补写时交付状态仍为真。"""
        return RunResult(self.run_id, self.session_id, True,
                         assistant_source_id=self.assistant_source_id,
                         response_chars=self.response_chars,
                         error="writeback_pending" if pending else "")


@dataclass(frozen=True, slots=True)
class _CompletedDelivery:
    """Keep only variable result fields, with session and run already in the key."""

    assistant_source_id: str
    response_chars: int


class DeliveryWritebacks:
    """Own receipts until state and recording finish; do not schedule a second loop.

    保存凭据直到状态及记录完成；不创建第二套调度循环。
    """

    def __init__(self) -> None:
        self._sending = 0
        self._pending: dict[tuple[str, str], DeliveryReceipt] = {}
        self._completed = ReceiptWindow[tuple[str, str], _CompletedDelivery](
            lambda r: [r.assistant_source_id, r.response_chars], lambda row: _CompletedDelivery(*row),
        )

    def ensure_capacity(self, recorder: RunRecorder | None = None) -> None:
        """Check before generating and again before committing the external send."""
        self._check_slot()
        self._completed.ensure_capacity()
        check = getattr(recorder, "ensure_reply_capacity", None)
        if callable(check):
            check()

    def _check_slot(self) -> None:
        if len(self._pending) + self._sending >= 256:
            raise OSError("writeback_full")

    def reserve_send(self, recorder: RunRecorder | None) -> None:
        """Protect an in-flight host send from concurrent normal callbacks."""
        self.ensure_capacity(recorder)
        self._sending += 1

    def release_send(self) -> None:
        """Release on cancellation or immediately before synchronous receipt capture."""
        self._sending -= 1

    def remember(self, receipt: DeliveryReceipt) -> DeliveryReceipt:
        """Store the first confirmed delivery before fallible writes / 在可能失败的写入前保留首次交付。"""
        key = (receipt.session_id, receipt.run_id)
        if key not in self._pending:
            self._check_slot()
        return self._pending.setdefault(key, receipt)

    def completed(self, session_id: str, run_id: str) -> RunResult | None:
        """Read a completed run without retaining its body / 读取已完成结果，不保留正文。"""
        saved = self._completed.get((session_id, run_id)) if run_id else None
        if saved is None:
            return None
        return RunResult(run_id, session_id, True, assistant_source_id=saved.assistant_source_id,
                         response_chars=saved.response_chars)

    def pending(self, session_id: str, run_id: str) -> DeliveryReceipt | None:
        """Match only the confirmed run / 仅匹配指定运行的送达凭据。"""
        return self._pending.get((session_id, run_id))

    def for_session(self, session_id: str) -> DeliveryReceipt | None:
        """Find unfinished delivery before another background send / 后台再次发送前查找未完成交付。"""
        return next((receipt for receipt in self._pending.values()
                     if receipt.session_id == session_id), None)

    def retry(self, store: SessionStateStore, recorder: RunRecorder | None,
              session_id: str | None = None) -> int:
        """Retry unfinished stages only; return the number of completed receipts.

        仅补写未完成阶段，返回完成的凭据数；错误保留到下次调用。
        """
        completed = 0
        for key, receipt in list(self._pending.items()):
            if session_id is not None and receipt.session_id != session_id:
                continue
            try:
                self._finish(receipt, store, recorder)
                if receipt.run_id:
                    self._completed[key] = _CompletedDelivery(receipt.assistant_source_id, receipt.response_chars)
            except Exception:
                continue
            self._pending.pop(key, None)
            receipt.text = ""
            completed += 1
        return completed

    def _finish(self, receipt: DeliveryReceipt, store: SessionStateStore,
                recorder: RunRecorder | None) -> None:
        """Confirm bounded state first, then source/projection/audit / 先确认有界状态，再保存证据、投影和审计。"""
        if not receipt.state_done:
            state = store.get(receipt.session_id)
            if receipt.mode == "proactive":
                state = transitions.finish_proactive(
                    state, receipt.moment, receipt.reason, receipt.claimed,
                )
            else:
                state = transitions.mark_delivered(
                    state, receipt.moment, claimed=receipt.claimed,
                    read_through_seq=receipt.read_through_seq,
                )
            state.revision = max(0, int(state.revision or 0)) + 1
            store.put(state)
            receipt.state_done = True
        if recorder is not None and not receipt.recorder_done:
            at = datetime.datetime.fromtimestamp(
                receipt.moment, datetime.timezone.utc,
            ).isoformat(timespec="seconds")
            if not receipt.reply_done:
                if receipt.mode == "normal":
                    resume = getattr(recorder, "resume_reply", None)
                    if callable(resume):
                        resume(receipt.run_id, session_id=receipt.session_id)
                else:
                    self._record_background(receipt, recorder, at)
                receipt.reply_done = True
            if not receipt.recorder_done:
                recorder.record_delivery(
                    run_id=receipt.run_id, session_id=receipt.session_id,
                    decision=receipt.decision, reason=receipt.reason,
                    response_chars=receipt.response_chars,
                    tool_calls=receipt.tool_calls, user_source_id=receipt.user_source_id,
                    assistant_source_id=receipt.assistant_source_id, at=at,
                )
                receipt.recorder_done = True

    @staticmethod
    def _record_background(receipt: DeliveryReceipt, recorder: RunRecorder, at: str) -> None:
        """Pin success on the unfinished delivery, independent of rotating reply receipts."""
        prepare = getattr(recorder, "record_deferred_source", None)
        fields = dict(run_id=receipt.run_id, session_id=receipt.session_id,
                      text=receipt.text, speaker_id=receipt.speaker_id,
                      user_source_id=receipt.user_source_id, at=at)
        if callable(prepare):
            reply = prepare(**fields)
        else:
            # A legacy recorder owns both stages through its combined operation.
            reply = recorder.record_deferred_reply(**fields, decision=receipt.decision, reason=receipt.reason)
        receipt.assistant_source_id = reply.assistant_source_id
        receipt.response_chars = reply.response_chars
        receipt.text = ""
        receipt.recorder_done = not callable(prepare)
