"""Process-local exact replay lookup. Only receipt metadata may enter this index.

热缓存之外的回执存入匿名临时文件。只保存标识与回执元数据，不接受消息正文。
"""

from __future__ import annotations

import json
import logging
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
_BUCKETS = 32768
_PREFIX = struct.Struct(">QI")  # Previous offset + 1, payload length.
_HEADER = struct.Struct(">QII")  # Prefix followed by a checksum over prefix and payload.


class ReplayIndex(Generic[K, V]):
    """Bound the hot entries without expiring old identities or retaining an offset per key.

    Buckets use a per-process hash only for routing. Compare the complete key on every hit.
    Publish a new chain head after a full append. A failed append leaves the hot copy intact.
    """

    def __init__(self, encode: Callable, decode: Callable, *, capacity: int = 512) -> None:
        if capacity < 1:
            raise ValueError("capacity must be positive")
        self._capacity = capacity
        self._encode, self._decode = encode, decode
        self._hot: OrderedDict[K, V] = OrderedDict()
        self._heads = array("Q")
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
            self._heads = array("Q")
            if self._file is not None:
                self._cleanup()
                self._file = None

    def __setitem__(self, key: K, value: V) -> None:
        with self._lock:
            if self._closed:
                raise RuntimeError("closed replay index")
            self._hot[key] = value
            self._hot.move_to_end(key)
            # Bound catch-up work per callback after temporary storage recovers.
            for _ in range(min(4, len(self._hot) - self._capacity)):
                old, saved = next(iter(self._hot.items()))
                try:
                    self._append(old, saved)
                except (OSError, TypeError, ValueError, OverflowError):
                    if not self._degraded:
                        logging.getLogger(__name__).warning("runtime replay spill unavailable, retaining receipts")
                    self._degraded = True
                    break
                self._degraded = False
                del self._hot[old]

    def _append(self, key: K, value: V) -> None:
        if self._file is None:
            file = tempfile.TemporaryFile(mode="w+b", buffering=0)
            self._cleanup = weakref.finalize(self, file.close)
            self._heads = array("Q", [0]) * _BUCKETS
            self._file = file
        slot = hash(key) % _BUCKETS
        previous = self._heads[slot]
        payload = json.dumps([key, self._encode(value)], separators=(",", ":")).encode("ascii")
        prefix = _PREFIX.pack(previous, len(payload))
        checksum = zlib.crc32(payload, zlib.crc32(prefix))
        data = _HEADER.pack(previous, len(payload), checksum) + payload
        offset = self._file.seek(0, 2)
        if offset < self._end or self._file.write(data) != len(data):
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
                saved_key, value = json.loads(payload)
                if saved_key == expected:
                    return self._decode(value)
                position = previous
            return None


class ReplaySet(Generic[K]):
    """Membership-only replay index."""

    def __init__(self, *, capacity: int = 512) -> None:
        self._index: ReplayIndex[K, bool] = ReplayIndex(bool, bool, capacity=capacity)

    def add(self, key: K) -> None:
        self._index[key] = True

    def __contains__(self, key: K) -> bool:
        return self._index.get(key) is not None

    def close(self) -> None:
        self._index.close()
