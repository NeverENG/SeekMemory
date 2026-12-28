"""Private correction semantics across standalone facts, direct groups and trees."""
from __future__ import annotations

import argparse
import asyncio
from contextlib import AsyncExitStack
from dataclasses import dataclass
import hashlib
import inspect
import json
from pathlib import Path
import sys

from .calendar_stories import PROFILE_PROBES
from .run import ROOT, production_digest, revision


@dataclass(frozen=True)
class Case:
    field: str
    statement: str
    command: str
    expected: str = ""
    raw: str = ""


_JOB = "更正，我的职业是医生"
_HOME = "更正，我的籍贯是南京"
CASES = (
    *(Case("职业", line, _JOB) for line in (
        "以前是教师", "曾经是教师", "原来是教师", "之前的职业是教师", "以前做教师", "曾经担任教师",
        "的行业是教育", "的兼职是教师",
    )),
    *(Case("籍贯", line, _HOME) for line in (
        "出生在北京", "出生于北京", "生于北京", "的出生地是北京", "的出生地在北京", "以前来自北京",
    )),
    Case("籍贯", "的籍贯是北京", _HOME, raw="我出生于北京"),
    Case("职业", "的职业是教师", _JOB, raw="我以前是教师"),
    *(Case("姓名", "叫林海", command) for command in (
        "你记错了，我叫小明来帮忙了", "更正，我叫小明去", "纠正一下，我叫小明拿水", "你记错了，我叫小林开门",
        "你记错了，我叫小张接我", "我不叫林海，我叫小王送餐", "把我的名字从林海改成小周来帮忙",
        "你记错了，我叫了辆车", "更正，我叫小明唱歌", "你记错了，我叫小李跑步", "更正，我叫小王读书",
        "更正，我叫小王打球", "更正，我叫小张回家", "更正，我叫小刘等",
    )),
    Case("姓名", "叫林海", "你记错了，我叫林溪", "林溪"),
    Case("姓名", "叫林海", "更正，我的姓名是张未来", "张未来"),
    Case("姓名", "叫林海", "更正，我的名字是司马明月", "司马明月"),
    Case("姓名", "叫林海", "我不叫林海，我叫欧阳清风", "欧阳清风"),
    Case("姓名", "叫林海", "把我的姓名从林海改为Alice", "Alice"),
    Case("职业", "现在是教师", _JOB, "医生"),
    Case("职业", "的职业是教师", "你记错了，我是建筑师", "建筑师"),
    Case("职业", "是工程师", "把我的职业从工程师改为教师", "教师"),
    Case("籍贯", "的籍贯是北京", _HOME, "南京"),
    Case("籍贯", "是重庆人", "你记错了，我是成都人", "成都"),
)


async def evaluate(host, fixture, case: Case, depth: int) -> bool:
    repo = host.db.artifacts
    key = "profile"
    if case.field != "姓名":
        key = "root"
        host.db.sources.append_sources([fixture.Source(
            key, key, host.session, "speaker", "user", case.raw or "我" + case.statement, host.original.at,
        )])
        root = fixture.make("memory", {"level": "fact", "text": "用户" + case.statement}, id=key,
                            subject_id="speaker", said_by="speaker", scope="private",
                            lineage=fixture.Lineage(sources=(key,)))
        repo.commit(root, expected_revision=0, op="create", source_ids=(key,))
        host.plugin.cache.load()
    names = [key]
    for i, detail in enumerate(("喜欢摄影", "去过青岛")[:depth]):
        host._extend(f"leaf{i}", names[-1], detail)
        names.append(f"leaf{i}")
    before = {name: repo.get(name) for name in names}
    ledger = list(host.db.ledger.entries())
    prompt = await host.send(case.command)
    if not case.expected:
        return ("未能确认" in prompt and "已保存" not in prompt and ledger == list(host.db.ledger.entries())
                and all(repo.get(k) == host.plugin.cache.get(k) == v for k, v in before.items()))
    if "已保存" not in prompt or any(
        repo.get(k).header.revision != 2 or case.expected not in repo.get(k).payload["text"]
        or repo.get(k) != host.plugin.cache.get(k) for k in names
    ):
        return False
    undo = await host.send(f"撤销上次{case.field}更正")
    return "已恢复" in undo and all(
        repo.get(k).header.revision == 3 and repo.get(k).payload == v.payload
        and repo.get(k) == host.plugin.cache.get(k) for k, v in before.items()
    )


def exploratory_cases() -> tuple[Case, ...]:
    """Promote the exploratory 52 profile prompts to persistent write/undo tests."""
    accepted = {
        "周晓青", "白露", "文竹", "许一诺", "金灿", "丁禾", "杜衡", "护士", "程序员", "记者", "画家",
        "导游", "律师", "洛阳", "镇江", "太原", "无锡", "承德", "湖州",
    }
    fields = {"我叫林海": "姓名", "我的职业是编辑": "职业", "我的籍贯是昆明": "籍贯"}
    cases = []
    for (statement,), command in PROFILE_PROBES:
        value = command.rsplit("是", 1)[-1] if "是" in command else command.split("我叫")[-1]
        expected = value.removeprefix("一名") if value.removeprefix("一名") in accepted else ""
        cases.append(Case(fields[statement], statement[1:], command, expected))
    return tuple(cases)


async def run(fixture, *, extended: bool = False) -> list[dict]:
    rows = []
    cases = CASES + exploratory_cases() if extended else CASES
    for index, case in enumerate(cases):
        for depth in range(3):
            async with AsyncExitStack() as stack:
                host = fixture.DialogueCorrectionTest()
                host.addCleanup = stack.callback
                host.addAsyncCleanup = stack.push_async_callback
                await host.asyncSetUp()
                passed = await evaluate(host, fixture, case, depth)
                host.provider.assert_not_awaited()
                rows.append(dict(id=f"{index}/{depth}", flow=bool(case.expected),
                                 passed=bool(passed and host.db.ledger.verify())))
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=ROOT)
    parser.add_argument("--extended", action="store_true")
    args = parser.parse_args()
    repo = args.repo.resolve()
    sys.path[:0] = [str(repo / "tests"), str(repo), str(repo.parent)]
    import test_dialogue_correction_integration as fixture
    for obj in (fixture, fixture.fixture.AstrBotPlugin.start):
        if not Path(inspect.getfile(obj)).resolve().is_relative_to(repo):
            raise RuntimeError("mixed checkout")
    rows = asyncio.run(run(fixture, extended=args.extended))
    print(json.dumps(dict(revision=revision(repo), production_sha256=production_digest(repo),
                          evaluator_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                          total=len(rows), passed=sum(r["passed"] for r in rows), rows=rows)))
    if not all(r["passed"] for r in rows):
        raise SystemExit(1)
