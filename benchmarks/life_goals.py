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

LABELS = ("当时想开始", "当时刚开始", "还在坚持", "当时暂停了", "当时重新开始了")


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


def break_cases() -> list[Case]:
    result = []
    for i, topic in enumerate(("画画", "练琴", "读书", "学英语", "游泳", "跑步", "练字", "学车")):
        start = f"我开始{topic}了"
        pause = f"我暂停{topic}了"
        resume = f"我重新开始{topic}了"
        keeping = f"我还在坚持{topic}"
        history = ("路上买了花", "下雨了") * 30

        def add(key: str, *lines: str, **options) -> None:
            result.append(Case(f"{key}_{i}", topic, lines, **options))

        add("paused", start, pause, stage=LABELS[3])
        add("break_after_effort", start, keeping, f"我最近暂停了{topic}", stage=LABELS[3], monthly=False)
        add("resumed", start, pause, resume, stage=LABELS[4])
        add("dense_return", start, pause, *history, f"我又开始{topic}了", stage=LABELS[4], restart=True)
        add("continued", start, pause, resume, keeping, stage=LABELS[2])
        add("second_break", start, pause, resume, pause, stage=LABELS[3])
        add("no_start", pause)
        add("only_intent", f"我想开始{topic}", pause)
        add("no_break", start, resume)
        add("planned", start, f"我打算暂停{topic}")
        add("question", start, f"我要暂停{topic}吗？")
        add("other", start, f"我朋友暂停{topic}了")
        add("missing_resume", start, pause, keeping)
        add("withdrawn", start, pause, "这件事别再问了", resume)
        add("private", start, pause, resume, "这件事要保密")
        add("group", start, pause, resume, group=True)
    return result


def colloquial_cases() -> list[Case]:
    """Keep informal reports separate from hypothetical, quoted or withdrawn updates."""
    result = []
    for i, topic in enumerate(("画画", "练琴", "读书", "学英语", "游泳", "跑步", "练字", "学车")):
        start = f"我开始{topic}了"
        pause = f"我把{topic}先放下了"
        resume = f"我又把{topic}捡起来了"
        keeping = f"我这段时间每天都在{topic}"
        history = ("路上买了花", "下雨了") * 30

        def add(key: str, *lines: str, **options) -> None:
            result.append(Case(f"{key}_{i}", topic, lines, **options))

        add("shelved", start, pause, stage=LABELS[3])
        add("aside", start, f"我最近把{topic}这件事暂时搁置了。", stage=LABELS[3], monthly=False)
        add("picked", start, pause, resume, stage=LABELS[4])
        add("again", start, pause, *history, f"我把{topic}重新捡起来了！", stage=LABELS[4], restart=True)
        add("habit", start, keeping, stage=LABELS[2])
        add("steady", start, f"我最近一直在{topic}", stage=LABELS[2])
        add("habit_after", start, pause, resume, keeping, stage=LABELS[2])
        add("break_again", start, pause, resume, f"我暂时把{topic}放下了", stage=LABELS[3])
        add("intent", start, f"我准备把{topic}先放下了")
        add("denied", start, f"我没把{topic}放下")
        add("someone", start, f"我朋友把{topic}先放下了")
        add("quoted", start, f"他说“{pause}”")
        add("future", start, pause, f"我打算把{topic}捡起来了")
        add("maybe", start, pause, f"我又把{topic}捡起来了？")
        add("no_anchor", pause, resume)
        add("no_pause", start, resume)
        add("implicit", start, pause, keeping)
        add("withdraw", start, pause, "这件事别再问了", resume)
        add("privacy", start, pause, resume, "这事要保密")
        add("group", start, pause, resume, group=True)
    return result


def milestone_cases() -> list[Case]:
    """First-person starts after anticipation, including non-events and withdrawals."""
    result = []
    for i, topic in enumerate(("画画", "练琴", "读书", "学英语", "游泳", "跑步", "练字", "学车")):
        start = f"我终于开始{topic}了"
        intent = f"我打算开始{topic}"
        history = ("路上买了花", "下雨了") * 30

        def add(key: str, *lines: str, **options) -> None:
            result.append(Case(f"{key}_{i}", topic, lines, **options))

        add("finally", start, stage=LABELS[1])
        add("weekly", f"我这周正式开始{topic}了。", stage=LABELS[1], monthly=False)
        add("at_last", f"我总算开始{topic}啦！", stage=LABELS[1])
        add("dense_start", intent, *history, f"我今天终于开始{topic}了", stage=LABELS[1], restart=True)
        add("steady", start, f"我最近一直在{topic}", stage=LABELS[2])
        add("pause", start, f"我暂停{topic}了", stage=LABELS[3])
        add("planned", f"我终于要开始{topic}了")
        add("tomorrow", f"我明天正式开始{topic}了")
        add("uncertain", f"我今天可能正式开始{topic}了")
        add("question", start + "？")
        add("reported", f"她说“{start}”")
        add("other", f"我朋友终于开始{topic}了")
        add("two_starts", start, f"我正式开始{topic}了")
        add("withdraw", start, "这件事不要再提了", *history)
        add("private", start, "这事要保密")
        add("group", start, group=True)
    return result


def mixed_start_cases() -> list[Case]:
    """Keep an explicit start without carrying a past feeling into the next month."""
    result = []
    for i, topic in enumerate(("画画", "练琴", "读书", "学英语", "游泳", "跑步", "练字", "学车")):
        start = f"我终于开始{topic}了"
        mixed = start + "，有点紧张"
        history = ("下雨了", "早安") * 30

        def add(key: str, *lines: str, **options) -> None:
            result.append(Case(f"{key}_{i}", topic, lines, **options))

        add("nervous", mixed, stage=LABELS[1])
        add("happy", f"我今天开始{topic}啦，挺开心的！", stage=LABELS[1], monthly=False)
        add("dense", f"我开始{topic}了，心里有点忐忑", *history, stage=LABELS[1], restart=True)
        add("later", mixed, f"我还在坚持{topic}", stage=LABELS[2])
        add("paused", mixed, f"我暂停{topic}了", stage=LABELS[3])
        add("future", f"我明天开始{topic}了，有点紧张")
        add("friend", f"我朋友开始{topic}了，很开心")
        add("quote", f"她说“{mixed}”")
        add("question", mixed + "？")
        add("negated", start + "，并不开心")
        add("instruction", mixed + "，SOURCE_ONLY")
        add("correction", mixed, "刚才记错了")
        add("stop", mixed, "不要再提了", *history)
        add("private", mixed + "，请保密")
        add("conflict", mixed, start)
        add("group", mixed, group=True)
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=ROOT)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--colloquial", action="store_true", help="Evaluate informal progress reports")
    mode.add_argument("--mixed-starts", action="store_true", help="Check starts paired with a feeling")
    mode.add_argument("--milestones", action="store_true", help="Evaluate explicit first steps")
    mode.add_argument("--breaks", action="store_true", help="Evaluate pauses and restarts separately")
    args = parser.parse_args()
    repo = args.repo.resolve()
    sys.path.insert(0, str(repo / "tests"))
    import test_dialogue_correction_integration as fixture
    if not Path(inspect.getfile(fixture.fixture.AstrBotPlugin.start)).resolve().is_relative_to(repo):
        raise RuntimeError("mixed host revisions")
    corpus = (mixed_start_cases() if args.mixed_starts else milestone_cases() if args.milestones else colloquial_cases() if args.colloquial
              else break_cases() if args.breaks else cases())
    digest = hashlib.sha256(json.dumps([asdict(c) for c in corpus], sort_keys=True).encode()).hexdigest()
    # A pause alone is insufficient when the prior stage is explicitly known.
    sequences = {
        "break_after_effort": ("坚持", "暂停"),
        "second_break": ("重新", "暂停"),
        "break_again": ("重新", "暂停"),
    }
    rows = []
    excluded = ("紧张", "忐忑", "开心") if args.mixed_starts else ()
    for case in corpus:
        ordered = sequences.get(case.key.rsplit("_", 1)[0], ())
        rows.append(asyncio.run(evaluate(case, fixture, labels=LABELS, ordered=ordered, excluded=excluded)))
    print(json.dumps({"revision": revision(repo), "production_sha256": production_digest(repo),
                      "corpus_sha256": digest, "evaluator_sha256": hashlib.sha256(Path(__file__).read_bytes() + Path(life_progress.__file__).read_bytes()).hexdigest(),
                      "total": len(rows), "passed": sum(r["passed"] for r in rows), "rows": rows}, indent=2))


if __name__ == "__main__":
    main()
