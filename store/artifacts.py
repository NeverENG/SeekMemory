"""Read and atomically commit Artifact revisions through a borrowed connection; never update cache.

通过借用的连接读取并原子提交记忆版本，不更新缓存。
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import replace
import hashlib
import json

try:
    from .artifact_sql import SELECT_SQL, UPSERT_SQL
    from .artifact_codec import (
        node_values,
        payload_blob,
        row_to_artifact,
        stored_header,
    )
    from .sources import SourceRepository
    from .tree_transactions import TreeTransactions
    from .ledger import append_ledger_conn
    from .sqlite import SqliteRepository, dump_json, now_iso
except ImportError:
    from artifact_sql import SELECT_SQL, UPSERT_SQL
    from artifact_codec import (
        node_values,
        payload_blob,
        row_to_artifact,
        stored_header,
    )
    from sources import SourceRepository
    from tree_transactions import TreeTransactions
    from ledger import append_ledger_conn
    from sqlite import SqliteRepository, dump_json, now_iso

try:
    from ..core.domain.memory.source import Source
    from ..core.domain.memory.graph import ArtifactEdge
    from ..core.domain.memory.artifact import Artifact
    from ..core.domain.memory.versioning import StateEvent, VersionError, assert_next_revision
except ImportError:
    from core.domain.memory.source import Source
    from core.domain.memory.graph import ArtifactEdge
    from core.domain.memory.artifact import Artifact
    from core.domain.memory.versioning import StateEvent, VersionError, assert_next_revision


_REVIEW_REASON = "owner reviewed private facts"
_COMMIT_OPERATIONS = frozenset({
    "create", "revise", "reinforce", "deliver", "merge", "forget", "promote",
})


class ArtifactRepository(TreeTransactions, SqliteRepository):
    """Own current memories, versions, evidence, graph writes and atomic ledger updates / 管理当前记忆、版本、证据、图写入及原子账本更新。"""

    def upsert(self, art: Artifact) -> None:
        """Seed benchmark data without the production CAS/ledger contract; never use in production / 填充跑分样本，不提供生产预期版本与账本契约，不得用于生产。"""
        header, now = art.header, now_iso()
        content, blob = payload_blob(art.payload)
        args = node_values(header, art.payload, now, blob)
        header_blob = stored_header(header)
        with self.conn:
            self.conn.execute(
                "INSERT OR IGNORE INTO blobs(hash, content, at) VALUES(?, ?, ?)",
                (blob, content, now),
            )
            self.conn.execute(UPSERT_SQL, args)
            self.conn.execute(
                "INSERT OR IGNORE INTO versions(entity, revision, blob, header, at) "
                "VALUES(?, ?, ?, ?, ?)",
                (header.id, int(header.revision), blob, header_blob, now),
            )
            self.conn.execute(
                "INSERT OR IGNORE INTO artifact_versions("
                "entity, revision, op, blob, header, at) "
                "VALUES(?, ?, ?, ?, ?, ?)",
                (header.id, int(header.revision), "upsert", blob, header_blob, now),
            )

    def count(self, family: str | None = None) -> int:
        """Count matching stored memories without loading payloads / 统计匹配的存储记忆，不加载正文。"""
        if family is None:
            row = self.conn.execute("SELECT COUNT(*) AS c FROM nodes").fetchone()
            return int(row["c"]) if row is not None else 0
        row = self.conn.execute(
            "SELECT COUNT(*) AS c FROM nodes WHERE family = ?",
            (family,),
        ).fetchone()
        return int(row["c"]) if row is not None else 0

    def commit(
        self,
        art: Artifact,
        *,
        expected_revision: int,
        op: str,
        reason: str = "",
        source_ids: tuple[str, ...] = (),
        state_events: tuple[StateEvent, ...] = (),
        require_independent: bool = False,
    ) -> None:
        """Commit one expected revision, evidence, events and ledger atomically; errors roll back / 原子提交一个预期版本、证据、事件及账本，错误时回滚。"""
        if op not in _COMMIT_OPERATIONS:
            raise ValueError(f"unknown commit op: {op}")
        if require_independent and self.conn.in_transaction:
            raise VersionError("independent revision requires its own transaction")
        with self.conn:
            if require_independent:
                self.conn.execute("BEGIN IMMEDIATE")
                key = art.header.id
                if (art.header.lineage.derived_from or self.active_dependents(key, 1)
                        or self.tree_snapshot(key) or self.tree_children(key, 1)):
                    raise VersionError("private fact has dependencies")
                if reason == "undo private profile correction":
                    self._verify_correction(key, "private profile correction")
            self._commit_conn(
                art,
                expected_revision=expected_revision,
                op=op,
                reason=reason,
                source_ids=source_ids,
                state_events=state_events,
            )

    def commit_many(
        self,
        writes: list[tuple[Artifact, int, tuple[str, ...]]],
        *,
        op: str,
        reason: str = "",
    ) -> None:
        """Commit the whole supplied revision group in one transaction; any failure rolls it back / 在一个事务中提交给定版本组，任一失败则整组回滚。"""
        if not writes:
            return
        if op not in _COMMIT_OPERATIONS:
            raise ValueError(f"unknown commit op: {op}")
        with self.conn:
            for art, expected_revision, source_ids in writes:
                self._commit_conn(
                    art,
                    expected_revision=expected_revision,
                    op=op,
                    reason=reason,
                    source_ids=source_ids,
                )

    def verified_private_forget(self, art: Artifact, *, restored_revision: int | None = None) -> bool:
        """Check the current head, evidence and original review ledger entry without reading payload history."""
        h = art.header
        restored = restored_revision is not None
        if (h.state != ("active" if restored else "forgotten") or self.get(h.id) != art
                or set(self.current_evidence_ids(h.id, 65)) != set(h.lineage.sources)):
            return False

        def logged(op: str, revision: int, reason: str) -> bool:
            return bool(self.conn.execute(
                "SELECT 1 FROM ledger WHERE entity=? AND op=? AND after_hash=? AND reason=? LIMIT 1",
                (h.id, op, str(revision), reason),
            ).fetchone())

        if restored_revision is None:
            return logged("forget", h.revision, _REVIEW_REASON)
        return (3 <= restored_revision <= h.revision
                and logged("revise", restored_revision, "private memory control")
                and logged("forget", restored_revision - 1, _REVIEW_REASON))

    def _verify_private_sources(self, evidence: dict[str, Source]) -> None:
        marks = ",".join("?" for _ in evidence)
        rows = self.conn.execute(
            "SELECT s.id, s.umo, s.at, s.role, s.flags, b.content AS text "
            "FROM sources s JOIN blobs b ON b.hash = s.blob "
            f"WHERE s.id IN ({marks})", tuple(evidence),
        )
        if {row["id"]: SourceRepository._source_from_row(row) for row in rows} != evidence:
            raise VersionError("private review evidence changed")
        if (len({(row.session_id, row.speaker_id) for row in evidence.values()}) != 1
                or any(row.role != "user" for row in evidence.values())):
            raise VersionError("private review actor mismatch")

    def private_correction_heads(self, session: str, subjects: frozenset[str]) -> Iterator[tuple[str, str]]:
        """Read committed root/command IDs newest first, even after forget or restore.

        Each correction appends its command to the immutable version lineage.
        Never infer the command from the current head or from an uncommitted message.
        """
        if not session or not subjects:
            return
        rows = self.conn.execute(
            "SELECT v.entity, v.header FROM ledger l JOIN artifact_versions v "
            "ON v.entity=l.entity AND v.revision=CAST(l.after_hash AS INTEGER) "
            "WHERE l.op='revise' AND (l.reason IN ('private profile correction', "
            "'undo private profile correction') OR l.reason GLOB 'private profile group *' "
            "OR l.reason GLOB 'undo private profile group *') AND EXISTS ("
            "SELECT 1 FROM artifact_evidence e JOIN sources s ON s.id=e.source "
            "WHERE e.entity=v.entity AND e.revision=v.revision AND s.umo=?) "
            "ORDER BY l.seq DESC LIMIT 576", (session,),
        )
        # At most 64 commands, each with one root and up to eight descendants.
        for row in rows:
            header = json.loads(row["header"])
            if header["scope"] != "private" or header["subject_id"] not in subjects:
                continue
            lineage = json.loads(header["lineage"])
            if not lineage["derived_from"]:
                yield row["entity"], lineage["sources"][-1]

    def _verify_correction(self, key: str, reason: str) -> None:
        row = self.conn.execute(
            "SELECT op, reason FROM ledger WHERE entity=? AND op!='reinforce' ORDER BY seq DESC LIMIT 1",
            (key,),
        ).fetchone()
        if not row or row["op"] != "revise" or row["reason"] != reason:
            raise VersionError("private correction membership changed")

    def commit_profile_group(self, observed: tuple[Artifact, ...], updates: tuple[Artifact, ...],
                             evidence: dict[str, Source], *, undo: bool) -> None:
        """Commit one complete private dependency tree, or roll back the entire group."""
        keys = [art.header.id for art in observed]
        if (not 2 <= len(keys) <= 9 or len(set(keys)) != len(keys) or len(updates) != len(keys)
                or self.conn.in_transaction or not 1 <= len(evidence) <= 576):
            raise ValueError("invalid private correction group")
        root = observed[0].header
        command = updates[0].header.lineage.sources[-1]
        prior = root.lineage.sources[-1]
        children: dict[str, list[str]] = {root.id: []}
        for node in observed[1:]:
            parents = node.header.lineage.derived_from
            if len(parents) != 1 or parents[0] not in children:
                raise VersionError("private correction path ambiguous")
            children[parents[0]].append(node.header.id)
            children[node.header.id] = []
        # Preserve the original digest for direct groups, including undo of
        # groups committed by earlier versions. Bind nested groups to edges.
        identity = [prior if undo else command, root.id, sorted(keys[1:])]
        if len(children[root.id]) != len(keys) - 1:
            identity.append(sorted((parent, child) for parent, ids in children.items() for child in ids))
        group = dump_json(identity)
        reason = "private profile group " + hashlib.sha256(group.encode()).hexdigest()
        with self.conn:
            self.conn.execute("BEGIN IMMEDIATE")
            self._verify_private_sources(evidence)
            for parent, descendants in children.items():
                if self.active_dependents(parent, len(descendants) + 1) != sorted(descendants):
                    raise VersionError("private correction group changed")
            for old, updated in zip(observed, updates):
                h, new = old.header, updated.header
                ids = h.lineage.sources
                expected = replace(h, revision=h.revision + 1, time=replace(h.time, updated=new.time.updated),
                                   lineage=replace(h.lineage, sources=(*ids, command)))
                if (new != expected or self.get(h.id) != old or h.family != "memory"
                        or h.scope != "private" or h.state != "active" or h.shareable == "secret"
                        or h.subject_id != root.subject_id or h.said_by != root.said_by
                        or (h == root and h.lineage.derived_from)
                        or self.tree_snapshot(h.id) or self.tree_children(h.id, 1)
                        or not 1 <= len(ids) < 64 or len(set(ids)) != len(ids) or command in ids
                        or set(self.current_evidence_ids(h.id, 65)) != set(ids)
                        or not set(new.lineage.sources).issubset(evidence)):
                    raise VersionError("private correction changed")
                if undo:
                    if ids[-1] != prior:
                        raise VersionError("private correction source changed")
                    self._verify_correction(h.id, reason)
            for old, updated in zip(observed, updates):
                self._commit_conn(updated, expected_revision=old.header.revision, op="revise",
                                  reason=("undo " if undo else "") + reason,
                                  source_ids=updated.header.lineage.sources)

    def commit_reviewed_forget(self, observed: tuple[Artifact, ...], updates: tuple[Artifact, ...],
                               evidence: dict[str, Source]) -> None:
        """Guard the retained head as well as every target in a single bounded transaction."""
        if (not 2 <= len(observed) <= 4 or len(updates) != len(observed) - 1
                or len({art.header.id for art in observed}) != len(observed)
                or not 1 <= len(evidence) <= 256 or self.conn.in_transaction):
            raise ValueError("invalid review batch")
        self.conn.execute("BEGIN IMMEDIATE")
        try:
            for art in observed:
                h = art.header
                if (h.state != "active" or h.family != "memory" or h.scope != "private"
                        or h.shareable == "secret" or h.lineage.derived_from
                        or not 1 <= len(h.lineage.sources) <= 64
                        or self.get(h.id) != art or self.active_dependents(h.id, 1)
                        or self.tree_snapshot(h.id) or self.tree_children(h.id, 1)
                        or set(self.current_evidence_ids(h.id, 65)) != set(h.lineage.sources)
                        or not set(h.lineage.sources).issubset(evidence)):
                    raise VersionError("private review changed")
            self._verify_private_sources(evidence)
            for old, updated in zip(observed[1:], updates):
                h, new = old.header, updated.header
                ids = new.lineage.sources
                expected = replace(h, revision=h.revision + 1, state="forgotten",
                                   time=replace(h.time, updated=new.time.updated),
                                   lineage=replace(h.lineage, sources=ids))
                if (new != expected or old.payload != updated.payload
                        or ids[:len(h.lineage.sources)] != h.lineage.sources
                        or len(ids) != len(h.lineage.sources) + len(observed) + 2
                        or len(ids) > 63 or len(set(ids)) != len(ids) or not set(ids).issubset(evidence)):
                    raise VersionError("invalid private review replacement")
                self._commit_conn(updated, expected_revision=h.revision, op="forget",
                                  reason=_REVIEW_REASON, source_ids=ids)
            self.conn.commit()
        except BaseException:
            self.conn.rollback()
            raise

    def history(self, node_id: str) -> list[dict]:
        """Read version payloads in revision order, skipping malformed old rows / 按版本顺序读取历史内容，跳过格式错误的旧行。"""
        rows = self.conn.execute(
            "SELECT v.revision, v.op, v.at, b.content FROM artifact_versions v "
            "JOIN blobs b ON v.blob = b.hash WHERE v.entity = ? "
            "ORDER BY v.revision ASC",
            (node_id,),
        ).fetchall()
        out = []
        for revision, op, at, content in rows:
            try:
                payload = json.loads(content)
            except Exception:  # noqa: BLE001 - Skip malformed legacy rows / 跳过格式错误的旧行。
                continue
            out.append(
                {
                    "revision": int(revision),
                    "op": str(op),
                    "at": str(at),
                    "payload": payload,
                }
            )
        return out

    def get(self, node_id: str) -> Artifact | None:
        """Read the current memory or None / 读取当前记忆，不存在时返回空。"""
        row = self.conn.execute(
            SELECT_SQL + " WHERE n.id = ?", (node_id,)
        ).fetchone()
        return row_to_artifact(row)

    def by_source_ids(self, source_ids: list[str]) -> list[Artifact]:
        """Read active current versions with matching current-version evidence / 读取具有匹配当前版本证据的有效记忆。"""
        ids: list[str] = []
        for value in source_ids:
            text = str(value or "").strip()
            if text and text not in ids:
                ids.append(text)
        if not ids:
            return []
        marks = ",".join("?" for _ in ids)
        rows = self.conn.execute(
            "SELECT DISTINCT n.*, b.content AS blob_content FROM nodes n "
            "LEFT JOIN blobs b ON b.hash = n.blob "
            "JOIN artifact_evidence ae ON ae.entity = n.id "
            "AND ae.revision = n.revision "
            f"WHERE n.state = 'active' AND ae.source IN ({marks}) "
            "ORDER BY n.created_at, n.id",
            ids,
        ).fetchall()
        return [art for art in map(row_to_artifact, rows) if art is not None]

    def list(
        self, family: str | None = None, state: str | None = None
    ) -> list[Artifact]:
        """Read current memories using optional family/state filters / 按可选类型及状态读取当前记忆。"""
        sql, args = SELECT_SQL, []
        for column, value in (("family", family), ("state", state)):
            if value is not None:
                sql += (" WHERE " if not args else " AND ") + f"n.{column} = ?"
                args.append(value)
        rows = self.conn.execute(sql + " ORDER BY n.created_at, n.id", args).fetchall()
        return [art for art in map(row_to_artifact, rows) if art is not None]

    def recent_operations(self, node_id: str) -> list[dict]:
        """Read a bounded revision summary without loading historical payloads."""
        rows = self.conn.execute(
            "SELECT revision, op, at FROM artifact_versions "
            "WHERE entity = ? ORDER BY revision DESC LIMIT 5", (node_id,),
        ).fetchall()
        return [dict(row) for row in rows]

    def _private_rows(self, session: str, subjects: frozenset[str], state: str, *, heads: bool):
        if not session or not subjects or state not in ("active", "forgotten"):
            return
        marks = ",".join("?" for _ in subjects)
        select = "SELECT n.id, n.revision FROM nodes n" if heads else SELECT_SQL
        yield from self.conn.execute(
            select + " WHERE n.family = 'memory' AND n.level = 'fact' AND n.scope = 'private' "
            f"AND n.state = ? AND n.subject_id IN ({marks}) AND EXISTS ("
            "SELECT 1 FROM artifact_evidence e JOIN sources s ON s.id = e.source "
            "WHERE e.entity = n.id AND e.revision = n.revision AND s.umo = ?) "
            "ORDER BY n.updated_at DESC, n.id DESC" + ("" if heads else " LIMIT 120"),
            (state, *subjects, session),
        )

    def private_fact_heads(self, session: str, subjects: frozenset[str], state: str) -> Iterator[tuple[str, int]]:
        """Stream current identities without decoding payloads for unrelated codes."""
        for row in self._private_rows(session, subjects, state, heads=True):
            yield row["id"], row["revision"]

    def private_facts(self, session: str, subjects: frozenset[str], state: str) -> list[Artifact]:
        """Keep the recent candidate budget for reports and governance."""
        rows = self._private_rows(session, subjects, state, heads=False)
        return [art for art in map(row_to_artifact, rows) if art is not None]

    def list_recent(self, limit: int) -> list[Artifact]:
        """Read a bounded recent-memory snapshot before decoding payloads / 先限量读取近期记忆快照，再解析正文。"""
        if not 1 <= limit <= 120:
            raise ValueError("recent artifact limit must be between 1 and 120")
        # Bound headers before decoding blobs / 在解析正文前限制头部数量。
        rows = self.conn.execute(
            "WITH recent AS (SELECT * FROM nodes ORDER BY updated_at DESC, id DESC LIMIT ?) "
            "SELECT n.*, b.content AS blob_content FROM recent n "
            "LEFT JOIN blobs b ON b.hash = n.blob ORDER BY n.updated_at DESC, n.id DESC",
            (limit,),
        ).fetchall()
        return [art for art in map(row_to_artifact, rows) if art is not None]

    def list_impressions(self, limit: int, offset: int = 0) -> list[Artifact]:
        """Read one deterministic impression page grouped by subject and scope / 按主体和范围分组，确定性读取一页印象。"""
        if not 1 <= limit <= 100 or not 0 <= offset <= 100000:
            raise ValueError("impression page parameters are out of bounds")
        rows = self.conn.execute(
            "WITH ranked AS ("
            "SELECT n.*, b.content AS blob_content, "
            "ROW_NUMBER() OVER (PARTITION BY n.subject_id, n.scope "
            "ORDER BY n.updated_at DESC, n.revision DESC, n.id DESC) AS rn "
            "FROM nodes n LEFT JOIN blobs b ON b.hash = n.blob "
            "WHERE n.family = 'memory' AND n.state = 'active' "
            "AND n.subject_id IS NOT NULL AND n.subject_id != '' "
            "AND json_extract(b.content, '$.level') = 'impression') "
            "SELECT * FROM ranked WHERE rn = 1 "
            "ORDER BY subject_id, scope, updated_at DESC, id DESC LIMIT ? OFFSET ?",
            (limit, offset),
        ).fetchall()
        return [art for art in map(row_to_artifact, rows) if art is not None]

    def count_impressions(self) -> int:
        """Count distinct subject/scope impression groups / 统计不同主体与范围的印象组。"""
        row = self.conn.execute(
            "SELECT COUNT(*) AS c FROM ("
            "SELECT n.subject_id, n.scope FROM nodes n "
            "LEFT JOIN blobs b ON b.hash = n.blob "
            "WHERE n.family = 'memory' AND n.state = 'active' "
            "AND n.subject_id IS NOT NULL AND n.subject_id != '' "
            "AND json_extract(b.content, '$.level') = 'impression' "
            "GROUP BY n.subject_id, n.scope)"
        ).fetchone()
        return int(row["c"]) if row is not None else 0

    def edges_between(self, node_ids: list[str], limit: int) -> list[ArtifactEdge]:
        """Read bounded edges within supplied IDs; preserve stored direction / 限量读取给定编号之间的连接，保留存储方向。"""
        ids = sorted(set(node_ids))
        if len(ids) > 120 or not 1 <= limit <= 240:
            raise ValueError("graph edge query exceeds snapshot bounds")
        if not ids:
            return []
        marks = ",".join("(?)" for _ in ids)
        # Unary + avoids N*N indexed pair probes; text membership stays unchanged.
        # 一元加号避免逐对索引探测；文本类型的成员判断不变。
        rows = self.conn.execute(
            f"WITH selected(id) AS (VALUES {marks}) "
            "SELECT e.src, e.dst, e.kind, e.weight FROM edges e "
            "WHERE e.src IN (SELECT id FROM selected) "
            "AND +e.dst IN (SELECT id FROM selected) "
            "AND e.src != e.dst ORDER BY e.src, e.dst, e.kind LIMIT ?",
            [*ids, limit],
        ).fetchall()
        return [ArtifactEdge(str(r["src"]), str(r["dst"]), str(r["kind"]), float(r["weight"])) for r in rows]

    def add_edge(self, src: str, dst: str, kind: str, weight: float) -> None:
        """Upsert one graph edge in its own transaction / 在独立事务中写入或更新一条图连接。"""
        with self.conn:
            self.conn.execute(
                "INSERT INTO edges(src, dst, kind, weight) VALUES(?, ?, ?, ?) "
                "ON CONFLICT(src, dst, kind) DO UPDATE SET weight=excluded.weight",
                (src, dst, kind, float(weight)),
            )

    def legacy_tree_gap_count(self) -> int:
        """Count single-parent rows without a corresponding tree edge; never repair on read.

        统计只有旧单父字段而没有树边的关系；读取时绝不暗中修补。
        """
        row = self.conn.execute(
            "SELECT COUNT(*) AS total FROM nodes n WHERE n.parent IS NOT NULL "
            "AND n.parent != '' AND NOT EXISTS (SELECT 1 FROM edges e "
            "WHERE e.src = n.parent AND e.dst = n.id "
            "AND e.kind = 'tree_child:' || e.src)"
        ).fetchone()
        return int(row["total"])

    def tree_parents(self, node_id: str, limit: int) -> list[str]:
        """Read directionally valid parent edges with a database-side cap.

        在 SQL 层限制并验证指向子节点的父边。
        """
        if limit < 1:
            raise ValueError("tree limit must be positive")
        rows = self.conn.execute(
            "SELECT src FROM edges WHERE dst = ? AND src != dst "
            "AND kind = 'tree_child:' || src ORDER BY src LIMIT ?",
            (node_id, limit),
        ).fetchall()
        return [str(row["src"]) for row in rows]

    def tree_children(self, node_id: str, limit: int) -> list[str]:
        """Read directionally valid child edges with a database-side cap.

        在 SQL 层限制并验证指向子节点的父边。
        """
        if limit < 1:
            raise ValueError("tree limit must be positive")
        rows = self.conn.execute(
            "SELECT dst FROM edges WHERE src = ? AND src != dst "
            "AND kind = 'tree_child:' || src ORDER BY dst LIMIT ?",
            (node_id, limit),
        ).fetchall()
        return [str(row["dst"]) for row in rows]

    def current_evidence_ids(self, node_id: str, limit: int) -> list[str]:
        """Read bounded Source IDs linked to the current committed revision.

        有界读取当前提交版本的证据编号，不查询历史版本或正文。
        """
        if limit < 1:
            raise ValueError("evidence limit must be positive")
        rows = self.conn.execute(
            "SELECT ae.source FROM artifact_evidence ae "
            "JOIN nodes n ON n.id = ae.entity AND n.revision = ae.revision "
            "WHERE ae.entity = ? ORDER BY ae.source LIMIT ?",
            (node_id, limit),
        ).fetchall()
        return [str(row["source"]) for row in rows]

    def active_dependents(self, node_id: str, limit: int) -> list[str]:
        """Read bounded active memory IDs whose current lineage derives from a child.

        有界读取当前血缘引用子节点的有效记忆编号；坏旧 JSON 不参与。
        """
        if limit < 1:
            raise ValueError("dependency limit must be positive")
        rows = self.conn.execute(
            "SELECT DISTINCT n.id FROM nodes n "
            "JOIN json_each(CASE WHEN json_valid(n.lineage) THEN "
            "CASE WHEN json_type(n.lineage, '$.derived_from') = 'array' "
            "THEN n.lineage ELSE '{}' END ELSE '{}' END, "
            "'$.derived_from') d ON d.value = ? "
            "WHERE n.family = 'memory' AND n.state = 'active' "
            "ORDER BY n.id LIMIT ?",
            (node_id, limit),
        ).fetchall()
        return [str(row["id"]) for row in rows]

    def active_tree_parents(self, node_id: str, limit: int) -> list[str]:
        """Cap ordered edges only after both current memory heads are active.

        仅在两端当前记忆均有效后对有序父边限量。
        """
        if limit < 1:
            raise ValueError("tree limit must be positive")
        rows = self.conn.execute(
            "SELECT e.src FROM edges e "
            "JOIN nodes p ON p.id = e.src AND p.family = 'memory' AND p.state = 'active' "
            "JOIN nodes c ON c.id = e.dst AND c.family = 'memory' AND c.state = 'active' "
            "WHERE e.dst = ? AND e.src != e.dst "
            "AND e.kind = 'tree_child:' || e.src ORDER BY e.src LIMIT ?",
            (node_id, limit),
        ).fetchall()
        return [str(row["src"]) for row in rows]

    def active_tree_children(self, node_id: str, limit: int) -> list[str]:
        """Cap ordered edges only after both current memory heads are active.

        仅在两端当前记忆均有效后对有序子边限量。
        """
        if limit < 1:
            raise ValueError("tree limit must be positive")
        rows = self.conn.execute(
            "SELECT e.dst FROM edges e "
            "JOIN nodes p ON p.id = e.src AND p.family = 'memory' AND p.state = 'active' "
            "JOIN nodes c ON c.id = e.dst AND c.family = 'memory' AND c.state = 'active' "
            "WHERE e.src = ? AND e.src != e.dst "
            "AND e.kind = 'tree_child:' || e.src ORDER BY e.dst LIMIT ?",
            (node_id, limit),
        ).fetchall()
        return [str(row["dst"]) for row in rows]

    def edges_of(self, node_id: str) -> list[tuple[str, str, float]]:
        """Read both endpoints as other-ID, kind and weight; omit direction / 读取两端连接的另一端编号、类型及权重，不包含方向。"""
        rows = self.conn.execute(
            "SELECT dst AS other, kind, weight FROM edges WHERE src = ? "
            "UNION SELECT src AS other, kind, weight FROM edges WHERE dst = ?",
            (node_id, node_id),
        ).fetchall()
        return [(str(r["other"]), str(r["kind"]), float(r["weight"])) for r in rows]

    def inspect_record(self, node_id: str) -> dict:
        """Read stored version headers and available immutable evidence without fabrication / 读取已存版本头部及可用不可变证据，不补造缺失信息。"""
        versions = self.conn.execute(
            "SELECT v.revision, v.op, v.at, v.blob, v.header, b.content "
            "FROM artifact_versions v LEFT JOIN blobs b ON b.hash = v.blob "
            "WHERE v.entity = ? ORDER BY v.revision DESC",
            (node_id,),
        ).fetchall()
        sources = self.conn.execute(
            "SELECT s.id, s.umo, s.at, s.role, s.blob, s.flags, b.content AS text "
            "FROM sources s LEFT JOIN blobs b ON b.hash = s.blob "
            "WHERE s.id IN (SELECT source FROM evidence WHERE node = ? "
            "UNION SELECT source FROM artifact_evidence WHERE entity = ?) "
            "ORDER BY s.at",
            (node_id, node_id),
        ).fetchall()
        return {
            "versions": [dict(row) for row in versions],
            "sources": [dict(row) for row in sources],
        }

    def _commit_conn(
        self,
        art: Artifact,
        *,
        expected_revision: int,
        op: str,
        reason: str,
        source_ids: tuple[str, ...] = (),
        state_events: tuple[StateEvent, ...] = (),
    ) -> None:
        """Write one revision inside the caller-owned transaction; never commit or update cache here / 在调用方事务中写入一个版本，此处不独立提交或更新缓存。"""
        header = art.header
        now = now_iso()
        row = self.conn.execute(
            "SELECT revision FROM nodes WHERE id = ?", (header.id,)
        ).fetchone()
        current = int(row["revision"]) if row is not None else 0
        if current != int(expected_revision):
            raise VersionError(
                f"revision conflict: expected {expected_revision}, current {current}"
            )
        previous = self.get(header.id) if current else None
        assert_next_revision(previous, art)
        content, blob = payload_blob(art.payload)
        args = node_values(header, art.payload, now, blob)
        header_blob = stored_header(header)
        self.conn.execute(
            "INSERT OR IGNORE INTO blobs(hash, content, at) VALUES(?, ?, ?)",
            (blob, content, now),
        )
        self.conn.execute(UPSERT_SQL, args)
        self.conn.execute(
            "INSERT INTO versions(entity, revision, blob, header, at) "
            "VALUES(?, ?, ?, ?, ?)",
            (header.id, int(header.revision), blob, header_blob, now),
        )
        self.conn.execute(
            "INSERT INTO artifact_versions(entity, revision, op, blob, header, at) "
            "VALUES(?, ?, ?, ?, ?, ?)",
            (header.id, int(header.revision), op, blob, header_blob, now),
        )
        for source_id in source_ids:
            self.conn.execute(
                "INSERT OR IGNORE INTO artifact_evidence(entity, revision, source) "
                "VALUES(?, ?, ?)",
                (header.id, int(header.revision), str(source_id)),
            )
        for event in state_events:
            event.validate()
            self.conn.execute(
                "INSERT OR IGNORE INTO state_events("
                "id, entity, revision_seen, op, delta, at) "
                "VALUES(?, ?, ?, ?, ?, ?)",
                (
                    event.id,
                    event.entity_id,
                    event.revision_seen,
                    event.op,
                    dump_json(event.delta),
                    event.at or now,
                ),
            )
        before = str(current) if current else None
        append_ledger_conn(
            self.conn,
            op,
            header.id,
            before,
            str(header.revision),
            reason,
            now,
        )
