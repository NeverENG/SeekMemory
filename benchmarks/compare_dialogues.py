"""Run matched local model comparisons, or summarize their saved per-suite reports."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import subprocess
import sys

from .dialogue_model import LocalChat
from .run import ROOT

SUITES = {
    "model": ("dialogue_quality", 20, []),
    "holdout": ("dialogue_quality", 10, ["--holdout"]),
    "transfer": ("dialogue_quality", 18, ["--transfer"]),
    "blind": ("dialogue_quality", 20, ["--blind"]),
    "companion": ("companion_quality", 32, []),
    "expansion": ("companion_transfer", 72, []),
    "general": ("companion_transfer", 36, ["--holdout"]),
    "sessions": ("dialogue_sessions", 32, []),
}


def compare(directory: Path) -> dict:
    """Require aligned IDs, evaluators, model settings and a single tree per side."""
    suites = {}
    totals = {key: 0 for key in ("total", "before", "after", "gained", "lost", "errors")}
    trees = {}
    settings = {}
    for key, (_, count, _) in SUITES.items():
        reports = []
        for side in ("before", "after"):
            data = json.loads((directory / f"{key}-{side}.json").read_text(encoding="utf-8"))
            digest = data["production_sha256"]
            if not digest or trees.setdefault(side, digest) != digest:
                raise ValueError("mixed production trees")
            for name in ("model", "temperature", "max_tokens"):
                if data[name] is None or settings.setdefault(name, data[name]) != data[name]:
                    raise ValueError("mixed model settings or a dry run")
            rows = data["rows"]
            if (data["total"] != count or len(rows) != count or len({r["id"] for r in rows}) != count
                    or any(type(r["model_passed"]) is not bool or type(r["model_error"]) is not bool
                           or type(r["program_passed"]) is not bool
                           or (r["model_passed"] and r["model_error"]) for r in rows)
                    or data["model_passed"] != sum(r["model_passed"] for r in rows)
                    or data["model_errors"] != sum(r["model_error"] for r in rows)
                    or data["program_passed"] != sum(r["program_passed"] for r in rows)):
                raise ValueError("incomplete dialogue report")
            reports.append(data)
        old, new = reports
        if (any(not old[k] or old[k] != new[k] for k in ("corpus_sha256", "evaluator_sha256"))
                or [r["id"] for r in old["rows"]] != [r["id"] for r in new["rows"]]):
            raise ValueError("unmatched suites")
        pairs = [(a["model_passed"], b["model_passed"]) for a, b in zip(old["rows"], new["rows"])]
        suites[key] = {
            "total": count, "before": old["model_passed"], "after": new["model_passed"],
            "gained": pairs.count((False, True)), "lost": pairs.count((True, False)),
            "errors": old["model_errors"] + new["model_errors"],
            "program_before": old["program_passed"], "program_after": new["program_passed"],
        }
        for metric in totals:
            totals[metric] += suites[key][metric]
    return {"settings": settings, "production_sha256": trees, "totals": totals, "suites": suites}


def run(directory: Path, client: LocalChat, before: Path, after: Path) -> None:
    directory.mkdir(parents=True, exist_ok=False)
    for side, repo in (("before", before), ("after", after)):
        for key, (module, _, flags) in SUITES.items():
            process = subprocess.run(
                [sys.executable, "-m", "benchmarks." + module, "--repo", str(repo.resolve()),
                 "--base-url", client.base_url, "--model", client.model, *flags],
                cwd=ROOT, capture_output=True, timeout=1800)
            if process.returncode not in (0, 1) or not process.stdout:
                raise RuntimeError("dialogue evaluation failed")
            report = json.loads(process.stdout)
            if process.returncode and not report["model_errors"]:
                raise RuntimeError("unexpected evaluation failure")
            (directory / f"{key}-{side}.json").write_bytes(process.stdout)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", type=Path)
    parser.add_argument("--candidate", type=Path, default=ROOT)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--local", nargs=2, action="append", metavar=("MODEL", "LOOPBACK_URL"))
    parser.add_argument("--read", nargs="+", type=Path)
    args = parser.parse_args()
    if args.read:
        if args.local or args.baseline or args.output:
            parser.error("--read is offline and cannot start an evaluation")
        directories = args.read
    else:
        if not args.local or not args.output or not args.baseline:
            parser.error("supply --baseline, --output and one or more --local pairs")
        clients = [LocalChat(url, "", name) for name, url in args.local]
        if len({c.model for c in clients}) != len(clients):
            parser.error("select distinct model names")
        args.output.mkdir(parents=True, exist_ok=False)
        directories = []
        for i, client in enumerate(clients):
            folder = args.output / f"model-{i + 1}"
            run(folder, client, args.baseline, args.candidate)
            directories.append(folder)
    results = [compare(folder) for folder in directories]
    print(json.dumps(results, indent=2))
    return int(any(summary["totals"]["errors"] for summary in results))


if __name__ == "__main__":
    sys.exit(main())
