"""Prepare explicit offline multi-parent review; no model, scheduling or writes.

离线准备多父复核计划；未接入模型、调度或自动写入。
"""
from __future__ import annotations

import re
from dataclasses import dataclass, replace
from typing import Protocol

from .dream_impact import inspect_correction_impact
from .dream_reconcile import _CORRECTION, _instant
from .ports import DreamImpactStore, SourceStore

try:
    from ..core.domain.memory.artifact import Lineage, revise, validate
    from ..core.domain.memory.tree_change import TreeChange, TreeLink, TreeRevision
except ImportError:
    from core.domain.memory.artifact import Lineage, revise, validate
    from core.domain.memory.tree_change import TreeChange, TreeLink, TreeRevision


class ReconstructionStore(DreamImpactStore, Protocol):
    """Current bounded inbound snapshots, borrowed from the existing tree store."""

    def tree_snapshot(self, child_id: str) -> tuple[TreeLink, ...]: ...
    def tree_children(self, node_id: str, limit: int) -> list[str]: ...


@dataclass(frozen=True)
class ParentReview:
    """Explicit external semantic review, bound to an observed parent revision.

    keep attests the existing text; revise supplies reviewed text. Neither action
    is inferred from the existence of other evidence. This DTO is not persisted.
    """

    node_id: str
    expected_revision: int
    action: str
    text: str = ""


@dataclass(frozen=True)
class ReconstructionResult:
    """Content-free blockers plus an optional private plan; never log the plan."""

    change: TreeChange | None
    blockers: tuple[str, ...] = ()


def prepare_reconstruction(
    artifacts: ReconstructionStore, sources: SourceStore, child_id: str,
    correction_source_id: str, *, operation_id: str, now: str,
    reviews: tuple[ParentReview, ...] = (),
    max_depth: int = 3, max_visits: int = 32,
) -> ReconstructionResult:
    """Plan one same-session explicit correction and all corroborated ancestors.

    Only identical single-dependency impressions can retire without a review.
    Other ancestors require keep/revise/retire review; any defer blocks the group.
    The caller retains this exact plan for transaction retries, not a rebuilt one.
    """
    def blocked(reason: str) -> ReconstructionResult:
        return ReconstructionResult(None, (reason,))

    if not re.fullmatch(r"[A-Za-z0-9_:-]{1,128}", operation_id):
        raise ValueError("invalid tree operation ID")
    prepared_at = _instant(now)
    if prepared_at is None:
        raise ValueError("timezone-aware preparation time required")
    impact = inspect_correction_impact(
        artifacts, sources, child_id, max_depth=max_depth, max_visits=max_visits)
    if impact.blockers:
        return ReconstructionResult(None, impact.blockers)
    ids = (child_id, *sorted(impact.affected_ids))
    if len(ids) > 32:
        return blocked("plan_limit")
    nodes = {key: artifacts.get(key) for key in ids}
    child = nodes[child_id]
    if child is None or any(node is None for node in nodes.values()):
        return blocked("missing_node")
    if (child.header.scope != "private" or child.header.shareable != "private_only"
            or child.payload.get("level") != "fact"
            or set(child.payload) != {"level", "text"}
            or len(child.header.lineage.sources) != 1
            or child.header.lineage.derived_from):
        return blocked("unsupported_child")
    original_id = child.header.lineage.sources[0]
    proof = sources.sources_by_ids([original_id, correction_source_id])
    original, correction = proof.get(original_id), proof.get(correction_source_id)
    if original is None or correction is None:
        return blocked("missing_correction_evidence")
    old_at, new_at = _instant(original.at), _instant(correction.at)
    if (original.id == correction.id or original.role != "user"
            or correction.role != "user" or not original.session_id
            or correction.session_id != original.session_id
            or original.speaker_id != child.header.subject_id
            or correction.speaker_id != original.speaker_id
            or correction.reply_to != original.id or not _CORRECTION.match(correction.text)
            or old_at is None or new_at is None or new_at <= old_at
            or new_at > prepared_at or not _CORRECTION.sub("", correction.text).strip()):
        return blocked("unconfirmed_correction")
    if len(reviews) > 31 or len(correction.text) > 16384:
        return blocked("plan_limit")
    review_map = {item.node_id: item for item in reviews}
    if len(review_map) != len(reviews) or not set(review_map) <= set(impact.affected_ids):
        return blocked("invalid_review_coverage")
    before = []
    actions = {}
    for key in ids:
        node = nodes[key]
        if (node.header.family != "memory" or node.header.state != "active"
                or (node.header.subject_id, node.header.scope, node.header.shareable) !=
                (child.header.subject_id, child.header.scope, child.header.shareable)):
            return blocked("identity_mismatch")
        evidence = node.header.lineage.sources
        if (not evidence or len(evidence) > 16 or
                set(artifacts.current_evidence_ids(key, 17)) != set(evidence)):
            return blocked("missing_version_evidence")
        source_rows = sources.sources_by_ids(list(evidence))
        if (set(source_rows) != set(evidence) or any(
                row.session_id != original.session_id or row.role != "user"
                or row.speaker_id != original.speaker_id for row in source_rows.values())):
            return blocked("evidence_scope")
        try:
            snapshot = artifacts.tree_snapshot(key)
        except ValueError:
            return blocked("invalid_snapshot")
        if (set(link.parent for link in snapshot) !=
                set(artifacts.active_dependents(key, 9)) or
                any(link.parent not in nodes for link in snapshot)):
            return blocked("dependency_changed")
        children = set(artifacts.tree_children(key, 33))
        if children != set(node.header.lineage.derived_from):
            return blocked("child_dependency_mismatch")
        if not children <= set(ids):
            return blocked("unreviewed_children")
        before.append((key, snapshot))
        if key == child_id:
            continue
        if node.payload.get("level") != "impression" or set(node.payload) != {"level", "text"}:
            return blocked("unsupported_parent")
        review = review_map.get(key)
        if review is None:
            if (node.payload["text"] == child.payload["text"]
                    and node.header.lineage.derived_from == (child_id,)
                    and node.header.lineage.sources == (original_id,)):
                actions[key] = "retire"
                continue
            return blocked("review_required")
        if review.expected_revision != node.header.revision:
            return blocked("review_version_conflict")
        if review.action == "defer":
            return blocked("review_deferred")
        if (review.action not in ("keep", "revise", "retire")
                or len(review.text) > 16384
                or (review.action == "revise" and not review.text.strip())
                or (review.action != "revise" and review.text)):
            return blocked("invalid_review")
        actions[key] = review.action
    retired = {key for key, action in actions.items() if action == "retire"}
    writes = []
    for key in ids:
        node = nodes[key]
        evidence = tuple(sorted(set((*node.header.lineage.sources, correction.id))))
        payload = dict(node.payload)
        if key == child_id:
            payload["text"] = correction.text
        elif actions[key] == "revise":
            payload["text"] = review_map[key].text
        derived = node.header.lineage.derived_from
        if key not in retired:
            derived = tuple(item for item in derived if item not in retired)
        updated = revise(node, payload=payload,
                         state="forgotten" if key in retired else "active",
                         lineage=Lineage(sources=evidence, derived_from=derived))
        # revise() stamps wall time; use the supplied preparation clock so the
        # same inputs and clock produce the same operation digest on retries.
        updated = replace(updated, header=replace(updated.header,
                          time=replace(node.header.time, updated=now)))
        validate(updated)
        writes.append(TreeRevision(updated, node.header.revision, evidence))
    after = tuple((key, tuple(link for link in links
                             if key not in retired and link.parent not in retired))
                  for key, links in before)
    change = TreeChange(operation_id, tuple(writes),
                        tuple((key, nodes[key].header.revision) for key in ids),
                        tuple(before), after, "revise", "dream explicit reviewed correction")
    return ReconstructionResult(change)
