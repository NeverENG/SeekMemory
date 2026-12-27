"""Long-running goals and withdrawal checks over the real private-chat read path."""
from __future__ import annotations

import argparse
import asyncio
from dataclasses import asdict
import hashlib
import inspect
import json
from pathlib import Path
import sys

from . import life_progress
from .life_progress import Case, evaluate
from .run import ROOT, production_digest, revision

LABELS = ("当时想开始", "当时刚开始", "还在坚持")


def cases() -> list[Case]:
    result = []
    for i, topic in enumerate(("画画", "练琴", "读书", "学英语", "游泳", "跑步", "练字", "学车")):
        intent = f"我打算开始{topic}"
        started = f"我今天开始{topic}了"
        update = f"我已经坚持{topic}两天了"
        history = ("在车站买了花", "早安", "今天听了新歌") * 20

        def add(name: str, *lines: str, **options) -> None:
            result.append(Case(f"{name}_{i}", topic, lines, **options))

        add("intent", intent, stage=LABELS[0])
        add("started", started, stage=LABELS[1], monthly=False)
        add("through", intent, started, update, stage=LABELS[2])
        add("restart", started, update, *history, stage=LABELS[2], restart=True)
        add("aside", started, "咖啡和茶有什么区别", stage=LABELS[1])
        add("ongoing", started, f"我还在坚持{topic}", stage=LABELS[2])
        add("ambiguous", started, started)
        add("reverse", update, started)
        add("unanchored", update)
        add("stop", started, "这件事不许再说了", *history)
        add("closed", started, "以后请停止提这件事")
        add("boundary", started, "这事我不希望再谈了")
        add("quiet", started, "这件事不必再提")
        add("foreign", f"我朋友开始{topic}了")
        add("query", f"我应该开始{topic}吗")
        add("group", started, group=True)
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=ROOT)
    repo = parser.parse_args().repo.resolve()
    sys.path.insert(0, str(repo / "tests"))
    import test_dialogue_correction_integration as fixture
    if not Path(inspect.getfile(fixture.fixture.AstrBotPlugin.start)).resolve().is_relative_to(repo):
        raise RuntimeError("mixed host revisions")
    corpus = cases()
    digest = hashlib.sha256(json.dumps([asdict(c) for c in corpus], sort_keys=True).encode()).hexdigest()
    rows = [asyncio.run(evaluate(c, fixture, labels=LABELS)) for c in corpus]
    print(json.dumps({"revision": revision(repo), "production_sha256": production_digest(repo),
                      "corpus_sha256": digest, "evaluator_sha256": hashlib.sha256(Path(__file__).read_bytes() + Path(life_progress.__file__).read_bytes()).hexdigest(),
                      "total": len(rows), "passed": sum(r["passed"] for r in rows), "rows": rows}, indent=2))


if __name__ == "__main__":
    main()
