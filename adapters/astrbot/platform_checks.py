"""Short-lived private receipt checks. Keep all challenge traffic outside the memory runtime."""

from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import re
import secrets

from ...app.runtime.contracts import ActionRequest
from ...services.private_commands import command_name
from .events import event_id
from .platform_status import native_port
from .platforms import SUPPORTED_NAMES, adapter_name, platform_name, private_route, supported_platform
from .ports import HookHost

_TTL = 300
_ACK = re.compile(r"(?:确认收到|/sm[ _]ack) +([0-9]{6})")
# Mobile keyboards may insert wide digits, spacing or a colon. Only _ACK confirms.
_RECEIPT = re.compile(r"(?:确认收到|/sm[ _]ack)[\s:：]*\d[\d\s]*[。.!！]?")
_PROMPT = "已收到验收请求。请在 5 分钟内只复制最后一行，在本私聊回复。"
_LEGACY = "已收到验收请求。请在 5 分钟内在本私聊回复"
_QUOTES = {"“": "”", "「": "」", "『": "』", '"': '"', "`": "`"}


def _unquote(text: str) -> str:
    """Strip one matched wrapper for privacy filtering only / 仅隐私过滤时去掉一层成对引号。"""
    if text and text[0] in _QUOTES:
        candidate = text.removesuffix("。")
        if _QUOTES[text[0]] == candidate[-1]:
            return candidate[1:-1].strip()
    return text


def _receipt_copy(text: str) -> bool:
    """Exclude pasted instructions without normalizing the actual confirmation / 过滤粘贴内容，不改变确认规则。"""
    text = _unquote(text)
    if "已收到验收请求" in text:
        name, _, body = text.partition(" · ")
        if name not in SUPPORTED_NAMES:
            return False
        if body.startswith(_PROMPT):
            text = body.removeprefix(_PROMPT).strip()
        elif body.startswith(_LEGACY):
            text = _unquote(body.removeprefix(_LEGACY).strip())
    return bool(_RECEIPT.fullmatch(text))


def check_command(event) -> bool:
    """Exclude checks and receipt codes even from high-priority observation callbacks."""
    text = str(getattr(event, "message_str", "") or "").strip()
    return command_name(text) == "收发验收" or _receipt_copy(text)


def _digest(value: str) -> bytes:
    return hashlib.sha256(value.encode()).digest()


@dataclass(repr=False)
class _Attempt:
    name: str
    adapter: str
    session: bytes
    message: bytes
    issued: float
    challenge: bytes
    accepted: bool = False
    confirmed: bool = False
    rejected: set[bytes] = field(default_factory=set)


def _summary(rows: list[_Attempt]) -> dict:
    return {"name": rows[-1].name, "attempted": len(rows),
            "accepted": sum(r.accepted for r in rows), "confirmed": sum(r.confirmed for r in rows),
            "lastAttempt": rows[-1].issued}


class PlatformChecks:
    """One current challenge per private route, with a bounded five-minute history."""

    def __init__(self) -> None:
        self._attempts: list[_Attempt] = []

    def _prune(self, now: float) -> None:
        self._attempts = [a for a in self._attempts if 0 <= now - a.issued < _TTL]

    def overview(self, now: float) -> list[dict]:
        self._prune(now)
        groups: dict[str, list[_Attempt]] = {}
        for row in self._attempts:
            groups.setdefault(row.name, []).append(row)
        return [_summary(rows) for _, rows in sorted(groups.items())]

    def owner(self, session: str, now: float) -> dict | None:
        self._prune(now)
        key = _digest(session)
        latest = next((a for a in reversed(self._attempts) if a.session == key), None)
        return _summary([latest]) if latest else None

    async def reply(self, host: HookHost, event, now: float) -> None:
        """A direct port call avoids creating a Source, action record or model request."""
        event.stop_event()
        session = str(event.unified_msg_origin)
        speaker = str(event.get_sender_id() or "")
        mid = event_id(event)
        created = float(getattr(event, "created_at", now))
        if (not host.ready or not host.owner_umo or not host.services or not host.action_executor
                or not supported_platform(event) or not private_route(event, session, speaker)
                or getattr(event, "role", "") in ("bot", "system") or not mid
                or not host.services.access_service.may_remember(session, speaker)
                or not host.services.access_service.may_recall(session, speaker)
                or not 0 <= now - created < _TTL):
            return
        self._prune(now)
        adapter, key, message = adapter_name(event), _digest(session), _digest(mid)
        previous = [a for a in self._attempts if a.session == key]
        latest = previous[-1] if previous else None
        if any(a.message == message for a in previous):
            return
        text = event.message_str.strip()
        ack = _ACK.fullmatch(text)
        if ack:
            if (not latest or latest.adapter != adapter or not latest.accepted or latest.confirmed
                    or len(latest.rejected) >= 3 or message in latest.rejected or created < latest.issued):
                return
            if latest.challenge != _digest(ack[1]):
                latest.rejected.add(message)
                return
            latest.confirmed = True
            port = native_port(host.action_executor, event)
            if port:
                await port.execute(ActionRequest(
                    session_id=session, text=f"{latest.name} · 你已确认收到本次私聊回执。"))
            return
        if (command_name(text) != "收发验收" or len(self._attempts) >= 256
                or (latest and now - latest.issued < 15)):
            return
        for _ in range(8):
            code = f"{secrets.randbelow(1_000_000):06d}"
            digest = _digest(code)
            if all(row.challenge != digest for row in self._attempts):
                break
        else:
            return
        row = _Attempt(platform_name(event), adapter, key, message, now, digest)
        # Count the attempt only after chain construction and the last route check.
        port = native_port(host.action_executor, event, lambda: self._attempts.append(row))
        if not port:
            return
        reply = f"{row.name} · {_PROMPT}\n确认收到 {code}"
        result = await port.execute(ActionRequest(session_id=session, text=reply))
        row.accepted = result.ok
