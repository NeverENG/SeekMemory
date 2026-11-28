"""D7 回归：命中冷却要真的生效，旧 last_used 也不得永久降权。

覆盖三件事：
1. 写入侧 checkpoint.flush() 必须把 last_used 落盘；
2. 读取侧"最近使用"惩罚只在命中后 30 分钟内生效，过期即恢复；
3. 排序上，窗口内的记忆让位，窗口外的记忆重新参与竞争。
"""

from __future__ import annotations

import os
import sys
import unittest
from datetime import datetime, timedelta
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.checkpoint import CheckpointManager  # noqa: E402
from core.artifact import Artifact, Strength, make, revise  # noqa: E402
from recall import drift  # noqa: E402
from recall.score import _recently_used, select  # noqa: E402
from store import open_store  # noqa: E402
from store.cache import Cache  # noqa: E402

CLOCK = "2026-11-28T12:00:00"


def _at(minutes: float) -> str:
    """返回相对固定时钟的 ISO 时间，便于断言 29/30/31 分钟边界。"""
    base = datetime.fromisoformat(CLOCK)
    return (base - timedelta(minutes=minutes)).isoformat(timespec="seconds")


def _memory(text: str, *, last_used: str | None = None,
            hits: int = 0, weight: float = 1.0) -> Artifact:
    payload = {"text": text, "level": "fact"}
    if last_used is not None:
        payload["last_used"] = last_used
    return make("memory", payload, strength=Strength(weight=weight, hits=hits))


class RecentlyUsedMarkerTest(unittest.TestCase):
    """读取侧：last_used 只在 30 分钟窗口内产生惩罚。"""

    def test_marker_inside_window_penalizes(self) -> None:
        art = _memory("他每天要吃一片降压药", last_used=_at(15), hits=1)
        with patch("recall.score._now", return_value=CLOCK):
            self.assertEqual(_recently_used(art), 1.0)

    def test_marker_at_window_edge_still_penalizes(self) -> None:
        art = _memory("他每天要吃一片降压药", last_used=_at(29.5), hits=1)
        with patch("recall.score._now", return_value=CLOCK):
            self.assertEqual(_recently_used(art), 1.0)

    def test_marker_at_thirty_minutes_stops_penalizing(self) -> None:
        art = _memory("他每天要吃一片降压药", last_used=_at(30), hits=1)
        with patch("recall.score._now", return_value=CLOCK):
            self.assertEqual(_recently_used(art), 0.0)

    def test_marker_after_window_stops_penalizing(self) -> None:
        art = _memory("他每天要吃一片降压药", last_used=_at(31), hits=1)
        with patch("recall.score._now", return_value=CLOCK):
            self.assertEqual(_recently_used(art), 0.0)

    def test_old_imported_marker_is_not_permanent(self) -> None:
        art = _memory("他每天要吃一片降压药", last_used="2020-01-01T00:00:00", hits=1)
        with patch("recall.score._now", return_value=CLOCK):
            self.assertEqual(_recently_used(art), 0.0)

    def test_missing_or_unparseable_marker_does_not_penalize(self) -> None:
        with patch("recall.score._now", return_value=CLOCK):
            self.assertEqual(_recently_used(_memory("无标记")), 0.0)
            self.assertEqual(
                _recently_used(_memory("坏标记", last_used="not-a-time", hits=1)), 0.0
            )

    def test_no_hits_never_penalizes(self) -> None:
        art = _memory("他每天要吃一片降压药", last_used=_at(1), hits=0)
        with patch("recall.score._now", return_value=CLOCK):
            self.assertEqual(_recently_used(art), 0.0)

    def test_legacy_alias_still_works(self) -> None:
        art = _memory("他每天要吃一片降压药", hits=1)
        art.payload["hot_until"] = _at(10)
        with patch("recall.score._now", return_value=CLOCK):
            self.assertEqual(_recently_used(art), 1.0)


class CheckpointWritesLastUsedTest(unittest.TestCase):
    """写入侧：真实强化路径必须落 last_used，否则冷却永远是死代码。"""

    def setUp(self) -> None:
        self.db = open_store(":memory:")
        self.addCleanup(self.db.close)
        self.cache = Cache(self.db.artifacts)
        self.art = _memory("他每天要吃一片降压药")
        self.db.artifacts.commit(self.art, expected_revision=0, op="create")
        self.cache.put(self.art)

    def test_flush_persists_recent_last_used(self) -> None:
        manager = CheckpointManager(self.db.artifacts, self.cache, cooldown_seconds=0)
        manager.record(self.art)
        self.assertEqual(manager.flush(), 1)
        latest = self.db.artifacts.get(self.art.header.id)
        stamp = latest.payload.get("last_used")
        self.assertIsInstance(stamp, str)
        self.assertTrue(stamp)
        written = datetime.fromisoformat(stamp)
        self.assertLess(abs(written - datetime.now()), timedelta(seconds=10))
        self.assertEqual(_recently_used(latest), 1.0)

    def test_explicit_flush_time_is_used(self) -> None:
        manager = CheckpointManager(self.db.artifacts, self.cache, cooldown_seconds=0)
        manager.record(self.art)
        self.assertEqual(manager.flush(now=CLOCK), 1)
        latest = self.db.artifacts.get(self.art.header.id)
        self.assertEqual(latest.payload.get("last_used"), CLOCK)

    def test_new_hit_refreshes_stale_marker(self) -> None:
        stale = revise(
            self.art,
            payload={**self.art.payload, "last_used": "2020-01-01T00:00:00"},
            strength=Strength(weight=1.1, hits=1),
        )
        self.db.artifacts.commit(
            stale, expected_revision=self.art.header.revision, op="revise")
        self.cache.put(stale)
        manager = CheckpointManager(self.db.artifacts, self.cache, cooldown_seconds=0)
        manager.record(stale)
        self.assertEqual(manager.flush(now=CLOCK), 1)
        latest = self.db.artifacts.get(self.art.header.id)
        self.assertEqual(latest.payload.get("last_used"), CLOCK)


class CooldownRankingTest(unittest.TestCase):
    """排序侧：窗口内的降权、窗口外的恢复，以及旧数据不再被永久压制。"""

    query = "我每天要吃什么药"

    def test_recent_use_yields_to_stale_marker_inside_window(self) -> None:
        recent = _memory("他每天要吃一片降压药", last_used=_at(10), hits=1, weight=1.2)
        stale = _memory("他每天要吃一片维生素", last_used=_at(40), hits=1, weight=1.0)
        with patch("recall.score._now", return_value=CLOCK):
            picked = select([recent, stale], self.query, now_days=0, k=1, explore=0.0)
        self.assertEqual(picked[0].header.id, stale.header.id)

    def test_penalty_expires_after_window(self) -> None:
        recent = _memory("他每天要吃一片降压药", last_used=_at(10), hits=1, weight=1.2)
        stale = _memory("他每天要吃一片维生素", last_used=_at(40), hits=1, weight=1.0)
        later = (datetime.fromisoformat(CLOCK) + timedelta(minutes=31)).isoformat()
        with patch("recall.score._now", return_value=later):
            picked = select([recent, stale], self.query, now_days=0, k=1, explore=0.0)
        self.assertEqual(picked[0].header.id, recent.header.id)

    def test_old_imported_marker_no_longer_hides_correct_answer(self) -> None:
        correct = _memory("他每天要吃一片降压药",
                          last_used="2020-01-01T00:00:00", hits=1, weight=1.1)
        other = _memory("他每天要吃一片维生素", hits=1, weight=1.0)
        with patch("recall.score._now", return_value=CLOCK):
            picked = select([correct, other], self.query, now_days=0, k=1, explore=0.0)
        self.assertEqual(picked[0].header.id, correct.header.id)


class DriftCooldownTest(unittest.TestCase):
    """偶然浮现也读 last_used：只冷却 30 分钟，不能永久排除。"""

    def test_recent_hit_is_excluded(self) -> None:
        art = _memory("他养了一只猫叫团子", last_used=_at(10), hits=1)
        with patch("recall.drift._now", return_value=CLOCK):
            self.assertFalse(drift.eligible(art))

    def test_old_marker_becomes_eligible(self) -> None:
        for marker in (_at(31), "2020-01-01T00:00:00"):
            with self.subTest(marker=marker):
                art = _memory("他养了一只猫叫团子", last_used=marker, hits=1)
                with patch("recall.drift._now", return_value=CLOCK):
                    self.assertTrue(drift.eligible(art))

    def test_zero_hits_or_bad_marker_stays_eligible(self) -> None:
        for art in (
            _memory("他养了一只猫叫团子", last_used=_at(1), hits=0),
            _memory("他养了一只猫叫团子", last_used="not-a-time", hits=1),
        ):
            with patch("recall.drift._now", return_value=CLOCK):
                self.assertTrue(drift.eligible(art))

    def test_best_of_skips_recent_but_recovers(self) -> None:
        art = _memory("他养了一只猫叫团子", last_used=_at(10), hits=1)
        with patch("recall.drift._now", return_value=CLOCK):
            self.assertIsNone(drift.best_of([art], seed=1))
        with patch("recall.drift._now", return_value=_at(-31)):
            picked = drift.best_of([art], seed=1)
        self.assertIsNotNone(picked)
        self.assertEqual(picked.header.id, art.header.id)


class CheckpointToRankingTest(unittest.TestCase):
    """端到端（进程内）：落盘后 30 分钟内降权，30 分钟后恢复。"""

    query = "我每天要吃什么药"

    def test_hit_cools_ranking_then_recovers(self) -> None:
        db = open_store(":memory:")
        self.addCleanup(db.close)
        cache = Cache(db.artifacts)
        target = _memory("他每天要吃一片降压药", weight=1.2)
        other = _memory("他每天要吃一片维生素", weight=1.0)
        for art in (target, other):
            db.artifacts.commit(art, expected_revision=0, op="create")
            cache.put(art)
        manager = CheckpointManager(db.artifacts, cache, cooldown_seconds=0)
        manager.record(target, at=_at(0))
        self.assertEqual(manager.flush(now=CLOCK), 1)
        latest = db.artifacts.get(target.header.id)
        with patch("recall.score._now", return_value=_at(0)):
            before = select([latest, other], self.query, now_days=0, k=1, explore=0.0)
        self.assertEqual(before[0].header.id, other.header.id)
        with patch("recall.score._now", return_value=_at(-31)):
            after = select([latest, other], self.query, now_days=0, k=1, explore=0.0)
        self.assertEqual(after[0].header.id, target.header.id)

    def test_reinforced_memory_only_cools_drift_for_window(self) -> None:
        db = open_store(":memory:")
        self.addCleanup(db.close)
        cache = Cache(db.artifacts)
        target = _memory("他养了一只猫叫团子")
        db.artifacts.commit(target, expected_revision=0, op="create")
        cache.put(target)
        manager = CheckpointManager(db.artifacts, cache, cooldown_seconds=0)
        manager.record(target, at=_at(0))
        self.assertEqual(manager.flush(now=CLOCK), 1)
        latest = db.artifacts.get(target.header.id)
        with patch("recall.drift._now", return_value=CLOCK):
            self.assertFalse(drift.eligible(latest))
        with patch("recall.drift._now", return_value=_at(-31)):
            self.assertTrue(drift.eligible(latest))


if __name__ == "__main__":
    unittest.main()
