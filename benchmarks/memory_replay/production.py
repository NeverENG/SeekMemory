"""Wire existing write, Dream, maintenance and read-only recall services for replay.

为重放接线既有写入、夜间整理、维护和只读检索服务。
"""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import asdict, dataclass
from pathlib import Path
import sqlite3

from app.budget import budget_from_config
from app.config import DEFAULTS, Settings
from app.dream import DreamCycle
from core.domain.memory.artifact import content_of
from core.domain.memory.disclosure import DEFAULT_PRIVACY_POLICY, DisclosureLevel, RecallScene
from core.domain.memory.graph import Graph
from core.domain.memory.source import Source
from core.domain.operations.capacity import CapacityGovernor, CapacityThresholds
from perceive.buffer import Buffer
from recall.assemble import build_with_meta
from recall.designated import current_heads, deliverable
from recall.history import trajectory
from recall.retriever import HybridRetriever
from recall.scope import visible
from recall.temporal import filter_valid, in_window, query_window
from recall.selection import _conf_bool
from services.background_service import BackgroundService
from services.capacity_service import CapacityService
from services.ingest_service import IngestService
from services.maintenance_service import MaintenanceService
from services.recall_service import RecallService
from store import open_store
from store.cache import Cache
from webui.jobs import Jobs
from webui.trace import Trace

from .clock import Clock, UTC8
from .corpus import OWNER, TimedProbe
from .scoring import Piece
from .spec import SCENES

# Freeze the compared policies even if the caller's host overrides its defaults.
# 即使宿主有自定义配置，两次对照也使用同一组冻结设置。
SETTINGS = {**DEFAULTS, "owner_umo": OWNER, "explore_rate": 0.0, "ingest_enabled": False,
            "dream_enabled": True, "dream_time": "03:30", "dream_max_batches": 12,
            "dream_max_calls": 12, "dream_batch_tokens": 3_500, "dream_token_budget": 100_000,
            "recall_k": 8, "budget_chars": 600}
# Leave production admission enabled, but let a day's synthetic batch fit its queue.
# 保留生产接纳规则，给合成历史的一天消息留出待处理空间。
THRESHOLDS = CapacityThresholds(pending_pressured_rows=800, pending_saturated_rows=2_000,
                                pending_protective_rows=4_000, pending_pressured_age_seconds=3 * 86400,
                                pending_saturated_age_seconds=7 * 86400, pending_protective_age_seconds=30 * 86400)


def configuration() -> dict:
    """Return the public settings and bounded capacity values recorded in a run / 返回写入报告的配置及容量限额。"""
    return {"settings": dict(SETTINGS), "capacity": asdict(THRESHOLDS)}


class _Journal:
    """Discard host diagnostics rather than risk recording prompts or model text / 丢弃宿主诊断，避免保存提示词或模型正文。"""

    @contextmanager
    def span(self, *_args, **_kwargs):
        yield {}

    def record(self, *_args, **_kwargs):
        pass

    info = warning = error = record


def _piece(art, text: str = "", *, full: bool = True) -> Piece:
    return Piece(frozenset(art.header.lineage.sources), text or content_of(art),
                 str(art.payload.get("level", "")) == "impression", full)


@dataclass(frozen=True)
class Observation:
    """A read-only result and its staging evidence / 只读查询结果及各阶段的证据。"""

    text: str
    info: dict
    ranked: tuple[Piece, ...]
    picked: tuple[Piece, ...]
    delivered: tuple[Piece, ...]
    stored: tuple[Piece, ...]


class Production:
    """Own an isolated SQLite run and let production services own all memory writes.

    持有隔离运行库；全部记忆写入仍由生产服务负责。
    """

    def __init__(self, path: Path, clock: Clock, model, *, snapshot: Path | None = None) -> None:
        self.clock = clock
        self.model = model
        self.db = open_store(str(path))
        if snapshot is not None:
            from contextlib import closing

            try:
                with closing(sqlite3.connect(snapshot.resolve().as_uri() + "?mode=ro", uri=True)) as connection:
                    connection.backup(self.db.conn)
            except BaseException:
                self.db.close()
                raise
        self.conf = Settings(SETTINGS).get
        self.cache = Cache(self.db.artifacts)
        self.cache.load()
        self.graph = Graph(self.db.artifacts)
        self.buffer = Buffer(extraction=self.db.extraction)
        journal = _Journal()
        jobs = Jobs(journal)
        self.dream = DreamCycle(self.db.dreams, self.conf, clock=lambda: self.clock.now)
        self.ingest = IngestService(buffer=self.buffer, artifacts=self.db.artifacts, sources=self.db.sources,
                                    extraction=self.db.extraction, cache=self.cache, graph=self.graph, journal=journal,
                                    config=self.conf, provider_for=self._provider,
                                    owner_id=lambda: SCENES["owner"][1], logger=journal,
                                    relationship_events=self.db.relationship_events)
        maintenance = MaintenanceService(artifacts=self.db.artifacts, sources=self.db.sources, cache=self.cache,
                                         journal=journal, task_id=lambda: jobs.task_id, logger=journal, config=self.conf,
                                         persona_model=self._provider, clock=lambda: self.clock.now.replace(tzinfo=UTC8),
                                         relationship_events=self.db.relationship_events, provider_for=self._provider)
        capacity = CapacityService(metrics=self.db.metrics, extraction=self.db.extraction, maintenance=maintenance,
                                   trace=Trace(), journal=journal, governor=CapacityGovernor(THRESHOLDS), config=self.conf,
                                   logger=journal, on_release=self.buffer.reload)
        self.background = BackgroundService(jobs=jobs, checkpoint=None, buffer=self.buffer, capacity=capacity,
                                            ingest=self.ingest, maintenance=maintenance, dream=self.dream,
                                            runtime_worker=None, journal=journal, config=self.conf, logger=journal)
        self.recall = RecallService(cache=self.cache, graph=self.graph, artifacts=self.db.artifacts,
                                    sources=self.db.sources, budget=budget_from_config(self.conf), config=self.conf,
                                    owner_umo=lambda: OWNER, hybrid_retriever=HybridRetriever(self.graph, self.cache))

    async def _provider(self, _session: str = ""):
        return self.model

    def capture(self, row: Source) -> None:
        """Admit one Source and its queue row via the production buffer / 通过生产缓冲区接纳原话及其队列项。"""
        self.buffer.add(row.session_id, row.text, row.speaker_id, source=row, at=row.at, role=row.role,
                        reply_to=row.reply_to or "", deferred=self.background.capacity.admit_deferred())

    async def night(self) -> dict:
        """Run one scheduled night, including production budgets and maintenance / 用生产预算及维护执行一次排程的夜间整理。"""
        if self.dream.due():
            await self.background.run_dream()
        self.model.check()
        row = self.db.dreams.get(self.clock.now.date().isoformat()) or {}
        summary = row.get("summary", {})
        queues = self.db.extraction.queue_counts()
        return {"day": self.clock.now.date().isoformat(), "status": row.get("status", "skipped"),
                "written": row.get("written", 0), "batches": row.get("batches", 0),
                "pending": len(self.buffer.items), "deferred": queues.get("deferred", 0),
                "dead": queues.get("dead", 0), "error_stages": [str(error).split(":", 1)[0] for error in row.get("errors", ())],
                "budget_stop": summary.get("budget", {}).get("stopped", "")}

    def observe(self, issue: TimedProbe, text: str) -> Observation:
        """Observe stored, chosen and actually delivered evidence without writing / 只读观察已存、选中和真正送达的记忆证据。"""
        session, speaker, private = SCENES[issue.probe.scene]
        block, info = self.recall.query(text, session, private, speaker)
        ranked = tuple(_piece(art) for key in info.get("picked_ids", ())
                       if (art := self.cache.get(key)) is not None)
        extra = tuple(dict.fromkeys((*info.get("pinned_ids", ()), *info.get("designated_ids", ()),
                                      *info.get("dropped_ids", ()))))
        picked = ranked + tuple(_piece(art) for key in extra if key not in info.get("picked_ids", ())
                                 and (art := self.cache.get(key)) is not None)
        keys = sorted({issue.ids[key] for rule in issue.probe.expected for key in rule.sources})
        stored = tuple(_piece(art) for art in self.db.artifacts.by_source_ids(keys))
        return Observation(block, info, ranked, picked, self._delivered(block, info, text, private), stored)

    def _delivered(self, block: str, info: dict, text: str, private: bool) -> tuple[Piece, ...]:
        result = []
        for key in info.get("final_ids", ()):
            art = self.cache.get(key) or self.db.artifacts.get(key)
            if art is None:
                continue
            level = DisclosureLevel(info.get("disclosure", {}).get(key, "silence"))
            overrides = {} if level is DisclosureLevel.FULL else {key: DEFAULT_PRIVACY_POLICY.safe_text(art, level)}
            notes = {key: trajectory(self.cache, art)} if art.payload.get("level") == "impression" else {}
            rendered, _, _ = build_with_meta([art], budget=50_000, text=text, is_private=private,
                                             notes=notes, overrides=overrides)
            sentence = rendered.removeprefix("你记得，").rstrip("。")
            if sentence and sentence in block:
                result.append(_piece(art, sentence, full=level is DisclosureLevel.FULL))
        return tuple(result)

    def pool(self, issue: TimedProbe, text: str) -> dict:
        """Count active, searchable and fully disclosable memories at this point.

        统计当时的有效、可检索和可全文披露的记忆数量。
        """
        session, speaker, private = SCENES[issue.probe.scene]
        active = self.cache.active()
        pool = filter_valid([art for art in visible(current_heads(active, self.db.artifacts), session, OWNER,
                                                    self.db.sources.source_umo)
                             if art.header.family != "relationship" and deliverable(art, text, private)])
        window = query_window(text)
        if window is not None:
            pool = [art for art in pool if art.header.family != "memory" or in_window(art, window)]
        keys = sorted({key for art in pool for key in art.header.lineage.sources})
        origins: dict[str, str] = {}
        for index in range(0, len(keys), 500):
            origins.update(self.db.sources.source_umos(keys[index:index + 500]))
        scene = RecallScene(session, speaker, OWNER, (speaker, SCENES["owner"][1], OWNER),
                            owner_private=private and _conf_bool(self.conf, "owner_private_full_enabled", False))
        quoteable = sum(art.header.family == "memory" and DEFAULT_PRIVACY_POLICY.decide(
            art, scene, 1.0, (origins.get(key, "") for key in art.header.lineage.sources)).level is DisclosureLevel.FULL
            for art in pool)
        return {"active_artifacts": len(active), "searchable_artifacts": len(pool), "fully_disclosable_memories": quoteable}

    def snapshot(self, path: Path) -> None:
        """Copy one checkpoint for inspection, never a whole run by default / 仅复制指定的检查点供诊断。"""
        connection = sqlite3.connect(path)
        try:
            self.db.conn.backup(connection)
        finally:
            connection.close()

    def close(self) -> None:
        """Close the owned run database / 关闭运行所持有的数据库。"""
        self.db.close()
