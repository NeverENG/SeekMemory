"""Run the known corpus explicitly; live access is opt-in / 运行冻结语料；需明确选择才访问真实模型。"""
from __future__ import annotations

import argparse
import asyncio
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
import hashlib
import json
from pathlib import Path
import platform
from subprocess import CalledProcessError, check_output, DEVNULL

from ..run import production_digest
from uuid import uuid4

from .checkpoint import load_checkpoint
from .compare import compare
from .corpus import lookup_probe
from .model import DeepSeek
from .snapshots import check_snapshot
from .replay import play
from .report import write
from .source_replay import play_source
from .spec import PROFILES, PUBLIC, digest, load_cases

ROOT = Path(__file__).resolve().parents[2]


def _code() -> tuple[str, str]:
    directory = Path(__file__).resolve().parent
    fingerprint = hashlib.sha256()
    for path in sorted(directory.glob("*.py")):
        fingerprint.update(path.name.encode())
        fingerprint.update(path.read_bytes().replace(b"\r\n", b"\n"))
    try:
        revision = check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, stderr=DEVNULL, text=True).strip()
    except (OSError, CalledProcessError):
        revision = "unavailable"
    return revision, fingerprint.hexdigest()


def main(argv: list[str] | None = None) -> int:
    """Validate or run and write a new local result directory / 校验或运行评测，写入新的本地结果目录。"""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", choices=PROFILES, default="trial")
    parser.add_argument("--holdout", type=Path)
    parser.add_argument("--output-dir", type=Path)
    parser.add_argument("--vector-cache", type=Path, help="Reuse or resume a local document embedding cache")
    parser.add_argument("--snapshot", action="append", default=[], metavar="CASE/PROBE")
    parser.add_argument("--max-model-calls", type=int)
    parser.add_argument("--min-balance-cny", help="Optional available-account reserve checked at each checkpoint")
    parser.add_argument("--resume-from", type=Path, metavar="RUN_DIRECTORY")
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--live", action="store_true")
    modes.add_argument("--source-only", action="store_true", help="Run only the local raw dialogue baseline")
    modes.add_argument("--vector", action="store_true", help="Compare BM25 with local Qwen embeddings on the same raw dialogue")
    modes.add_argument("--validate", action="store_true")
    modes.add_argument("--compare", nargs=2, metavar=("BASELINE_JSON", "CANDIDATE_JSON"))
    modes.add_argument("--check-snapshot", nargs=2, metavar=("DATABASE", "CASE/PROBE"))
    args = parser.parse_args(argv)
    if args.vector_cache is not None and not args.vector:
        parser.error("--vector-cache requires --vector")
    if (args.source_only or args.vector) and (args.snapshot or args.max_model_calls is not None or args.min_balance_cny is not None):
        parser.error("--source-only and --vector do not accept model limits, a balance reserve or snapshots")
    if args.compare:
        try:
            result = compare(*(json.loads(Path(path).read_text(encoding="utf-8")) for path in args.compare))
        except (OSError, ValueError, KeyError, TypeError) as exc:
            parser.error(str(exc))
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return int(bool(result["candidate_privacy"]))
    if args.resume_from and not args.live:
        parser.error("--resume-from requires --live")
    try:
        cases = load_cases(args.profile, holdout=args.holdout, public=PUBLIC)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        parser.error(str(exc))
    profile = PROFILES[args.profile]
    if args.validate:
        print(json.dumps({"profile": args.profile, "cases": len(cases), "probes": sum(len(case.probes) for case in cases),
                          "fixture_sha256": digest(cases)}))
        return 0
    if args.check_snapshot:
        path, identity = args.check_snapshot
        issue = lookup_probe(cases, identity)
        if issue is None:
            parser.error("unknown snapshot probe")
        try:
            row = check_snapshot(Path(path), issue, digest(cases))
        except (OSError, ValueError) as exc:
            parser.error(str(exc))
        print(json.dumps(row, ensure_ascii=False))
        return 0
    if args.max_model_calls is not None and args.max_model_calls < 1:
        parser.error("--max-model-calls must be positive")
    try:
        reserve = Decimal(args.min_balance_cny) if args.min_balance_cny is not None else None
        if reserve is not None and (not reserve.is_finite() or reserve < 0):
            raise ValueError
    except (InvalidOperation, ValueError):
        parser.error("--min-balance-cny must be a finite nonnegative amount")
    resume = None
    if args.resume_from:
        try:
            resume = load_checkpoint(args.resume_from)
        except (OSError, ValueError, KeyError) as exc:
            parser.error(str(exc))
        if not args.snapshot:
            args.snapshot = resume.report["requested_snapshots"]
    keys = {f"{case.key}/{q.key}" for case in cases for q in case.probes}
    if set(args.snapshot) - keys:
        parser.error("unknown snapshot point")
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid4().hex[:8]
    output = args.output_dir or ROOT / ".tmp" / "benchmarks" / "memory-replay" / stamp
    output.mkdir(parents=True, exist_ok=False)
    revision, evaluator = _code()

    def progress(record: dict) -> None:
        print(json.dumps({"progress": record}), flush=True)

    if args.vector:
        try:
            from .vector_replay import play_vector
        except ModuleNotFoundError as exc:
            if exc.name != "numpy":
                raise
            parser.error("--vector requires NumPy: python -m pip install -r benchmarks/requirements-vector.txt")
        cache = args.vector_cache or output / "vectors"
        progress({"stage": "preparing", "output": str(output), "vector_cache": str(cache)})
        try:
            report = play_vector(cases, profile, args.profile, cache=cache,
                                 revision=revision, evaluator=evaluator, progress=progress)
        except (OSError, ValueError, KeyError, TypeError) as exc:
            parser.error(f"Vector replay failed: {type(exc).__name__}: {exc}")
        write(output, report)
        score = report["score"]
        print(json.dumps({"status": report["status"], "output": str(output), "applicable": score["applicable"],
                          "counts": score["counts"]["all"], "context_errors": score["context_errors"],
                          "privacy_failures": len(score["privacy_violations"])}))
        return int(bool(score["privacy_violations"]))
    if args.source_only:
        report = play_source(cases, profile, args.profile, revision=revision, evaluator=evaluator)
        write(output, report)
        score = report["score"]
        print(json.dumps({"status": report["status"], "reason": report["reason"], "output": str(output),
                          "rate": score["source_rate"], "context_errors": score["context_errors"],
                          "privacy_failures": len(score["privacy_violations"])}))
        return 2 if report["status"] != "complete" else int(not score["privacy_passed"])
    production = production_digest(ROOT)
    model = DeepSeek(args.max_model_calls or profile.default_call_limit, reserve)

    report = asyncio.run(play(cases, profile, args.profile, output=output, model=model, revision=revision,
                              evaluator=evaluator, live=True, snapshot=frozenset(args.snapshot), progress=progress,
                              provenance={"production_sha256": production, "python": platform.python_version()},
                              checkpoint_every=1 if args.profile == "trial" else 5, resume=resume))
    write(output, report)
    print(json.dumps({"status": report["status"], "reason": report["reason"], "output": str(output),
                      "rate": report["score"]["production_rate"], "formal_rate": report["score"]["formal_rate"], "privacy_failures": len(report["score"]["privacy_violations"])}), flush=True)
    if report["status"] != "complete":
        return 2
    return int(bool(report["score"]["privacy_violations"]))


if __name__ == "__main__":
    raise SystemExit(main())
