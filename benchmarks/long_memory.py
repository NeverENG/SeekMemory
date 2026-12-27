"""Calendar-specific requests and preference changes through the offline plugin."""
from __future__ import annotations

import argparse
import asyncio
from dataclasses import asdict
import hashlib
import inspect
import json
from pathlib import Path
import sys

from . import longitudinal, memory_lifecycle
from .longitudinal import Conversation
from .run import ROOT, production_digest, revision


def conversations() -> list[Conversation]:
    result = []
    topics = ("面试", "答辩", "搬家", "演出", "比赛", "考试", "入职")
    chatter = ("早上好", "刚刚回家", "外面下雨了", "今天去散步了", "我回来了", "天气真好",
               "今天在看书", "明天见", "你好呀", "今天路过书店", "晚安")
    for i, topic in enumerate(topics):
        other = topics[i - 1]
        plan = f"我明天要{topic}"
        resume = f"接着聊上个月的{topic}吧"
        def add(name, *history, last=resume, expected="", days=30, **kwargs):
            result.append(Conversation(f"{name}_{i}", history, last, expected, 24 * days, **kwargs))
        add("month", plan, expected=topic)
        add("interrupt", plan, *chatter, expected=topic, restart=True)
        add("reverse", plan, "刚吃了午饭", last=f"上月说的{topic}，我们继续聊吧", expected=topic)
        add("separate", plan, f"我明天有{other}", f"{other}结束了", expected=topic)
        add("quiet", plan, "这件事别再说了")
        add("cancel", plan, f"{topic}已经取消")
        add("public", plan, group=True)
        add("wrong", f"我明天去{other}")
        add("dupe", plan, f"我后天也要{topic}")
        add("ambiguous", plan, f"我后天有{topic}")
        add("casual", plan, last="好久不见")
        add("undated", plan, last="接着聊上个月的事")
        add("this_month", plan, days=15)
        add("older", plan, days=45)
        add("stop", plan, *chatter, "到此打住")
        add("closed", plan, "这事已经尘埃落定了")
        add("third", f"我的同事说我明天要{topic}")
        add("aside", f"我后天有个{topic}，特别期待", *chatter, last=f"我们聊聊上个月提过的那次{topic}", expected=topic)
        add("request", plan, *chatter, last=f"可以接着聊上个月的{topic}吗？", expected=topic)
        add("week", plan, *chatter, last=f"还记得上周说的{topic}吗？接着聊吧", days=7, expected=topic)
    return result


def preferences() -> dict[str, tuple[str, str, str]]:
    result = {}
    for i, (verb, value) in enumerate(zip("喝吃听看玩读穿用",
            ("乌龙茶", "草莓", "民谣", "电影", "桌游", "小说", "衬衫", "钢笔"))):
        activity = verb + value
        initial = "我喜欢" + activity
        for key, later, expected in (
            ("cool", "我现在不怎么喜欢", "preference"),
            ("shift", "我已经不再喜欢", "preference"),
            ("back", "我又开始喜欢", "preference"),
            ("rare", "我偶尔喜欢", ""),
            ("double", "我不是不喜欢", ""),
            ("uncertain", "我似乎不喜欢", ""),
            ("also", "我也喜欢", ""),
            ("instead", "我不喜欢", "preference"),
        ):
            first = "我不喜欢" + activity if key == "back" else initial
            result[f"{key}_{i}"] = (first, later + activity + "了", expected)
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=ROOT)
    args = parser.parse_args()
    repo = args.repo.resolve()
    sys.path.insert(0, str(repo / "tests"))
    import test_dialogue_correction_integration as fixture
    if not Path(inspect.getfile(fixture.fixture.AstrBotPlugin.start)).resolve().is_relative_to(repo):
        raise RuntimeError("mixed host revisions")
    requests, pairs = conversations(), preferences()
    rows = [asyncio.run(longitudinal.evaluate(case, fixture)) for case in requests]
    rows.extend({"id": key, "passed": asyncio.run(memory_lifecycle.evaluate(key, fixture, pair=pair))}
                for key, pair in pairs.items())
    corpus = json.dumps([[asdict(c) for c in requests], pairs], sort_keys=True)
    held = {"aside", "request", "week", "closed", "third", "stop", "rare", "double", "back"}
    for row in rows:
        row["split"] = "reserve" if row["id"].rsplit("_", 1)[0] in held else "development"
    print(json.dumps({"revision": revision(repo), "production_sha256": production_digest(repo),
                      "corpus_sha256": hashlib.sha256(corpus.encode()).hexdigest(),
                      "total": len(rows), "passed": sum(row["passed"] for row in rows), "rows": rows}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
