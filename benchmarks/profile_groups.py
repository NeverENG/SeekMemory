"""Synthetic private corrections through the plugin, SQLite and cache. No network or model."""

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


_TAILS = ("喜欢摄影", "搬到了重庆")
_ACCEPT = ("one", "two", "eight", "restart", "dropped")
_REFUSE = ("foreign", "missing", "multiple", "nested", "nine", "secret", "mismatch")


async def evaluate(host, fixture, field: str, tail: str, case: str) -> bool:
    key, old, command, new, _ = FIELDS[field]
    root_id = "old" if key == "profile" else key
    repo = host.db.artifacts

    def create(name, text, raw, sources, parents):
        session = "alt:FriendMessage:speaker" if parents and case == "foreign" else host.session
        host.db.sources.append_sources([fixture.Source(
            name, name, session, "speaker", "user", raw, host.original.at,
        )])
        art = fixture.make("memory", {"level": "fact", "text": text}, id=name, scope="private",
                           subject_id="speaker", said_by="speaker",
                           shareable="secret" if parents and case == "secret" else "private_only",
                           lineage=fixture.Lineage(sources=sources, derived_from=parents))
        repo.commit(art, expected_revision=0, op="create", source_ids=sources)

    if key != "profile":
        create(key, old, "我" + old[1:], (key,), ())
    count = {"two": 2, "eight": 8, "nine": 9, "nested": 2, "dropped": 2}.get(case, 1)
    children = [f"leaf{i}" for i in range(count)]
    for index, name in enumerate(children):
        parents = (key, "other") if case == "multiple" else (key,)
        if case == "nested" and index:
            parents = (children[0],)
        create(name, old + "，" + tail, "我喜欢唱歌" if case == "mismatch" else "我" + tail,
               (name,) if case == "missing" else (root_id, name), parents)
    host.plugin.cache.load()
    initial = {name: repo.get(name) for name in [key, *children]}
    before = list(host.db.ledger.entries())
    reply = await host.send(command)
    if case in _REFUSE:
        return ("未能确认" in reply and before == list(host.db.ledger.entries())
                and all(repo.get(k) == host.plugin.cache.get(k) == v for k, v in initial.items()))
    if "已保存" not in reply:
        return False
    for name in initial:
        art = repo.get(name)
        if (host.plugin.cache.get(name) != art or art.header.revision != 2
                or new not in art.payload["text"] or old in art.payload["text"]
                or (name != key and not art.payload["text"].endswith("，" + tail))):
            return False
    if case == "restart":
        await host.plugin.stop()
        await host.plugin.start()
        host.db = host.plugin.store
        repo = host.db.artifacts
    if case == "dropped":
        art = repo.get(children[0])
        repo.commit(replace(art, header=replace(art.header, revision=3, state="forgotten")),
                    expected_revision=2, op="forget", source_ids=art.header.lineage.sources)
        host.plugin.cache.load()
        before = list(host.db.ledger.entries())
    reply = await host.send(f"撤销上次{field}更正")
    if case == "dropped":
        return "未能确认" in reply and list(host.db.ledger.entries()) == before
    return ("已恢复" in reply and all(repo.get(k).header.revision == 3
                                 and repo.get(k).payload == v.payload
                                 and repo.get(k) == host.plugin.cache.get(k) for k, v in initial.items()))


async def run(fixture) -> list[dict]:
    rows = []
    for field, tail, case in product(FIELDS, _TAILS, _ACCEPT + _REFUSE):
        async with AsyncExitStack() as stack:
            host = fixture.DialogueCorrectionTest()
            host.addCleanup = stack.callback
            host.addAsyncCleanup = stack.push_async_callback
            await host.asyncSetUp()
            passed = await evaluate(host, fixture, field, tail, case)
            host.provider.assert_not_awaited()
            rows.append({"case": f"{field}/{tail}/{case}", "group": "guard" if case in _REFUSE else "flow",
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


if __name__ == "__main__":
    main()
