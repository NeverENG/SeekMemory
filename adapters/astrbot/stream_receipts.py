"""Event-local observations of final platform sends in AstrBot 4.30.5.

仅观察当前事件的正式发送，草稿、生成器结束和宿主操作标记都不是送达回执。
"""
from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import logging
import weakref

from .runtime import AstrBotRuntimeAdapter as Host
from .turns import PendingReply

_SOURCES = "astrbot.core.platform.sources."
_TG = _SOURCES + "telegram.tg_event"
_QQ = _SOURCES + "qqofficial.qqofficial_message_event"
_QQ_WEBHOOK = _SOURCES + "qqofficial_webhook.qo_webhook_event"


def transport(event) -> str:
    """Only use known native methods whose awaited final sends have a success contract."""
    module = type(event).__module__
    if module == _TG:
        method, native = "_send_text_chunks", _TG
    elif (module in (_QQ, _QQ_WEBHOOK)
          and type(event.message_obj.raw_message).__name__ == "C2CMessage"):
        method, native = "_post_send", _QQ
    else:
        return ""
    for name in ("send_streaming", method):
        if name in vars(event) or getattr(getattr(type(event), name, None), "__module__", "") != native:
            return ""
    return method


class _AnswerDigest:
    def __init__(self) -> None:
        self.body = hashlib.sha256()
        self.stripped = b""

    def update(self, text: str) -> None:
        # Match capture_reply's strip() across chunk boundaries without
        # retaining content or losing significant spaces between words.
        if not self.stripped:
            text = text.lstrip()
        content = text.rstrip()
        if content:
            self.body.update(content.encode())
            self.stripped = self.body.digest()
        self.body.update(text[len(content):].encode())


@dataclass
class StreamReceipt:
    binding: PendingReply
    complete: bool = False
    valid: bool = True
    final: bool = False
    offered: object = field(default_factory=hashlib.sha256, repr=False)
    submitted: object = field(default_factory=hashlib.sha256, repr=False)
    answer: _AnswerDigest = field(default_factory=_AnswerDigest, repr=False)
    segment: _AnswerDigest | None = field(default=None, repr=False)

    def present(self, chunk) -> None:
        """Hash the full presentation for transport and only the answer for capture."""
        kind = getattr(chunk, "type", None)
        if kind == "break":
            # The tool loop may report only the final LLM answer. The platform
            # must still accept all segments, including pre-tool narration.
            self.segment = _AnswerDigest()
            return
        for part in getattr(chunk, "chain", ()) or ():
            text = getattr(part, "text", None)
            if not isinstance(text, str):
                continue
            self.offered.update(text.encode())
            if kind in ("reasoning", "tool_call", "tool_call_result"):
                continue
            self.answer.update(text)
            if self.segment is not None:
                self.segment.update(text)

    def matches(self, pending: PendingReply) -> bool:
        expected = hashlib.sha256(pending.text.encode()).digest()
        return (self.valid and self.final and self.complete
                and self.binding.generation is pending.generation
                and self.binding.event_id == pending.event_id
                and self.binding.session_id == pending.session_id
                and self.binding.user_source_id == pending.user_source_id
                and self.binding.turn_id == pending.turn_id
                and self.binding.cursor == pending.cursor
                and self.binding.run_id == pending.run_id
                and self.submitted.digest() == self.offered.digest()
                and (self.answer.stripped == expected
                     or (self.segment is not None and self.segment.stripped == expected)))


class _TelegramMessages:
    """A per-call facade. Do not replace the bot's shared client or its methods."""

    def __init__(self, client, peer: str) -> None:
        self.client = client
        self.peer = peer
        self.accepted = False
        self.valid = True

    async def send_message(self, **kwargs):
        message = await self.client.send_message(**kwargs)
        mid = getattr(message, "message_id", None)
        if (type(mid) is not int or mid <= 0
                or str(getattr(getattr(message, "chat", None), "id", None)) != self.peer):
            self.valid = False
        self.accepted = True
        return message


def watch(event, owner, receipt: StreamReceipt, method: str) -> None:
    """Wrap one adapter send. Never retry a transport call or change shared SDK objects."""
    ref = weakref.ref(event)
    sender = type(event).send_streaming
    original = getattr(type(event), method)
    binding = receipt.binding

    async def send(*args, **kwargs):
        target = ref()
        del target.send_streaming
        if method in vars(target):
            receipt.valid = False
        else:
            setattr(target, method, observe)
        succeeded = False
        try:
            result = await sender(target, *args, **kwargs)
            succeeded = True
            return result
        finally:
            if vars(target).get(method) is observe:
                delattr(target, method)
            host = owner()
            if host and binding.matches(target, host._bindings.run_tracer.run_id(target), host.turns.generation):
                Host.set_extra(target, "_seekmemory_open_stream", None)
                if not (succeeded and receipt.complete and receipt.valid and receipt.final):
                    host.interrupt_stream(target, binding, failed=True)
                else:
                    Host.set_extra(target, "_seekmemory_stream_receipt", receipt)
                    if Host.get_extra(target, "_seekmemory_pending_reply") is not None:
                        try:
                            await host.record_delivery(target)
                        except Exception:
                            # A persistence failure must not make the host resend the transport.
                            logging.getLogger(__name__).warning("stream delivery writeback pending")

    async def observe(*args, **kwargs):
        target = ref()
        if method == "_send_text_chunks":
            # Class method. Only final sendMessage calls carry a message ID.
            client = _TelegramMessages(args[0], str(target.get_sender_id()))
            result = await original(client, *args[1:], **kwargs)
            receipt.submitted.update(args[1].encode())
            receipt.valid &= client.valid and client.accepted
            receipt.final = True
            return result

        stream = kwargs.get("stream")
        if stream is None:
            # QQ event.send(tool_status) shares _post_send but is not a stream frame.
            return await original(target, *args, **kwargs)
        payload = getattr(target.send_buffer, "chain", ()) or ()
        plain = "".join(str(getattr(part, "text", "")) for part in payload)
        result = await original(target, *args, **kwargs)
        mid = result.get("id") if isinstance(result, dict) else getattr(result, "id", None)
        if not stream or not (isinstance(mid, str) and mid.strip() or type(mid) is int and mid > 0):
            receipt.valid = False
        else:
            receipt.final = stream.get("state") == 10
            # The QQ SDK inserts a newline when the closing frame has no body.
            if not (receipt.final and plain == "\n" and receipt.submitted.digest() == receipt.offered.digest()):
                receipt.submitted.update(plain.encode())
        return result

    event.send_streaming = send
