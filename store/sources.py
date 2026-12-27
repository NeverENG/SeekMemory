"""Append immutable Source and read its projections; connection lifetime belongs to Store.

追加不可变原始消息并读取其视图，连接生命周期属于 Store。
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from datetime import timedelta
from typing import Any

try:
    from .sqlite import SqliteDatabase, SqliteRepository, dump_json, load_json_object, now_iso, parse_time
except ImportError:
    from sqlite import SqliteDatabase, SqliteRepository, dump_json, load_json_object, now_iso, parse_time

try:
    from ..core.domain.memory.source import Source
except ImportError:
    from core.domain.memory.source import Source


def source_flags(source: Source) -> dict[str, Any]:
    """Prepare the existing Source metadata fields / 准备既有的原始消息元数据字段。"""
    return {
        "turn_id": source.turn_id,
        "speaker_id": source.speaker_id,
        "reply_to": source.reply_to,
        "metadata": source.metadata,
    }


def write_source_conn(
    conn: sqlite3.Connection,
    source: Source,
    at: str = "",
) -> int:
    """Insert one immutable Source inside the caller-owned transaction / 在调用方事务中插入一条不可变原始消息。"""
    source.validate()
    moment = source.at or at or now_iso()
    content_hash = source.content_hash
    conn.execute(
        "INSERT OR IGNORE INTO blobs(hash, content, at) VALUES(?, ?, ?)",
        (content_hash, source.text, moment),
    )
    cur = conn.execute(
        "INSERT OR IGNORE INTO sources(id, umo, at, role, blob, flags) "
        "VALUES(?, ?, ?, ?, ?, ?)",
        (
            source.id,
            source.session_id,
            moment,
            source.role,
            content_hash,
            dump_json(source_flags(source)),
        ),
    )
    return int(cur.rowcount or 0)


def _source_timestamp(value: str) -> float | None:
    """Return known instants only; preserve legacy wall-time queries / 仅转换已知时刻，保留旧值的本机时间查询。"""
    parsed = parse_time(value.replace("Z", "+00:00"))
    return parsed.timestamp() if parsed is not None and parsed.tzinfo is not None else None


class SourceRepository(SqliteRepository):
    """Own append-only Source rows and immutable evidence reads / 管理仅追加的原始消息及不可变证据读取。"""

    def __init__(self, db: SqliteDatabase) -> None:
        super().__init__(db)
        self.conn.create_function("source_timestamp", 1, _source_timestamp)

    def append_sources(self, sources: list[Source]) -> int:
        """Append evidence atomically and return newly inserted rows / 原子追加证据并返回新增行数。"""
        written = 0
        with self.conn:
            for source in sources:
                written += write_source_conn(self.conn, source)
        return written

    @staticmethod
    def _source_from_row(row: sqlite3.Row) -> Source:
        flags = load_json_object(row["flags"])
        metadata = flags.get("metadata")
        return Source(
            str(row["id"]),
            str(flags.get("turn_id") or ""),
            str(row["umo"]),
            str(flags.get("speaker_id") or ""),
            str(row["role"]),
            str(row["text"] or ""),
            str(row["at"] or ""),
            str(flags.get("reply_to") or "") or None,
            metadata if isinstance(metadata, dict) else {},
        )

    def recent_sources(self, *, since: str, limit: int) -> list[Source]:
        """Read globally ordered evidence within time and count limits / 在时间及数量限制内按全局顺序读取证据。"""
        if int(limit) <= 0:
            return []
        ids = self._chronological_ids("1", (), since=str(since or ""), limit=int(limit))
        sources = self.sources_by_ids(ids)
        return [sources[source_id] for source_id in ids]

    def session_sources(self, session: str, *, since: str, limit: int) -> list[Source]:
        """Bound same-session evidence by instant before reading message bodies."""
        if not session or not since or limit <= 0:
            return []
        # Include adjacent calendar dates when offsets differ. The existing
        # instant comparator applies the precise cutoff before limiting.
        cutoff = parse_time(since)
        if cutoff is None:
            return []
        lower = (cutoff - timedelta(days=2)).date().isoformat()
        ids = self._chronological_ids("umo = ? AND at >= ?", (session, lower), since=since, limit=limit)
        rows = self.sources_by_ids(ids)
        return [rows[key] for key in ids]

    def session_user_pages(self, session: str, *, since: str, page_size: int,
                           max_rows: int) -> Iterator[list[Source]]:
        """Page user evidence only when the bounded session window has a unique latest user turn."""
        cutoff = parse_time(since.replace("Z", "+00:00"))
        if (not session or not cutoff or not cutoff.tzinfo
                or not 1 <= page_size <= 48 or not 1 <= max_rows <= 8192):
            return
        # Filter by instant once. Avoid sorting message bodies or reading old assistant text.
        lower = (cutoff - timedelta(days=2)).date().isoformat()
        start = cutoff.timestamp()
        keys: list[tuple[float, str]] = []
        newest_assistant = float("-inf")
        count = 0
        metadata = self.conn.execute(
            "SELECT at, id, role FROM sources WHERE umo = ? AND (at >= ? OR at < '0') LIMIT 16385",
            (session, lower),
        )
        for scanned, row in enumerate(metadata, 1):
            if scanned > 16384 or row["at"] != row["at"].strip():
                return
            stamp = _source_timestamp(row["at"])
            if stamp is None:
                return
            if stamp < start:
                continue
            count += 1
            if count > max_rows:
                return
            if row["role"] == "assistant":
                newest_assistant = max(newest_assistant, stamp)
            elif row["role"] == "user":
                keys.append((stamp, row["id"]))
            else:
                return
        keys.sort(reverse=True)
        if (not keys or keys[0][0] <= newest_assistant
                or (len(keys) > 1 and keys[0][0] == keys[1][0])):
            return
        remaining = 512 * 1024
        for index in range(0, len(keys), page_size):
            ids = [key for _, key in keys[index:index + page_size]]
            batch = self._source_batch(ids, bounded=True)
            remaining -= sum(len(source.text.encode("utf-8")) for source in batch.values())
            # Missing evidence must not silently hide a cancellation or a second plan.
            if len(batch) != len(ids) or remaining < 0:
                raise ValueError("incomplete session history")
            yield [batch[key] for key in ids]

    def evidence_entities(self, source_id: str) -> list[str]:
        """Include historical and forgotten links so a cue cannot revive hidden evidence."""
        rows = self.conn.execute(
            "SELECT entity FROM artifact_evidence WHERE source = ? "
            "UNION SELECT node FROM evidence WHERE source = ?", (source_id, source_id)
        )
        return [str(row[0]) for row in rows]

    def _chronological_ids(self, where: str, args: tuple, *, since: str = "",
                           limit: int = 1) -> list[str]:
        """Merge bounded instant and legacy candidates before reading bodies / 先合并有界的已知时刻及旧值候选，再读取正文。"""
        cutoff = parse_time(since.replace("Z", "+00:00"))
        local_since = (cutoff.astimezone().replace(tzinfo=None).isoformat()
                       if cutoff is not None and cutoff.tzinfo is not None else since)
        query = "SELECT id, at, source_timestamp(at) AS stamp FROM sources WHERE " + where
        legacy = self.conn.execute(
            query + " AND stamp IS NULL AND at >= ? ORDER BY at DESC, id DESC LIMIT ?",
            (*args, local_since, limit),
        ).fetchall()
        dated = self.conn.execute(
            query + " AND stamp IS NOT NULL AND (? = '' OR stamp >= ?) "
                    "ORDER BY stamp DESC, id DESC LIMIT ?",
            (*args, since, cutoff.timestamp() if cutoff is not None else None, limit),
        ).fetchall()
        rows = dated or legacy
        if dated and legacy:
            def key(row):
                parsed = parse_time(row["at"])
                stamp = row["stamp"] if row["stamp"] is not None else (
                    parsed.timestamp() if parsed is not None else float("inf"))
                return stamp, row["id"]

            rows = sorted(dated + legacy, key=key, reverse=True)
        return [str(row["id"]) for row in rows[:limit]]

    def source_umo(self, source_id: str) -> str:
        """Read a Sources originating session or an empty string / 读取原始消息的来源会话，不存在时返回空字符串。"""
        row = self.conn.execute(
            "SELECT umo FROM sources WHERE id = ?", (source_id,)
        ).fetchone()
        return str(row["umo"]) if row is not None else ""

    def source_umos(self, source_ids: list[str]) -> dict[str, str]:
        """Read originating sessions for supplied Source IDs / 读取给定原始消息编号的来源会话。"""
        ids = [str(value) for value in source_ids if value]
        if not ids:
            return {}
        marks = ",".join("?" for _ in ids)
        rows = self.conn.execute(
            f"SELECT id, umo FROM sources WHERE id IN ({marks})", ids
        ).fetchall()
        return {str(row["id"]): str(row["umo"]) for row in rows}

    def sources_by_ids(self, source_ids: list[str]) -> dict[str, Source]:
        """Read immutable Source rows by ID / 按编号读取不可变原始消息。"""
        ids: list[str] = []
        for value in source_ids:
            text = str(value or "").strip()
            if text and text not in ids:
                ids.append(text)
        if not ids:
            return {}
        return self._source_batch(ids)

    def _source_batch(self, ids: list[str], *, bounded: bool = False) -> dict[str, Source]:
        # Never truncate a message: a withdrawal can be at the very end.
        guard = (" AND length(CAST(b.content AS BLOB)) BETWEEN 1 AND 8192"
                 " AND length(CAST(s.flags AS BLOB)) <= 8192") if bounded else ""
        marks = ",".join("?" for _ in ids)
        rows = self.conn.execute(
            "SELECT s.id, s.umo, s.at, s.role, s.flags, b.content AS text "
            "FROM sources s JOIN blobs b ON b.hash = s.blob "
            f"WHERE s.id IN ({marks}){guard}",
            ids,
        ).fetchall()
        return {
            str(row["id"]): self._source_from_row(row)
            for row in rows
        }

    def latest_user_source(self, session_id: str) -> dict[str, Any] | None:
        """Read the latest user evidence in one session / 读取一个会话中的最新用户原始消息。"""
        ids = self._chronological_ids("umo = ? AND role = 'user'", (str(session_id or ""),))
        if not ids:
            return None
        row = self.conn.execute(
            "SELECT s.id, s.umo, s.at, s.role, b.content AS text "
            "FROM sources s JOIN blobs b ON b.hash = s.blob "
            "WHERE s.id = ?",
            (ids[0],),
        ).fetchone()
        return dict(row) if row is not None else None
