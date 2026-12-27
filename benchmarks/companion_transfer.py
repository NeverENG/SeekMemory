"""Run the frozen companion expansion through the same plugin as the original 32 cases."""
from __future__ import annotations

import argparse
import asyncio
from contextlib import AsyncExitStack
from dataclasses import asdict
import hashlib
import inspect
import json
import os
from pathlib import Path
import sys

from . import companion_quality as companion
from . import dialogue_quality as dialogue
from .companion_transfer_cases import HOLDOUT, MAIN
from .dialogue_model import LocalChat
from .run import ROOT, production_digest, revision


def score(case: companion.Case, prompt: str, answer: str | None, error: bool) -> dict:
    row = companion.score(case, prompt, answer, error)
    if case.group == "task" and answer is not None:
        # Same exact numeric-response requirement, with a different gold value per task.
        if not case.topic.isascii() or not case.topic.isdigit():
            raise ValueError("expected an ASCII integer")
        row["model_passed"] = not error and answer.strip() == case.topic
    return row


async def evaluate(case: companion.Case, fixture, model: LocalChat | None) -> dict:
    if case.group != "task":
        return await companion.evaluate(case, fixture, model)
    async with AsyncExitStack() as stack:
        host = fixture.fixture.FollowupTest()
        host.addCleanup = stack.callback
        host.addAsyncCleanup = stack.push_async_callback
        await host.asyncSetUp()
        host.plugin.cfg["proactive_enabled"] = False
        if case.relation:
            companion.seed_relationship(host, fixture, case.relation)
        event, request = await dialogue.inject(host, fixture, case.first)
        error = model is not None and not await dialogue.reply(host, model, event, request)
        if case.middle:
            host.now += 60
            await host.accept(case.middle)
        host.now += case.hours * 3600
        event, request = await dialogue.inject(host, fixture, case.last, case.public)
        answer = await dialogue.reply(host, model, event, request) if model else None
        return score(case, request.system_prompt, answer, error or answer == "")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=ROOT)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--holdout", action="store_true")
    parser.add_argument("--model", default=os.getenv("SEEKMEMORY_EVAL_MODEL", ""))
    parser.add_argument("--base-url", default=os.getenv("SEEKMEMORY_EVAL_BASE_URL", ""))
    args = parser.parse_args()
    repo = args.repo.resolve()
    model = None
    if not args.dry_run:
        try:
            model = LocalChat(args.base_url, os.getenv("SEEKMEMORY_EVAL_API_KEY", ""), args.model)
        except ValueError:
            parser.error("Set a loopback HTTP endpoint and model name or use --dry-run")
    sys.path.insert(0, str(repo / "tests"))
    import test_dialogue_correction_integration as fixture
    if not Path(inspect.getfile(fixture.fixture.AstrBotPlugin.start)).resolve().is_relative_to(repo):
        raise RuntimeError("mixed host revisions")
    cases = HOLDOUT if args.holdout else MAIN
    rows = [asyncio.run(evaluate(case, fixture, model)) for case in cases]
    corpus = json.dumps([asdict(c) for c in cases], sort_keys=True)
    evaluator = b"".join(Path(path).read_bytes() for path in
                         (__file__, companion.__file__, dialogue.__file__, inspect.getfile(LocalChat)))
    errors = sum(row["model_error"] for row in rows)
    print(json.dumps({
        "revision": revision(repo), "production_sha256": production_digest(repo),
        "corpus_sha256": hashlib.sha256(corpus.encode()).hexdigest(),
        "evaluator_sha256": hashlib.sha256(evaluator).hexdigest(),
        "model": args.model if model else None, "temperature": 0, "max_tokens": dialogue.MAX_TOKENS,
        "total": len(rows), "program_passed": sum(row["program_passed"] for row in rows),
        "model_passed": sum(row["model_passed"] for row in rows) if model else None,
        "model_errors": errors, "rows": rows,
    }, indent=2))
    return int(bool(errors))


if __name__ == "__main__":
    sys.exit(main())
