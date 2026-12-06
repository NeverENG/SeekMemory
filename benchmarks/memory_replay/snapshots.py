"""Read an exact-time checkpoint without generating or scoring an official run.

读取指定时刻的检查点，只做排查，不生成记忆或给出正式成绩。
"""
from __future__ import annotations

import json
from pathlib import Path

from .clock import Clock
from .corpus import TimedProbe
from .production import Production
from .scoring import grade


def _identity(issue: TimedProbe, fixtures: str) -> dict:
    return {"schema": 1, "probe": issue.key, "at": issue.at.isoformat(), "fixture_sha256": fixtures}


def save_snapshot(production: Production, path: Path, issue: TimedProbe, fixtures: str,
                  revision: str, evaluator: str) -> None:
    """Bind a saved database to its actual frozen question and time / 将保存的数据库绑定到实际的冻结试题和时点。"""
    metadata = {**_identity(issue, fixtures), "revision": revision, "evaluator_sha256": evaluator}
    production.snapshot(path)
    path.with_suffix(".json").write_text(json.dumps(metadata, sort_keys=True) + "\n", encoding="utf-8")


def check_snapshot(path: Path, issue: TimedProbe, fixtures: str) -> dict:
    """Evaluate one copy of the checkpoint, without modifying the saved database.

    用检查点副本检查单道题，不修改已保存的数据库。
    """
    metadata = json.loads(path.with_suffix(".json").read_text(encoding="utf-8"))
    if any(metadata.get(k) != value for k, value in _identity(issue, fixtures).items()):
        raise ValueError("snapshot does not match the question, time and fixture fingerprint")
    clock = Clock(issue.at)
    with clock.freeze():
        production = Production(Path(":memory:"), clock, None, snapshot=path)
        try:
            seen = production.observe(issue, issue.probe.text)
            result = grade(issue, arm="production", delivered=seen.delivered, context=seen.text,
                           picked=seen.picked, stored=seen.stored)
            return {"status": "diagnostic_only", "snapshot": metadata, "result": result,
                    "pool": production.pool(issue, issue.probe.text)}
        finally:
            production.close()
