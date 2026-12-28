"""Process-local replay lookup with explicit retention policies. Only receipt metadata may enter this index.

热缓存之外的回执存入匿名临时文件。只保存标识与回执元数据，不接受消息正文。
"""

from __future__ import annotations

import json
import logging
import re
import struct
import tempfile
import threading
import weakref
import zlib
from array import array
from collections import OrderedDict
from typing import BinaryIO, Callable, Generic, TypeVar

K = TypeVar("K", str, tuple[str, str])
V = TypeVar("V")
_BUCKETS = 262144
_MAX_BYTES = 96 * 1024 * 1024
_OVERFLOW = 512


class ReplayCapacityError(OSError):
    """The next receipt would exceed bounded storage. Existing receipts remain valid."""


_PREFIX = struct.Struct(">II")  # Previous offset + 1, payload length.
_HEADER = struct.Struct(">III")  # Prefix followed by a checksum over prefix and payload.


# JSON never contains a literal NUL. Each marker carries exactly twelve raw
# bytes, including any embedded NULs. The anonymous format never crosses restarts.
_SOURCE = re.compile(rb's_([0-9a-f]{24})')
_PACKED = re.compile(rb'\x00(.{12})', re.DOTALL)


def _pack(match: re.Match) -> bytes:
    return b"\x00" + bytes.fromhex(match[1].decode("ascii"))


def _unpack(match: re.Match) -> bytes:
    return b"s_" + match[1].hex().encode("ascii")


class ReplayIndex(Generic[K, V]):
    """Bound the hot entries without expiring old identities or retaining an offset per key.

    Buckets use a per-process hash only for routing. Compare the complete key on every hit.
    Publish a new chain head after a full append. A failed append leaves the hot copy intact.
    """

    def __init__(self, encode: Callable, decode: Callable, *, capacity: int = 512, max_bytes: int = _MAX_BYTES) -> None:
        if capacity < 1:
            raise ValueError("capacity must be positive")
        if not 0 < max_bytes <= _MAX_BYTES:
            raise ValueError("invalid replay byte budget")
        self._max_bytes = max_bytes
        self._capacity = capacity
        self._encode, self._decode = encode, decode
        self._hot: OrderedDict[K, V] = OrderedDict()
        self._heads = array("I")
        self._file: BinaryIO | None = None
        self._lock = threading.RLock()
        self._end = self._max_payload = 0
        self._closed = False
        self._degraded = False

    def close(self) -> None:
        """Release temporary resources and permanently disable this instance."""
        with self._lock:
            self._closed = True
            self._hot.clear()
            self._heads = array("I")
            if self._file is not None:
                self._cleanup()
                self._file = None

    def ensure_capacity(self) -> None:
        """Apply pressure before new work. Never expire a previously seen identity."""
        with self._lock:
            if self._closed:
                raise RuntimeError("closed replay index")
            if len(self._hot) >= self._capacity + _OVERFLOW:
                self._drain(1)
                if len(self._hot) >= self._capacity + _OVERFLOW:
                    raise ReplayCapacityError("replay_capacity")

    def __setitem__(self, key: K, value: V) -> None:
        with self._lock:
            if self._closed:
                raise RuntimeError("closed replay index")
            if len(self._hot) >= self._capacity + _OVERFLOW and key not in self._hot:
                self.ensure_capacity()
            self._hot[key] = value
            self._hot.move_to_end(key)
            self._drain(4)

    def _drain(self, limit: int) -> None:
        # Bound catch-up work per callback after temporary storage recovers.
        for _ in range(min(limit, len(self._hot) - self._capacity)):
            old, saved = next(iter(self._hot.items()))
            try:
                self._append(old, saved)
            except (OSError, TypeError, ValueError, OverflowError) as exc:
                if not self._degraded:
                    logging.getLogger(__name__).warning(
                        "runtime replay spill unavailable (%s), retaining bounded receipts", type(exc).__name__
                    )
                self._degraded = True
                break
            self._degraded = False
            del self._hot[old]

    def _open(self) -> None:
        if self._file is None:
            file = tempfile.TemporaryFile(mode="w+b", buffering=0)
            self._cleanup = weakref.finalize(self, file.close)
            self._heads = array("I", [0]) * _BUCKETS
            self._file = file

    def _append(self, key: K, value: V) -> None:
        self._open()
        assert self._file is not None
        slot = hash(key) % _BUCKETS
        previous = self._heads[slot]
        payload = json.dumps([key, self._encode(value)], separators=(",", ":")).encode("ascii")
        if b"s_" in payload:
            payload = _SOURCE.sub(_pack, payload)
        prefix = _PREFIX.pack(previous, len(payload))
        checksum = zlib.crc32(payload, zlib.crc32(prefix))
        data = _HEADER.pack(previous, len(payload), checksum) + payload
        offset = self._file.seek(0, 2)
        if offset < self._end:
            raise OSError("truncated replay file")
        if offset + len(data) > self._max_bytes:
            raise ReplayCapacityError("replay_capacity")
        if self._file.write(data) != len(data):
            raise OSError("incomplete replay write")
        self._end = offset + len(data)
        self._max_payload = max(self._max_payload, len(payload))
        self._heads[slot] = offset + 1

    def get(self, key: K) -> V | None:
        """Uncertain reads raise before any action. Never interpret corruption as a miss."""
        with self._lock:
            if self._closed:
                raise RuntimeError("closed replay index")
            if key in self._hot:
                return self._hot[key]
            return self._lookup(key)

    def _lookup(self, key: K) -> V | None:
        file = self._file
        if file is None:
            return None
        position = self._heads[hash(key) % _BUCKETS]
        expected = list(key) if isinstance(key, tuple) else key
        while position:
            file.seek(position - 1)
            header = file.read(_HEADER.size)
            if len(header) != _HEADER.size:
                raise OSError("incomplete replay header")
            previous, length, checksum = _HEADER.unpack(header)
            if previous >= position:
                raise OSError("invalid replay offset")
            if length > self._max_payload or position - 1 + _HEADER.size + length > self._end:
                raise OSError("invalid replay length")
            payload = file.read(length)
            if len(payload) != length or zlib.crc32(payload, zlib.crc32(header[:_PREFIX.size])) != checksum:
                raise OSError("invalid replay payload")
            if b"\x00" in payload:
                payload = _PACKED.sub(_unpack, payload)
            saved_key, value = json.loads(payload)
            if saved_key == expected:
                return self._decode(value)
            position = previous
        return None


class _ReceiptSegment(ReplayIndex[K, V]):
    """An in-memory negative filter saves disk probes across generations.

    The low hash bits select a disk bucket. Three independent higher bits
    select a bit within its byte. A hit always goes through full verification.
    """

    def __init__(self, encode: Callable, decode: Callable, *, max_bytes: int) -> None:
        super().__init__(encode, decode, max_bytes=max_bytes)
        self._present = bytearray(_BUCKETS)

    def _append(self, key: K, value: V) -> None:
        # Mark before writing. Failure may cause an extra probe, never a false miss.
        code = hash(key)
        self._present[code % _BUCKETS] |= 1 << ((code // _BUCKETS) & 7)
        super()._append(key, value)

    def _lookup(self, key: K) -> V | None:
        code = hash(key)
        if self._present[code % _BUCKETS] & (1 << ((code // _BUCKETS) & 7)):
            return super()._lookup(key)
        return None


class ReceiptWindow(ReplayIndex[K, V]):
    """Only for completed effects. Never use this for cursors or pending writes.

    Keep the active file and two sealed generations. Reserve the fourth quarter
    for staging the first successful write before retiring the oldest file.
    """

    def __init__(self, encode: Callable, decode: Callable, *, capacity: int = 512,
                 max_bytes: int = _MAX_BYTES) -> None:
        super().__init__(encode, decode, capacity=capacity, max_bytes=max_bytes)
        self._segments: list[ReplayIndex[K, V]] = []

    def _append(self, key: K, value: V) -> None:
        if self._segments:
            try:
                self._segments[-1]._append(key, value)
                return
            except ReplayCapacityError:
                pass
        candidate = _ReceiptSegment(self._encode, self._decode, max_bytes=self._max_bytes // 4)
        try:
            candidate._append(key, value)
        except BaseException:
            candidate.close()
            raise
        self._segments.append(candidate)
        if len(self._segments) > 3:
            self._segments.pop(0).close()

    def _lookup(self, key: K) -> V | None:
        for segment in reversed(self._segments):
            saved = segment._lookup(key)
            if saved is not None:
                return saved
        return None

    def close(self) -> None:
        """Release all sealed generations and hot receipts."""
        with self._lock:
            super().close()
            for segment in self._segments:
                segment.close()
            self._segments.clear()


class ReplaySet(Generic[K]):
    """Membership-only replay index."""

    def __init__(self, *, capacity: int = 512, rotate: bool = False) -> None:
        index = ReceiptWindow if rotate else ReplayIndex
        self._index: ReplayIndex[K, bool] = index(bool, bool, capacity=capacity)

    def ensure_capacity(self) -> None:
        """Check capacity before writing a new effect."""
        self._index.ensure_capacity()

    def add(self, key: K) -> None:
        self._index[key] = True

    def __contains__(self, key: K) -> bool:
        return self._index.get(key) is not None

    def close(self) -> None:
        self._index.close()
