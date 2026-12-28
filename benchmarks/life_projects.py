"""Synthetic custom project requests through the private host, without a model."""

from __future__ import annotations

import argparse
import asyncio
from contextlib import AsyncExitStack
from dataclasses import asdict, dataclass
import hashlib
import inspect
import json
from pathlib import Path
import sys

from .dialogue_quality import NOTE, inject
from .project_semantics import examples
from .run import ROOT, production_digest, revision


@dataclass(frozen=True)
class Request:
    key: str
    history: tuple[str, ...]
    last: str
    label: str
    expected: str = ""
    group: bool = False
    restart: bool = False


_SERIES = (
    ("陶艺展", "我最近在准备陶艺展", "我的陶艺展已经准备了一半", "一半"),
    ("独立游戏", "我正在开发独立游戏", "我的独立游戏进入了测试阶段", "测试"),
    ("鹭岛手记", "我开始写鹭岛手记", "我把鹭岛手记的初稿写好了", "初稿"),
    ("Studio7", "我最近在做Studio7", "我的Studio7已经提交了", "提交"),
    ("木刻版画", "我开始制作木刻版画", "我正在等木刻版画的反馈", "反馈"),
    ("社区读书会", "我开始筹备社区读书会", "我的社区读书会遇到了瓶颈", "卡住"),
)
_MARKERS = tuple(path[-1] for path in _SERIES)


def cases() -> list[Request]:
    result = []
    chatter = ("早安", "我在吃面", "路过花店", "我回来了") * 16
    for i, (label, start, update, marker) in enumerate(_SERIES):
        path = (start, update)
        question = f"接着聊上个月的{label}吧"
        week = f"上周提过的{label}，咱们接着聊"
        result.extend((
            Request(f"weekly{i}", path, week, label, marker),
            Request(f"restart{i}", path, question, label, marker, restart=True),
            Request(f"listen{i}", path, question + "，先听我说", label, "listen"),
            Request(f"dense{i}", (start, *chatter, update), question, label, marker),
            Request(f"group{i}", path, question, label, group=True),
            Request(f"task{i}", path, question + "，给我写个计划", label),
        ))
        for name, history in (
            ("duplicate", (*path, update)),
            ("same", (start, start, update)),
            ("quoted", (start, f"朋友说“{update}”")),
            ("other", (start, "我朋友" + update[1:])),
            ("unsure", (start, update + "吗？")),
            ("conditional", (start, "如果" + update)),
            ("no_start", (update,)),
            ("cancel", (*path, "我不做了", *chatter)),
            ("end", (*path, "这事请保密")),
            ("overlap", (*path, f"我正在准备{label}二期")),
        ):
            result.append(Request(name + str(i), history, question, label))
    return result


def boundaries() -> list[Request]:
    """Implicit closure and irrelevant updates, paired across six projects."""
    corpus = []
    for i, (topic, start, _, _) in enumerate(_SERIES):
        for j, ending in enumerate((
            "请把刚才的事忘了", "我已经收到了他们的反馈", "这个项目已经终止了", "我已经撤稿了",
            "就当我没说过", "刚才那段请忘了吧", "这件事中止了", "这个项目我已经退出了",
            "编辑今天给我发了修改意见", "答复总算等到了", "那边回信了", "这个项目已经收尾了",
            "这事已经结项了", "我决定不继续了", "上面那件事忘了吧", "被叫停了",
            "今天收到一个包裹", "我拿到了钥匙", "我忘了带伞", "我终于等到了公交车",
            "收到了生日卡片", "周末吃了火锅", "我今天又去散步了", "我想出去旅行",
        )):
            history = (start, f"我的{topic}还在等反馈", ending, "昨晚睡得不错")
            period = "上周" if j % 2 else "上个月"
            corpus.append(Request(f"boundary_{i}_{j}", history, f"接着聊{period}的{topic}吧",
                                  topic, "反馈" if j >= 16 else "", restart=j % 3 == 0))
    return corpus


def semantics() -> list[Request]:
    """Compare direct continuation with a retrospective question after restart."""
    corpus = []
    for i, (topic, start, _, _) in enumerate(_SERIES):
        for j, (line, keep) in enumerate(examples()):
            history = (start, f"我的{topic}还在等反馈", line)
            for mode, question in enumerate((f"继续聊上个月的{topic}吧", f"上个月的{topic}，还记得聊到哪了吗？")):
                corpus.append(Request(f"meaning_{i}_{j}_{mode}", history, question, topic,
                                      "反馈" if keep else "", restart=bool(mode)))
    return corpus


async def evaluate(case: Request, fixture) -> dict:
    async with AsyncExitStack() as stack:
        host = fixture.fixture.FollowupTest()
        host.addCleanup = stack.callback
        host.addAsyncCleanup = stack.push_async_callback
        await host.asyncSetUp()
        host.plugin.cfg["proactive_enabled"] = False
        start = host.now
        for index, text in enumerate(case.history):
            host.now = start + index * 3600
            await host.accept(text)
        if case.restart:
            await host.plugin.stop()
            await host.plugin.start()
        host.now = start + (7 if "上周" in case.last else 30) * 86400
        _, request = await inject(host, fixture, case.last, case.group)
        cue = request.system_prompt.partition(NOTE)[2]
        markers = [m for m in _MARKERS if m in cue]
        if case.expected == "listen":
            valid = "不追问" in cue and not markers
        elif case.expected:
            valid = markers == [case.expected] and ("上周" if "上周" in case.last else "上个月") in cue
        else:
            valid = not cue
        return dict(id=case.key, expected=bool(case.expected), emitted=bool(cue),
                    passed=valid and case.label not in cue and not host.sent and not host.provider.await_count)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=ROOT)
    suite = parser.add_mutually_exclusive_group()
    suite.add_argument("--boundaries", action="store_true")
    suite.add_argument("--semantics", action="store_true")
    args = parser.parse_args()
    repo = args.repo.resolve()
    sys.path.insert(0, str(repo / "tests"))
    import test_dialogue_correction_integration as fixture
    if not Path(inspect.getfile(fixture.fixture.AstrBotPlugin.start)).resolve().is_relative_to(repo):
        raise RuntimeError("mixed host revisions")
    corpus = semantics() if args.semantics else boundaries() if args.boundaries else cases()
    digest = hashlib.sha256(json.dumps([asdict(c) for c in corpus], sort_keys=True).encode()).hexdigest()
    rows = [asyncio.run(evaluate(c, fixture)) for c in corpus]
    print(json.dumps(dict(revision=revision(repo), production_sha256=production_digest(repo),
                          corpus_sha256=digest, evaluator_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                          total=len(rows), passed=sum(r["passed"] for r in rows), rows=rows), indent=2))


if __name__ == "__main__":
    main()
