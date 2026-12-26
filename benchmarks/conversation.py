"""Run one production checkout per process: python -m benchmarks.conversation --repo .

Synthetic fixtures, SQLite and runtime. No real host, model or physical delivery.
使用合成样本、SQLite 与运行时。只检验语气指令和主动派发，不测生成质量或真实送达。
"""
from __future__ import annotations

import argparse
import asyncio
from dataclasses import asdict
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys

from . import conversation_expression as expression, conversation_followup as followup
from .run import ROOT, production_digest, revision

NOW = datetime(2026, 10, 30, 12, tzinfo=timezone.utc)


def main() -> None:
    """Report coverage separately from behavior when evaluating pre-feature versions."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=ROOT)
    repo = parser.parse_args().repo.resolve()
    sys.path.insert(0, str(repo))
    report = {"revision": revision(repo), "production_sha256": production_digest(repo),
              "topic_adapter_sha256": hashlib.sha256((repo / "adapters/astrbot/topics.py").read_bytes()).hexdigest(),
              "as_of": NOW.isoformat()}
    for name, suite in (("expression", expression), ("followup", followup)):
        cases = json.dumps([asdict(c) for c in suite.CASES], sort_keys=True)
        rows = asyncio.run(suite.evaluate(NOW))
        report[name] = {"total": len(rows), "passed": sum(r["passed"] for r in rows),
                        "corpus_sha256": hashlib.sha256(cases.encode()).hexdigest(), "rows": rows}
    for name, module in tuple(sys.modules.items()):
        if name.split(".")[0] in {"core", "app", "store", "services", "adapters", "perceive", "maintain", "recall"}:
            if getattr(module, "__file__", None) and not Path(module.__file__).resolve().is_relative_to(repo):
                raise RuntimeError("mixed target modules")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
