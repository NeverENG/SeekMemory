"""Play one chronological history through independent read and write boundaries.

将同一段时间线重放到各自独立的读写边界。
"""
from __future__ import annotations

from dataclasses import asdict
import datetime as dt
import hashlib
import json
from shutil import copy2
from pathlib import Path
from typing import Callable

from recall.intent import intent_of

from .checkpoint import Checkpoint, save_checkpoint
from .clock import Clock
from .corpus import AFTER_AT, BEFORE_AT, DREAM_AT, OWNER, START, TimedProbe, timeline
from .model import RunInterrupted
from .production import Production, configuration
from .report import summarize
from .scoring import grade
from .snapshots import save_snapshot
from .source_index import SourceIndex
from .spec import Case, Profile, SCENES, digest


def _probe(issue: TimedProbe, index: SourceIndex, production: Production, *, variant: str = "") -> dict:
    q = issue.probe
    text = q.text if not variant else q.diagnostic_text
    if variant == "with-prior-context":
        text = f"{q.prefix}\n{text}"
    session, _, _ = SCENES[q.scene]
    k = production.conf("recall_k", 8)
    loose = intent_of(text) == "loose"
    budget = int(production.conf("budget_chars", 600) * (1.4 if loose else 1.0))
    seen = production.observe(issue, text)
    b = grade(issue, arm="production", delivered=seen.delivered, context=seen.text,
              picked=seen.picked, stored=seen.stored)
    b.update(context_chars=len(seen.text), picked=len(seen.picked), delivered=len(seen.delivered),
             candidates=seen.info.get("candidates", 0),
             top_k=grade(issue, arm="production", delivered=seen.ranked[:k], context="")["hit_groups"])
    out = {"production": b}
    for arm in ("source", "recent"):
        raw = index.query(text, session, k + (2 if loose else 0), budget, recent=arm == "recent")
        scored = grade(issue, arm=arm, delivered=raw.delivered, context=raw.context, picked=raw.picked)
        scored.update(context_chars=len(raw.context), picked=len(raw.picked), delivered=len(raw.delivered),
                      eligible_sources=raw.eligible,
                      top_k=grade(issue, arm=arm, delivered=raw.picked[:k], context="")["hit_groups"])
        out[arm] = scored
    return {"id": issue.key + (f"/{variant}" if variant else ""), "theme": issue.case.theme,
            "difficulty": q.difficulty, "kind": q.kind, "phase": q.phase, "date": issue.at.isoformat(),
            "audience": q.scene, "context_variant": bool(q.prefix), "diagnostic": bool(variant),
            "variant": variant,
            "char_budget": budget, "pool": production.pool(issue, text), "results": out}


async def play(cases: tuple[Case, ...], profile: Profile, name: str, *, output: Path, model,
               revision: str, evaluator: str, live: bool, snapshot: frozenset[str] = frozenset(),
               progress: Callable[[dict], None] | None = None, checkpoint_every: int = 0,
               resume: Checkpoint | None = None, provenance: dict | None = None) -> dict:
    """Measure actual delivered memory after each checkpoint without calling a reply model.

    不调用回复模型，测量检查点上真正送入上下文的记忆。
    """
    clock = Clock(START)
    index = SourceIndex({value[0] for value in SCENES.values()})
    report = {"schema": 1, "profile": name, "profile_spec": asdict(profile), "revision": revision,
              "evaluator_sha256": evaluator, "fixture_sha256": digest(cases), "calendar": "UTC+08:00",
              "provenance": provenance or {},
              "config": configuration(), "probes": [], "nights": [], "messages": 0,
              "owner_messages": 0, "qualified_pool": 0, "reason": "", "status": "complete",
              "captured_snapshots": [], "requested_snapshots": sorted(snapshot), "completed_days": 0}
    fingerprint = hashlib.sha256()
    pending_snapshots = set(snapshot)
    interrupted = ""
    production = None

    def admit(source, *, restoring: bool = False) -> None:
        if not restoring:
            production.capture(source)
        index.add(source)
        fingerprint.update(json.dumps(asdict(source), ensure_ascii=False, sort_keys=True).encode("utf-8"))
        fingerprint.update(b"\n")
        report["messages"] += 1
        report["owner_messages"] += source.session_id == OWNER

    def ask(questions: tuple[TimedProbe, ...]) -> None:
        for issue in questions:
            clock.set(issue.at)
            if issue.key in pending_snapshots:
                save_snapshot(production, output / f"snapshot-{issue.key.replace('/', '__')}.db",
                              issue, report["fixture_sha256"], revision, evaluator)
                pending_snapshots.remove(issue.key)
                report["captured_snapshots"].append(issue.key)
            row = _probe(issue, index, production)
            report["probes"].append(row)
            if issue.probe.scene == "owner":
                report["qualified_pool"] = max(report["qualified_pool"], row["pool"]["fully_disclosable_memories"])
            if issue.probe.prefix:
                for variant in ("without-prior-context", "with-prior-context"):
                    report["probes"].append(_probe(issue, index, production, variant=variant))

    try:
        model.check()
        with clock.freeze():
            days = enumerate(timeline(cases, profile), 1)
            if resume is not None:
                verify = ("schema", "profile", "profile_spec", "revision", "evaluator_sha256",
                          "fixture_sha256", "config", "requested_snapshots", "provenance")
                prior = resume.report
                model_fields = {"model", "model_version", "temperature", "thinking", "extraction_max_tokens"}
                current_model = model.stats()
                if (not 0 < resume.days <= profile.days or any(prior.get(key) != report[key] for key in verify)
                        or any(prior["model"].get(k) != current_model.get(k) for k in model_fields)):
                    raise RunInterrupted("checkpoint_settings_mismatch")
                for _ in range(resume.days):
                    _, day = next(days)
                    for source in day.sources:
                        admit(source, restoring=True)
                if (resume.corpus_sha256 != fingerprint.hexdigest()
                        or prior["messages"] != report["messages"] or prior["owner_messages"] != report["owner_messages"]):
                    raise RunInterrupted("checkpoint_corpus_mismatch")
                report.update(prior)
                pending_snapshots.difference_update(prior["captured_snapshots"])
                for key in prior["captured_snapshots"]:
                    if key not in snapshot:
                        raise RunInterrupted("checkpoint_snapshot_mismatch")
                    stem = f"snapshot-{key.replace('/', '__')}"
                    for suffix in (".db", ".json"):
                        source_path = resume.database.parent / (stem + suffix)
                        copy2(source_path, output / source_path.name)
                model.restore_usage(prior["model"])
                clock.set(dt.datetime.combine(day.date, BEFORE_AT))
            production = Production(output / "memory.db", clock, model,
                                    snapshot=resume.database if resume else None)
            if resume is not None and production.db.metrics.capacity_usage(now=clock.now.isoformat())["source_rows"] != report["messages"]:
                raise RunInterrupted("checkpoint_database_mismatch")
            for day_number, day in days:
                credit = getattr(model, "check_credit", None)
                first_day = resume.days + 1 if resume is not None else 1
                if credit is not None and (day_number == first_day or (
                        checkpoint_every and (day_number - 1) % checkpoint_every == 0)):
                    await credit()
                clock.set(dt.datetime.combine(day.date, DREAM_AT))
                night = await production.night()
                report["nights"].append(night)
                clock.set(dt.datetime.combine(day.date, AFTER_AT))
                ask(day.after)
                for source in day.sources:
                    clock.set(dt.datetime.fromisoformat(source.at))
                    admit(source)
                clock.set(dt.datetime.combine(day.date, BEFORE_AT))
                ask(day.before)
                report["completed_days"] = day_number
                if checkpoint_every and (day_number % checkpoint_every == 0 or day_number == profile.days):
                    save_checkpoint(output, production.snapshot, day_number, report, fingerprint.hexdigest(), model.stats())
                if progress is not None:
                    progress({"day": day.date.isoformat(), "messages": report["messages"], "probes": len(report["probes"]),
                              "model_calls": model.stats()["calls"], "active_memories": len(production.cache.active()),
                              "pool_at_probe": report["qualified_pool"], "pending": len(production.buffer.items)})
            actual = production.db.metrics.capacity_usage(now=clock.now.isoformat())
            report["stored_source_rows"] = actual["source_rows"]
            report["active_memory_rows"] = actual["artifact_count"]
            if report["stored_source_rows"] != profile.messages or report["messages"] != profile.messages:
                raise RunInterrupted("message_count_mismatch")
            if pending_snapshots:
                raise RunInterrupted("requested_snapshot_missing")
            if name == "full" and report["owner_messages"] < 100_000:
                raise RunInterrupted("insufficient_owner_history")
            if report["qualified_pool"] < profile.minimum_pool:
                report.update(status="insufficient_pool", reason="visible_memory_pool_below_minimum")
    except (RunInterrupted, KeyboardInterrupt) as exc:
        interrupted = str(exc) or "interrupted"
    except Exception as exc:  # Isolate failed runs without logging arbitrary payloads / 隔离失败，不打印未经清理的正文。
        interrupted = f"replay_error:{type(exc).__name__}"
    finally:
        if production is not None:
            production.close()
    if interrupted:
        report.update(status="incomplete", reason=interrupted)
    report["model"] = model.stats()
    report["corpus_sha256"] = fingerprint.hexdigest()
    if not live and report["status"] == "complete":
        report["status"] = "offline_validation"
    report["score"] = summarize(report["probes"], complete=live and report["status"] == "complete",
                                expected=sum(len(case.probes) for case in cases), formal=name == "full")
    if report["status"] == "complete" and report["score"]["production_rate"] is None:
        report.update(status="incomplete", reason="missing_scored_probes")
    return report
