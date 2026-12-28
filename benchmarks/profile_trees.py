"""Bounded private dependency trees through the plugin, evidence store, ledger and cache."""

from __future__ import annotations

import argparse
import asyncio
from contextlib import AsyncExitStack
from dataclasses import replace
import hashlib
import inspect
from itertools import product
import json
from pathlib import Path
import sys

from .private_revisions import FIELDS
from .run import ROOT, production_digest, revision


_DETAILS = ("喜欢摄影", "搬到了南京", "加入了乐队", "喜欢读小说", "去过北京",
            "学会了钢琴", "养了猫", "喜欢跑步", "买了吉他")
_FLOWS = ("normal", "restart", "dropped", "eight", "twice")
_GUARDS = ("foreign", "speaker", "multi", "cycle", "secret", "missing", "wrong_detail",
           "wrong_prefix", "nine", "assistant", "future")


def seed(host, fixture, field: str, shape: str, case: str) -> list[str]:
    key, old, *_ = FIELDS[field]
    names = [key]
    repo = host.db.artifacts

    def add(name, body, raw, ids, parents=(), last=False):
        bad = case if last else ""
        host.db.sources.append_sources([fixture.Source(
            name, name, "alt:FriendMessage:speaker" if bad == "foreign" else host.session,
            "someone" if bad == "speaker" else "speaker", "assistant" if bad == "assistant" else "user",
            "我喜欢唱歌" if bad == "wrong_detail" else raw,
            "2099-09-09T08:00:00+00:00" if bad == "future" else host.original.at,
        )])
        art = fixture.make("memory", {"level": "fact", "text": body}, id=name,
                           scope="private", subject_id="speaker", said_by="speaker",
                           shareable="secret" if bad == "secret" else "private_only",
                           lineage=fixture.Lineage(sources=ids, derived_from=parents))
        repo.commit(art, expected_revision=0, op="create", source_ids=ids)

    if key != "profile":
        add(key, old, "我" + old[1:], (key,))
    count = {"eight": 8, "nine": 9}.get(case, 5)
    for index, detail in enumerate(_DETAILS[:count]):
        name = f"child{index}"
        parent = names[-1 if shape == "chain" else index // 2]
        previous = repo.get(parent)
        parents = (parent,)
        ids = (*previous.header.lineage.sources, name)
        body = previous.payload["text"]
        last = index == count - 1
        if last and case == "wrong_prefix":
            body = old
        if last and case == "missing":
            ids = (ids[0], name)
        if last and case == "multi":
            parents += (key,)
        if index == 0 and case == "cycle":
            parents += ("child2",)
        add(name, body + "，" + detail, "我" + detail, ids, parents, last)
        names.append(name)
    host.plugin.cache.load()
    return names


async def evaluate(host, fixture, field: str, shape: str, case: str) -> bool:
    names = seed(host, fixture, field, shape, case)
    _, old, command, new, _ = FIELDS[field]
    repo = host.db.artifacts
    initial = {name: repo.get(name) for name in names}
    for lap in range(2 if case == "twice" else 1):
        before = list(host.db.ledger.entries())
        reply = await host.send(command)
        if case in _GUARDS:
            return ("未能确认" in reply and list(host.db.ledger.entries()) == before
                    and all(repo.get(k) == host.plugin.cache.get(k) == v for k, v in initial.items()))
        if "已保存" not in reply:
            return False
        for name, original in initial.items():
            art = repo.get(name)
            if (art != host.plugin.cache.get(name) or art.header.revision != 2 + 2 * lap
                    or new not in art.payload["text"] or old in art.payload["text"]
                    or art.payload["text"].partition("，")[2] != original.payload["text"].partition("，")[2]
                    or art.header.lineage.derived_from != original.header.lineage.derived_from):
                return False
        if case == "restart":
            await host.plugin.stop()
            await host.plugin.start()
            host.db = host.plugin.store
            repo = host.db.artifacts
        if case == "dropped":
            item = repo.get(names[-1])
            repo.commit(replace(item, header=replace(item.header, state="forgotten", revision=3)),
                        expected_revision=2, op="forget", source_ids=item.header.lineage.sources)
            host.plugin.cache.load()
            before = list(host.db.ledger.entries())
        reply = await host.send(f"撤销上次{field}更正")
        if case == "dropped":
            return "未能确认" in reply and before == list(host.db.ledger.entries())
        if "已恢复" not in reply or any(
            repo.get(k).header.revision != 3 + 2 * lap or repo.get(k).payload != v.payload
            or repo.get(k) != host.plugin.cache.get(k) for k, v in initial.items()
        ):
            return False
    return True


async def run(fixture) -> list[dict]:
    rows = []
    for field, shape, case in product(FIELDS, ("chain", "fork"), _FLOWS + _GUARDS):
        async with AsyncExitStack() as stack:
            host = fixture.DialogueCorrectionTest()
            host.addCleanup = stack.callback
            host.addAsyncCleanup = stack.push_async_callback
            await host.asyncSetUp()
            passed = await evaluate(host, fixture, field, shape, case)
            host.provider.assert_not_awaited()
            rows.append({"case": f"{field}/{shape}/{case}", "group": "guard" if case in _GUARDS else "flow",
                         "passed": bool(passed and host.db.ledger.verify())})
    return rows


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=ROOT)
    repo = parser.parse_args().repo.resolve()
    sys.path[:0] = [str(repo / "tests"), str(repo), str(repo.parent)]
    import test_dialogue_correction_integration as fixture
    for obj in (fixture, fixture.fixture.AstrBotPlugin.start):
        if not Path(inspect.getfile(obj)).resolve().is_relative_to(repo):
            raise RuntimeError("mixed checkout")
    rows = asyncio.run(run(fixture))
    digest = hashlib.sha256(Path(__file__).read_bytes() + json.dumps(FIELDS).encode()).hexdigest()
    print(json.dumps({"revision": revision(repo), "production_sha256": production_digest(repo),
                      "evaluator_sha256": digest, "total": len(rows),
                      "passed": sum(r["passed"] for r in rows), "rows": rows}, ensure_ascii=False, indent=2))
    if not all(r["passed"] for r in rows):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
