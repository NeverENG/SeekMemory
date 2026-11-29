"""Offline reviewed plans preserve evidence through atomic writes and Recall."""
from __future__ import annotations

import sqlite3
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from app.budget import ContextBudget
from core.artifact import Lineage, make, revise
from core.graph import Graph
from core.source import Source
from core.versioning import VersionError
from maintain.dream_reconstruction import ParentReview, prepare_reconstruction
from maintain.writer import MaintenanceWriter
from services.recall_service import RecallService
from services.tree_service import TreeService
from store import open_store
from store.cache import Cache


class DreamReconstructionTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = str(Path(directory.name) / "memory.db")
        self.db = open_store(self.path)
        self.addCleanup(self.db.close)
        self.original = Source("s1", "t1", "private:u", "u", "user",
                               "我今天在北京出差", "2026-11-01T10:00:00+08:00")
        self.correction = Source("s2", "t2", "private:u", "u", "user",
                                 "更正：我只在北京出差，不是常住北京",
                                 "2026-11-02T10:00:00+08:00", reply_to="s1")
        self.db.sources.append_sources([self.original, self.correction])
        self.node("child", "我常住北京", level="fact")
        self.node("left", "我常住北京", derived=("child",))
        self.node("right", "我的生活地点在北京", derived=("child",))
        self.cache = Cache(self.db.artifacts)
        self.cache.load()
        self.writer = MaintenanceWriter(self.db.artifacts, self.cache)

    def node(self, key, text, *, level="impression", derived=(), sources=("s1",)):
        art = make("memory", {"level": level, "text": text}, id=key, subject_id="u",
                   lineage=Lineage(sources=sources, derived_from=derived))
        self.db.artifacts.commit(art, expected_revision=0, op="create", source_ids=sources)
        for child in derived:
            self.db.artifacts.add_edge(key, child, "tree_child:" + key, 1.0)
        return art

    def plan(self, reviews=None, **limits):
        return prepare_reconstruction(
            self.db.artifacts, self.db.sources, "child", "s2", operation_id="review:1",
            now="2026-11-03T10:00:00+08:00",
            reviews=(ParentReview("right", 1, "revise", "我曾在北京出差"),)
            if reviews is None else reviews, **limits)

    def test_mixed_parent_decisions_are_read_only_deterministic_and_atomic(self):
        ledger = self.db.ledger.last_hash()
        result = self.plan()
        self.assertEqual(result.blockers, ())
        self.assertEqual(result, self.plan())
        self.assertEqual(self.db.ledger.last_hash(), ledger)
        self.assertEqual(self.db.artifacts.get("child").header.revision, 1)
        self.assertEqual(self.writer.execute_tree(result.change), 3)
        self.assertEqual(self.db.artifacts.get("left").header.state, "forgotten")
        self.assertEqual(self.db.artifacts.get("right").payload["text"], "我曾在北京出差")
        self.assertEqual(self.db.artifacts.tree_parents("child", 8), ["right"])
        self.assertEqual(self.db.artifacts.get("child").header.lineage.sources, ("s1", "s2"))
        self.assertEqual(len(self.db.artifacts.history("child")), 2)
        self.assertEqual(self.db.sources.sources_by_ids(["s1"])["s1"], self.original)
        self.assertTrue(self.db.ledger.verify())
        self.assertEqual(self.writer.execute_tree(result.change), 0)
        reopened = open_store(self.path)
        self.addCleanup(reopened.close)
        self.assertFalse(reopened.artifacts.commit_tree_change(result.change))

    def test_other_evidence_does_not_automatically_authorize_keep(self):
        self.db.sources.append_sources([Source("s3", "t3", "private:u", "u", "user",
                                              "其他观察", "2026-11-01T11:00:00+08:00")])
        self.node("root", "综合总结", derived=("right",), sources=("s1", "s3"))
        self.assertEqual(self.plan().blockers, ("review_required",))
        reviews = (ParentReview("right", 1, "revise", "我曾在北京出差"),
                   ParentReview("root", 1, "keep"))
        result = self.plan(reviews)
        self.assertIsNotNone(result.change)
        self.writer.execute_tree(result.change)
        self.assertEqual(self.db.artifacts.get("root").payload["text"], "综合总结")
        self.assertEqual(self.db.artifacts.get("root").header.lineage.sources, ("s1", "s2", "s3"))

    def test_shared_ancestor_requires_one_review_and_one_revision(self):
        self.node("root", "上层总结", derived=("left", "right"))
        self.assertEqual(self.plan().blockers, ("review_required",))
        result = self.plan((ParentReview("right", 1, "revise", "我曾在北京出差"),
                            ParentReview("root", 1, "revise", "北京出差经历")))
        self.writer.execute_tree(result.change)
        self.assertEqual(len(self.db.artifacts.history("root")), 2)
        self.assertEqual(self.db.artifacts.get("root").header.lineage.derived_from, ("right",))
        self.assertEqual(self.db.artifacts.tree_parents("left", 8), [])
        self.assertEqual(self.db.artifacts.tree_parents("right", 8), ["root"])

    def test_defer_invalid_and_stale_reviews_never_prepare_partial_changes(self):
        cases = [((ParentReview("right", 1, "defer"),), "review_deferred"),
                 ((ParentReview("right", 2, "keep"),), "review_version_conflict"),
                 ((ParentReview("right", 1, "revise", " "),), "invalid_review"),
                 ((ParentReview("right", 1, "unknown"),), "invalid_review"),
                 ((ParentReview("other", 1, "keep"),), "invalid_review_coverage"),
                 ((ParentReview("right", 1, "keep"),) * 2, "invalid_review_coverage")]
        before = self.db.ledger.last_hash()
        for reviews, blocker in cases:
            with self.subTest(blocker=blocker):
                result = self.plan(reviews)
                self.assertIsNone(result.change)
                self.assertEqual(result.blockers, (blocker,))
        self.assertEqual(before, self.db.ledger.last_hash())

    def test_changed_circumstances_or_unattributable_sources_defer(self):
        for correction in (replace(self.correction, text="我现在搬到杭州了"),
                           replace(self.correction, speaker_id="other"),
                           replace(self.correction, session_id="other"),
                           replace(self.correction, reply_to="missing"),
                           replace(self.correction, at=self.original.at)):
            with self.subTest(correction=correction):
                with patch.object(self.db.sources, "sources_by_ids",
                                  wraps=self.db.sources.sources_by_ids) as lookup:
                    # Replace only the external Source port; the planner remains real.
                    lookup.side_effect = lambda ids: {
                        key: value for key, value in (("s1", self.original), ("s2", correction))
                        if key in ids}
                    self.assertEqual(self.plan().blockers, ("unconfirmed_correction",))

    def test_cross_scope_and_truncated_graphs_defer(self):
        self.node("root", "共享祖先", derived=("right",))
        self.assertIn("depth_limit", self.plan(max_depth=1).blockers)
        self.assertIn("visit_limit", self.plan(max_visits=1).blockers)
        parent = self.db.artifacts.get("right")
        self.db.artifacts.commit(revise(parent, scope="shared"), expected_revision=1,
                                 op="revise", source_ids=("s1",))
        self.assertIn("identity_mismatch", self.plan().blockers)

    def test_foreign_session_parent_evidence_is_not_accepted(self):
        self.db.sources.append_sources([Source("s3", "t3", "elsewhere", "u", "user", "private")])
        self.node("root", "其他会话总结", derived=("right",), sources=("s1", "s3"))
        result = self.plan((ParentReview("right", 1, "keep"), ParentReview("root", 1, "keep")))
        self.assertEqual(result.blockers, ("evidence_scope",))

    def test_retirement_does_not_leave_unreviewed_external_children(self):
        self.node("extra", "其他事实", level="fact")
        self.db.artifacts.add_edge("left", "extra", "tree_child:left", 1.0)
        self.assertEqual(self.plan().blockers, ("child_dependency_mismatch",))

    def test_outside_child_dependency_defers_even_with_explicit_keep_review(self):
        self.node("extra", "其他事实", level="fact")
        self.node("root", "其他事实总结", derived=("right", "extra"))
        result = self.plan((ParentReview("right", 1, "keep"), ParentReview("root", 1, "keep")))
        self.assertEqual(result.blockers, ("unreviewed_children",))

    def test_version_conflict_rejects_exact_prepared_plan(self):
        result = self.plan()
        parent = self.db.artifacts.get("right")
        self.db.artifacts.commit(revise(parent, payload={"level": "impression", "text": "newer"}),
                                 expected_revision=1, op="revise", source_ids=("s1",))
        with self.assertRaises(VersionError):
            self.writer.execute_tree(result.change)
        self.assertEqual(self.db.artifacts.get("child").header.revision, 1)

    def test_edge_snapshot_conflict_rejects_prepared_plan(self):
        change = self.plan().change
        self.db.artifacts.add_edge("unplanned", "child", "tree_child:unplanned", 1.0)
        with self.assertRaises(VersionError):
            self.writer.execute_tree(change)
        self.assertEqual(self.db.artifacts.get("child").header.revision, 1)

    def test_cycle_is_reported_without_a_plan(self):
        child = self.db.artifacts.get("child")
        self.db.artifacts.commit(revise(child, lineage=Lineage(
            sources=("s1",), derived_from=("right",))), expected_revision=1,
            op="revise", source_ids=("s1",))
        self.db.artifacts.add_edge("child", "right", "tree_child:child", 1.0)
        self.assertIn("cycle", self.plan().blockers)

    def test_missing_evidence_and_incomplete_dependency_defer(self):
        self.node("missing", "unsupported", sources=("unavailable",), derived=("right",))
        self.assertIn("missing_evidence", self.plan().blockers)
        self.node("lineage_only", "unsupported", sources=("s1",))
        node = self.db.artifacts.get("lineage_only")
        self.db.artifacts.commit(revise(node, lineage=Lineage(
            sources=("s1",), derived_from=("child",))), expected_revision=1,
            op="revise", source_ids=("s1",))
        self.assertIn("lineage_without_edge", self.plan().blockers)

    def test_two_identical_single_dependency_parents_can_retire_by_rule(self):
        right = self.db.artifacts.get("right")
        self.db.artifacts.commit(revise(right, payload={"level": "impression", "text": "我常住北京"}),
                                 expected_revision=1, op="revise", source_ids=("s1",))
        result = self.plan(())
        self.assertEqual(result.blockers, ())
        self.writer.execute_tree(result.change)
        self.assertEqual(self.db.artifacts.tree_parents("child", 8), [])
        self.assertIsNone(self.cache.get("right"))

    def test_cross_viewer_recall_does_not_disclose_private_correction(self):
        self.writer.execute_tree(self.plan().change)
        service = RecallService(
            cache=self.cache, graph=Graph(self.db.artifacts), artifacts=self.db.artifacts,
            sources=self.db.sources, budget=ContextBudget(injection_chars=600),
            config=lambda key, default: {"source_recall_enabled": False}.get(key, default),
            owner_umo=lambda: "private:u", tree=TreeService(self.db.artifacts, self.cache),
            tree_enabled=True)
        block, info = service.query("北京出差", "private:other", True, "other")
        self.assertNotIn(self.correction.text, block)
        self.assertNotIn("我曾在北京出差", block)

    def test_failed_parent_write_rolls_back_and_exact_plan_retries(self):
        change = self.plan().change
        before = self.db.ledger.last_hash()
        self.db.conn.execute("CREATE TRIGGER reject_right BEFORE UPDATE ON nodes "
                             "WHEN NEW.id = 'right' BEGIN SELECT RAISE(ABORT, 'reject'); END")
        with self.assertRaises(sqlite3.IntegrityError):
            self.writer.execute_tree(change)
        self.assertEqual(self.db.ledger.last_hash(), before)
        self.assertEqual(self.db.artifacts.tree_parents("child", 8), ["left", "right"])
        self.assertEqual(self.db.artifacts.get("child").header.revision, 1)
        self.db.conn.execute("DROP TRIGGER reject_right")
        self.writer.execute_tree(change)
        self.assertEqual(self.writer.execute_tree(change), 0)

    def test_cache_failure_repairs_without_repeating_versions(self):
        change = self.plan().change
        with patch.object(self.cache, "put", side_effect=RuntimeError("cache")):
            with self.assertRaises(RuntimeError):
                self.writer.execute_tree(change)
        self.writer.retry_writebacks()
        self.assertEqual(self.writer.execute_tree(change), 0)
        self.assertEqual(self.cache.get("right").payload["text"], "我曾在北京出差")
        self.assertIsNone(self.cache.get("left"))

    def test_corrected_recall_is_read_only_and_retired_summary_is_absent(self):
        self.writer.execute_tree(self.plan().change)
        service = RecallService(
            cache=self.cache, graph=Graph(self.db.artifacts), artifacts=self.db.artifacts,
            sources=self.db.sources, budget=ContextBudget(injection_chars=600),
            config=lambda key, default: {"source_recall_enabled": False, "recall_k": 3}.get(key, default),
            owner_umo=lambda: "private:u", tree=TreeService(self.db.artifacts, self.cache),
            tree_enabled=True)
        before = self.db.ledger.last_hash()
        block, info = service.query("我在北京出差", "private:u", True, "u")
        self.assertIn("child", info["picked_ids"])
        self.assertNotIn("left", info["picked_ids"])
        self.assertIn("出差", block)
        self.assertNotIn("我常住北京", block)
        self.assertEqual(self.db.ledger.last_hash(), before)


if __name__ == "__main__":
    unittest.main()
