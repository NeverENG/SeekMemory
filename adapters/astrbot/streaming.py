"""Interrupt only the current event's unsent stream, never a shared SDK class.

只处理当前私聊事件尚未交给平台的流式内容，不改宿主类及全局注册表。
"""
from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass
import weakref

from .platforms import private_route
from .runtime import AstrBotRuntimeAdapter as Host
from .turns import PendingReply


@dataclass
class _Cursor:
    latest: int


class PrivateStreams:
    """Share a cursor only between live events. No token-by-token database reads."""

    def __init__(self) -> None:
        self._live: weakref.WeakValueDictionary[str, _Cursor] = weakref.WeakValueDictionary()

    def observe(self, event, receipt) -> None:
        """Also count gate-only pauses and cancellations that never reach the buffer."""
        session = event.unified_msg_origin
        active = self._live.get(session)
        if (active and receipt.read_through_seq is not None
                and receipt.decision.reason not in ("stale_event", "replayed_event")
                and private_route(event, session, str(event.get_sender_id()))):
            active.latest = max(active.latest, receipt.read_through_seq)

    def arm(self, event, hooks) -> None:
        """AstrBot 4.30 bypasses result decoration for STREAMING_RESULT.

        Intercept only a verifiable, writable instance with a normal bound setter.
        Older SDKs or custom instance setters continue along the original path.
        """
        try:
            setter = type(event).set_result
            if ("set_result" in vars(event) or getattr(event.set_result, "__func__", None) is not setter
                    or Host.get_extra(event, "action_type") == "live"):
                return
            run = hooks._bindings.run_tracer.run_id(event)
            binding = PendingReply.capture(event, run, "", hooks.turns.generation)
            if not binding or not Host.accepts_reply_callback(event, run):
                return
            cursor = self._live.setdefault(binding.session_id, _Cursor(binding.cursor))
            ref = weakref.ref(event)
            owner = weakref.ref(hooks)
        except Exception:
            return

        def set_result(result):
            target = ref()
            value = setter(target, result)
            try:
                kind = getattr(result, "result_content_type", None)
                if (getattr(kind, "name", "") != "STREAMING_RESULT"
                        or target.get_result() is not result or target.set_result is not installed()
                        or not hasattr(result.async_stream, "__aiter__")):
                    return value
                del target.set_result
                host = owner()
                if (not host or host._bindings._c("runtime_gate_enabled", False) is not True
                        or Host.get_extra(target, "action_type") == "live"
                        or not binding.matches(target, host._bindings.run_tracer.run_id(target),
                                               host.turns.generation)):
                    return value
                result.set_async_stream(_guard(result.async_stream, ref, owner, binding, cursor))
                Host.set_extra(target, "_seekmemory_open_stream", binding.run_id)
            except Exception:
                # Never retry the setter, or turn an unsupported SDK into a failed send.
                pass
            return value

        installed = weakref.ref(set_result)
        try:
            event.set_result = set_result
        except Exception:
            pass


async def _guard(source, ref, owner, binding: PendingReply, cursor: _Cursor) -> AsyncIterator:
    """Check on both sides of a suspended pull. Never acknowledge a failed or partial stream."""
    def current() -> bool:
        host, event = owner(), ref()
        if (host is None or event is None or binding.generation is not host.turns.generation
                or Host.event_id(event) != binding.event_id
                or event.unified_msg_origin != binding.session_id):
            return False
        if cursor.latest > binding.cursor:
            host.interrupt_stream(event, binding)
            return False
        return True

    iterator = source.__aiter__()
    try:
        while current():
            try:
                chunk = await anext(iterator)
            except StopAsyncIteration:
                if current():
                    Host.set_extra(ref(), "_seekmemory_open_stream", None)
                return
            if not current():
                return
            yield chunk
    finally:
        # Close only this presentation iterator. The SDK owns the agent and tool tasks.
        close = getattr(iterator, "aclose", None)
        if close is not None:
            await close()
