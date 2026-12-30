"""Query candidates, rank, disclose and assemble; only the legacy build wrapper records injection.

查询候选、排序、披露及组装，仅旧 build 包装明确记录注入。
"""

from __future__ import annotations

import datetime
from collections.abc import Callable
from typing import Any

try:  # Plugin namespace / 插件命名空间。
    from ..app.ports import ArtifactCache, ArtifactStore, Retriever, SourceStore
    from ..core.domain.memory.disclosure import (
        RecallScene,
        PrivacyPolicy,
        DEFAULT_PRIVACY_POLICY,
    )
    from ..core.domain.memory.graph import Graph
    from ..core.domain.character.bot_behavior import trusted_self_persona
    from ..recall.assemble import build_with_meta as assemble_text_meta
    from ..recall.designated import deliverable, mark_given, current_heads
    from ..recall.drift import best_of as drift_best
    from ..recall.drift import should_drift
    from ..recall.gate import rank_pins
    from ..recall.history import trajectory
    from ..recall.intent import asks_self_impression, intent_of, is_continuity_return, is_topic_recall
    from ..recall.retriever import GraphRetriever, HybridRetriever
    from ..recall.scope import visible
    from ..recall.temporal import filter_valid, in_window, query_window
    from ..recall.score import select
    from ..recall.tree_query import LegacyTreeGap, TreeLookup, TreeQueryLimits, expand_tree
    from ..recall.source_query import query_recent
except ImportError:  # Top-level package / 顶层包。
    from app.ports import ArtifactCache, ArtifactStore, Retriever, SourceStore
    from core.domain.memory.disclosure import (
        RecallScene,
        PrivacyPolicy,
        DEFAULT_PRIVACY_POLICY,
    )
    from core.domain.memory.graph import Graph
    from core.domain.character.bot_behavior import trusted_self_persona

    from recall.assemble import build_with_meta as assemble_text_meta
    from recall.designated import deliverable, mark_given, current_heads
    from recall.drift import best_of as drift_best
    from recall.drift import should_drift
    from recall.gate import rank_pins
    from recall.history import trajectory
    from recall.intent import asks_self_impression, intent_of, is_continuity_return, is_topic_recall
    from recall.retriever import GraphRetriever, HybridRetriever
    from recall.scope import visible
    from recall.temporal import filter_valid, in_window, query_window
    from recall.score import select
    from recall.tree_query import LegacyTreeGap, TreeLookup, TreeQueryLimits, expand_tree
    from recall.source_query import query_recent

Conf = Callable[[str, Any], Any]


from .conflicts import conflicting_ids
from .profile import asks_personal_fact, requested_fields
from .selection import (
    _conf_bool, is_profile_recall, profile_filter, profile_subjects, recent_context, subject_of,
)
from .source_fallback import supplement
from .disclosure import disclose
from .context_recording import record_context


def query_block(
    cache: ArtifactCache,
    graph: Graph,
    artifacts: ArtifactStore,
    sources: SourceStore,
    umo: str,
    text: str,
    private: bool,
    conf: Conf,
    owner_umo: str,
    speaker: str = "",
    log: Callable[[str], None] = lambda _msg: None,
    *,
    hybrid_retriever: Retriever | None = None,
    tree: TreeLookup | None = None,
    tree_enabled: bool = False,
    privacy_policy: PrivacyPolicy | None = None,
) -> tuple[str, dict]:
    """Read candidates, rank, disclose and assemble context without memory writes / 读取候选、排序、披露并组装上下文，不写入记忆。"""
    policy = privacy_policy if privacy_policy is not None else DEFAULT_PRIVACY_POLICY
    lookup = sources.source_umo
    subject = subject_of(speaker, owner_umo)
    owner_id = str(owner_umo or "").split(":")[-1] if owner_umo else ""
    # Artifact headers store whatever the ingest layer resolved (in the loopback host that is
    # the full owner umo), so expose both forms to the disclosure comparison instead of
    # silently normalising one of them.
    speaker_id = str(speaker or "")
    present = tuple(x for x in {speaker_id, str(owner_umo or ""), owner_id} if x)
    # Opt-in: only a trusted owner 1:1 chat may quote the owner's own private memories
    # verbatim across sessions (see OWNER_PRIVATE_FULL_MIN).
    owner_private = (bool(private) and bool(owner_id) and umo == owner_umo
                     and speaker_id in (owner_id, owner_umo)
                     and _conf_bool(conf, "owner_private_full_enabled", False))
    scene = RecallScene(umo, speaker_id, str(owner_umo or ""), present,
                        owner_private=owner_private)
    impression_query = asks_self_impression(text)
    subjects = profile_subjects(speaker_id, str(owner_umo or ""))
    fields = requested_fields(text)
    profile_query = bool(fields) or is_profile_recall(text)
    matches_profile = profile_filter(text, speaker_id, str(owner_umo or ""))

    def accepts(art: Any) -> bool:
        if impression_query and art.header.family == "memory":
            return art.header.subject_id in subjects
        return matches_profile(art)

    pool = [
        art
        for art in visible(current_heads(cache.active(), artifacts), umo, owner_umo, lookup)
        if art.header.family != "relationship"
        and deliverable(art, text, private) and accepts(art)
    ]
    pool = filter_valid(pool)
    # Relative schedules describe the event. Filter recording dates against
    # the period from which that relative expression was spoken.
    window = query_window(text)
    for field in fields:
        if field.startswith("schedule:下周"):
            window = query_window("本周")
        elif field.startswith(("schedule:明天", "schedule:明晚", "schedule:昨天")):
            window = query_window("今天")
    if window is not None:
        pool = [
            art for art in pool
            if art.header.family != "memory" or in_window(art, window)
        ]
    original_pool = pool
    blocked = conflicting_ids(pool, fields, sources, umo, subjects) if profile_query else set()
    if blocked:
        pool = [art for art in pool if art.header.id not in blocked]
    pinned_arts = rank_pins(pool, subject, impressions_enabled=impression_query)
    source_enabled = _conf_bool(conf, "source_recall_enabled", True)
    if not pool and not pinned_arts and not source_enabled:
        return "", {
            "mode": "none",
            "picked": 0,
            "pinned": 0,
            "chars": 0,
            "picked_ids": (),
            "pinned_ids": (),
            "disclosure": {},
            "fallback": "",
            "candidates": 0,
            "gate": {"evaluated": False, "passed": 0, "rejected": 0, "threshold": 0.0},
        }

    designated = [a for a in pool if a.header.family == "designated"]
    pool = [a for a in pool if a.header.family != "designated"]

    mode = intent_of(text)
    picked: list = []
    candidates: list = []
    gate_info = {"evaluated": False, "passed": 0, "rejected": 0, "threshold": 0.0}
    if mode != "none" and pool:
        lexical_weight = 2.0
        if bool(conf("bm25_enabled", True)):
            retriever = hybrid_retriever or HybridRetriever(graph, cache)
            lexical_weight = float(conf("bm25_weight", 1.0))
        else:
            retriever = GraphRetriever(graph, cache)
        candidates = retriever.retrieve(text, pool)
        weighted = []
        for candidate in candidates:
            try:
                prior = policy.scope_prior(candidate.artifact)
                weighted.append(type(candidate)(
                    candidate.artifact, candidate.activation * prior,
                    candidate.lexical * prior,
                ))
            except Exception:  # noqa: BLE001 - A failed privacy decision withholds the candidate.
                continue
        candidates = weighted
        loose = mode == "loose"
        picked = select(
            candidates,
            text,
            0.0,
            k=int(conf("recall_k", 8)) + (2 if loose else 0),
            explore=float(conf("explore_rate", 0.1)),
            gate=True,
            min_ev_abs=float(conf("recall_min_ev_abs", 0.5)),
            min_ev_rel=0.2 if loose else float(conf("recall_min_ev_rel", 0.3)),
            lexical_weight=lexical_weight,
            diagnostics=gate_info,
        )

    # Preserve explicit recent-context fallback and optional spontaneous recall.
    # 保留明确近期上下文回退及可选偶然浮现。
    # A pinned self-description can match “我叫” without answering the user's name.
    # 人格仍会单独披露，不能让它挡住当前说话人的姓名回退。
    persona_only = (private and fields == {"name"} and bool(picked) and asks_personal_fact(text)
                    and all(a.header.family == "persona" and a in pinned_arts for a in picked))
    fallback = ""
    if not picked or persona_only:
        fallback_subject = owner_id if subject == "owner" else subject
        if profile_query:
            if recent := recent_context(pool, fallback_subject, profile=True):
                picked = recent
                fallback = "recent_profile"
        elif is_topic_recall(text):
            picked = recent_context(pool, fallback_subject)
            fallback = "recent_topic" if picked else ""

    # Let continuity decide whether a private return has a pending topic.
    # 私聊回访由续聊逻辑核对计划，避免另起一个随机话题。
    if not picked and not (private and is_continuity_return(text.strip())) and should_drift(text, seed=text):
        one = drift_best(pool, seed=text)
        if one is not None:
            picked = [one]
            log(f"主动想起：{one.header.id}")

    overrides: dict[str, str] = {}
    disclosure_info: dict[str, str] = {}

    def apply_disclosure(arts: list, relevance: float) -> list:
        """Apply the shared disclosure rules and collect text overrides.

        应用共用披露规则并收集文本替换。
        """
        return disclose(arts, relevance, scene=scene, sources=sources, umo=umo, owner_umo=owner_umo,
                        overrides=overrides, disclosure_info=disclosure_info, privacy_policy=policy)

    def reconcile_extra(extra: list) -> set[str]:
        """Account for eligible Source-linked rows missing from the cache before truncation."""
        known = {art.header.id for art in original_pool}
        unseen = [art for art in extra if art.header.id not in known]
        if unseen:
            blocked.update(conflicting_ids(original_pool + unseen, fields, sources, umo, subjects))
        return blocked

    source_info = supplement(
        picked, mode=mode, text=text, sources=sources, artifacts=artifacts, conf=conf,
        umo=umo, owner_umo=owner_umo, speaker=speaker, private=private,
        lookup=lookup, window=window, log=log,
        accepts=accepts, reconcile=reconcile_extra if profile_query else None,
    ) if source_enabled else None

    if blocked:
        pool = [art for art in pool if art.header.id not in blocked]
        picked = [art for art in picked if art.header.id not in blocked]
    tree_info = None
    if tree_enabled and tree is not None and picked:
        original = list(picked)
        try:
            # Structural additions are drawn only from the eligible pool.
            # 结构补充仅从已通过召回资格检查的候选池读取。
            limit = max(0, int(conf("recall_k", 8)))
            capacity = max(0, limit - len(original))
            result = expand_tree(original, pool, tree, artifacts, sources,
                                 TreeQueryLimits(total=min(8, capacity)), text=text,
                                 signals={c.artifact.header.id: (c.activation, c.lexical)
                                          for c in candidates})
            by_id = {art.header.id: art for art in pool}
            picked = original[:limit] + [by_id[node_id] for node_id in result.ids
                                          if node_id in by_id][:capacity]
            tree_info = result.info()
            tree_info["status"] = "ok"
        except LegacyTreeGap:
            picked = original
            tree_info = {"status": "fallback", "expanded": 0,
                         "rejected": {"legacy_parent_only": 1}}
        except Exception:  # noqa: BLE001 - Optional tree failure falls back to flat recall.
            picked = original
            tree_info = {"status": "fallback", "expanded": 0, "rejected": {"tree_error": 1}}

    safe_pinned = apply_disclosure(pinned_arts, 1.0)
    safe_designated = apply_disclosure(designated, 1.0)
    safe_picked = apply_disclosure(
        picked, 1.0 if mode != "none" else 0.5
    )
    picked = safe_picked

    budget = int(conf("budget_chars", 600))
    notes = {}
    for art in safe_pinned + picked:
        try:
            if str(art.payload.get("level") or "") == "impression":
                note = trajectory(cache, art)
                if note:
                    notes[art.header.id] = note
        except Exception:  # noqa: BLE001 - Optional trajectory / 可选变化说明。
            continue
    block, final_ids, dropped_ids = assemble_text_meta(
        safe_pinned + safe_designated + picked,
        budget=int(budget * (1.4 if mode == "loose" else 1.0)),
        text=text,
        is_private=private,
        notes=notes,
        overrides=overrides,
    )
    info = {
        "designated_revisions": tuple((art.header.id, art.header.revision) for art in safe_designated + picked
                                      if art.header.family == "designated" and art.header.id in final_ids),
        "designated_ids": tuple(art.header.id for art in safe_designated + picked
                                if art.header.family == "designated" and art.header.id in final_ids),
        "mode": mode,
        "picked": len(picked),
        "pinned": len(safe_pinned),
        "chars": len(block),
        "drift": bool(picked) and not designated,
        "picked_ids": tuple(a.header.id for a in picked),
        "final_ids": final_ids,
        "dropped_ids": dropped_ids,
        "disclosure": disclosure_info,
        "pinned_ids": tuple(a.header.id for a in safe_pinned),
        "fallback": fallback,
        "candidates": len(candidates),
        "gate": gate_info,
    }
    if tree_info is not None:
        info["tree"] = tree_info
    if source_info is not None:
        info["source_recall"] = source_info
    return block, info


def build_block(
    cache: ArtifactCache, graph: Graph, artifacts: ArtifactStore, sources: SourceStore,
    umo: str, text: str, private: bool, conf: Conf, owner_umo: str, speaker: str = "",
    log: Callable[[str], None] = lambda _msg: None, *, dry_run: bool = False,
    hybrid_retriever: Retriever | None = None,
    privacy_policy: PrivacyPolicy | None = None,
) -> tuple[str, dict]:
    """Keep legacy query-plus-injection semantics; dry_run skips recording.

    保留旧查询加注入记录语义，dry_run 跳过记录；成功返回值及原参数保持兼容。
    """
    block, info = query_block(cache, graph, artifacts, sources, umo, text, private, conf,
                              owner_umo, speaker, log, hybrid_retriever=hybrid_retriever,
                              privacy_policy=privacy_policy)
    if not dry_run:
        record_context(artifacts, cache, block, info)
    return block, info
