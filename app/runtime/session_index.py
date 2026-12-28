"""Recycle superseded process-local session snapshots without expiring cursors.

以写时复制替换已结清的会话快照。未完成写入不改变索引。
"""
from __future__ import annotations

from array import array
import json
import struct
import zlib

from .replay_index import ReplayCapacityError, ReplayIndex

_HEADER = struct.Struct(">II")
_PAGE = 256


class SessionIndex(ReplayIndex[str, dict]):
    """One checksummed snapshot per hash bucket. Only the worker calls this store.

    An update writes into an unused extent, swaps the head, then releases the
    previous extent. Keep free offsets in packed arrays, bounded by file size.
    """

    def __init__(self, *, max_bytes: int = 96 * 1024 * 1024, capacity: int = 512) -> None:
        super().__init__(dict, dict, capacity=capacity, max_bytes=max_bytes)
        self._free: dict[int, array] = {}

    def _bucket(self, slot: int) -> tuple[dict, int]:
        offset = self._heads[slot] - 1
        if offset < 0:
            return {}, 0
        file = self._file
        assert file is not None
        file.seek(offset)
        header = file.read(_HEADER.size)
        if len(header) != _HEADER.size:
            raise OSError("incomplete session header")
        length, checksum = _HEADER.unpack(header)
        if length > self._max_payload or offset + length + _HEADER.size > self._end:
            raise OSError("invalid session length")
        payload = file.read(length)
        if len(payload) != length or zlib.crc32(payload) != checksum:
            raise OSError("invalid session snapshot")
        return json.loads(payload), _extent(length)

    def _lookup(self, key: str) -> dict | None:
        if self._file is None:
            return None
        rows, _ = self._bucket(hash(key) % len(self._heads))
        return rows.get(str(key))

    def _append(self, key: str, value: dict) -> None:
        self._open()
        file = self._file
        assert file is not None
        slot = hash(key) % len(self._heads)
        old = self._heads[slot] - 1
        rows, size = self._bucket(slot)
        rows[str(key)] = value
        payload = json.dumps(rows, separators=(",", ":")).encode("ascii")
        data = _HEADER.pack(len(payload), zlib.crc32(payload)) + payload
        needed = _extent(len(payload))
        free = self._free.get(needed)
        offset = free[-1] if free else self._end
        if offset + needed > self._max_bytes:
            raise ReplayCapacityError("session_capacity")
        if file.seek(0, 2) < self._end:
            raise OSError("truncated session index")
        file.seek(offset)
        if file.write(data.ljust(needed, b"\0")) != needed:
            raise OSError("incomplete session snapshot")
        if free:
            free.pop()
        self._end = max(self._end, offset + needed)
        self._max_payload = max(self._max_payload, len(payload))
        self._heads[slot] = offset + 1
        if size:
            self._free.setdefault(size, array("I")).append(old)


def _extent(length: int) -> int:
    return (length + _HEADER.size + _PAGE - 1) // _PAGE * _PAGE
