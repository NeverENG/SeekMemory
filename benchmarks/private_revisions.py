"""Synthetic private fact lifecycle cases. Each case uses a fresh SQLite plugin instance.

Run once per checkout. Only the SDK, clock and sender are simulated. No model or network.
"""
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
import re
import sys

DEPTHS = (0, 4, 5, 6, 48, 118, 119, 120, 121, 250, 500, 1000)
ACTIONS = ("page", "history", "forget", "archive", "restore", "restart_restore")
FIELDS = {
    "姓名": ("profile", "他叫林海", "你记错了，我叫林溪", "林溪", "他叫任宇"),
    "职业": ("job", "他的职业是教师", "更正一下，我的职业是医生", "医生", "他的职业是律师"),
    "籍贯": ("origin", "他的籍贯是福州", "更正：我的籍贯是泉州", "泉州", "他的籍贯是杭州"),
}
CONTEXTS = ("alone", "local", "foreign", "other_speaker", "mixed", "dependent",
            "retired_dependent", "foreign_dependent")


def seed(host, fixture, key, text, *, session="", speaker="speaker", parent="", mixed=False,
         retire=False):
    row = fixture.Source(key, key, session or host.session, speaker, "user", text, host.original.at)
    host.db.sources.append_sources([row])
    ids = (key, "old") if mixed else (key,)
    lineage = fixture.Lineage(sources=ids, derived_from=(parent,) if parent else ())
    art = fixture.make("memory", {"level": "fact", "text": text}, id=key, scope="private",
                       subject_id="speaker", said_by=speaker, lineage=lineage)
    repo = host.db.artifacts
    repo.commit(art, expected_revision=0, op="create", source_ids=ids)
    if retire:
        retired = replace(art, header=replace(art.header, revision=2, state="forgotten"))
        repo.commit(retired, expected_revision=1, op="forget", source_ids=ids)


def code(reply):
    found = re.search(r"#[a-f0-9]{12}", reply)
    return found[0] if found else ""


async def history(host, fixture, action, depth):
    original = code(await host.send("查看我的记忆"))
    archived = action in ("archive", "restore", "restart_restore")
    restore = code(await host.send("确认遗忘 " + original)) if archived else ""
    if not original or (archived and (not restore or restore == original)):
        return False
    for i in range(depth):
        seed(host, fixture, f"z{i:04}", f"合成记录{i}", retire=archived)
    host.plugin.cache.load()
    if action == "restart_restore":
        await host.plugin.stop()
        await host.plugin.start()
        host.plugin.actions.message_factory = str
        host.db = host.plugin.store
    if action == "page":
        reply = await host.send(f"查看我的记忆 {depth // 5 + 1}")
        ok = original in reply and "林海" in reply and "下一页" not in reply
    elif action == "history":
        reply = await host.send("查看记忆历史 " + original)
        ok = "v1" in reply and "创建" in reply and "林海" not in reply
    elif action == "forget":
        reply = await host.send("确认遗忘 " + original)
        ok = "已遗忘" in reply and code(reply) not in ("", original)
    elif action == "archive":
        reply = await host.send("查看已遗忘记忆")
        ok = restore in reply and "合成记录" not in reply and "林海" not in reply
    else:
        reply = await host.send("确认恢复 " + restore)
        ok = "已恢复" in reply and "不可用" in await host.send("确认恢复 " + restore)
    rev = 3 if action in ("restore", "restart_restore") else 2 if action in ("forget", "archive") else 1
    head = host.db.artifacts.get("profile")
    cached = host.plugin.cache.get("profile")
    return (ok and head.header.revision == rev and head.header.state == ("forgotten" if rev == 2 else "active")
            and cached == (None if rev == 2 else head))


async def correction(host, fixture, field, context, undo):
    key, old, command, new, other = FIELDS[field]
    if key != "profile":
        seed(host, fixture, key, old)
    host.plugin.cache.load()
    send = fixture.DialogueCorrectionTest.send
    if undo and "已保存" not in await send(host, command):
        return False
    if context != "alone":
        foreign = context in ("foreign", "mixed", "foreign_dependent")
        seed(host, fixture, "second", other,
             session="alt:FriendMessage:speaker" if foreign else host.session,
             speaker="stranger" if context == "other_speaker" else "speaker",
             parent=key if context.endswith("dependent") else "",
             mixed=context == "mixed", retire=context == "retired_dependent")
    host.plugin.cache.load()
    repo = host.db.artifacts
    before, secondary = repo.get(key), repo.get("second")
    reply = await send(host, f"撤销上次{field}更正" if undo else command)
    head = repo.get(key)
    accepted = context not in ("local", "dependent", "foreign_dependent")
    if accepted:
        expected = "已恢复" if undo else "已保存"
        ok = (expected in reply and head.header.revision == before.header.revision + 1
              and (old if undo else new) in head.payload["text"])
    else:
        ok = "未能确认" in reply and head == before
    return ok and host.plugin.cache.get(key) == head and repo.get("second") == secondary


async def run(module):
    rows = []
    cases = [(action, history, (action, depth)) for action, depth in product(ACTIONS, DEPTHS)]
    cases.extend(("undo" if undo else "correct", correction, (field, context, undo))
                 for field, context, undo in product(FIELDS, CONTEXTS, (False, True)))
    for group, evaluate, params in cases:
        async with AsyncExitStack() as stack:
            host = module.SelfManagementTest()
            host.addCleanup = stack.callback
            host.addAsyncCleanup = stack.push_async_callback
            await host.asyncSetUp()
            ok = await evaluate(host, module.fixture, *params)
            stored = host.db.sources.sources_by_ids(["old"])["old"]
            ok &= host.db.ledger.verify() and stored.content_hash == host.original.content_hash
            rows.append({"group": group, "case": "/".join(map(str, params)), "passed": bool(ok)})
    return rows


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path(__file__).resolve().parents[1])
    repo = parser.parse_args().repo.resolve()
    sys.path[:0] = [str(repo / "tests"), str(repo), str(repo.parent)]
    import test_self_management_integration as module
    from benchmarks.run import production_digest, revision
    for obj in (module, module.fixture, module.fixture.fixture.AstrBotPlugin.start):
        if not Path(inspect.getfile(obj)).resolve().is_relative_to(repo):
            raise RuntimeError("mixed checkout")
    rows = asyncio.run(run(module))
    groups = {}
    for group in sorted({row["group"] for row in rows}):
        values = [row["passed"] for row in rows if row["group"] == group]
        groups[group] = {"passed": sum(values), "total": len(values)}
    print(json.dumps({"revision": revision(repo), "production_sha256": production_digest(repo),
                      "evaluator_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                      "total": len(rows), "passed": sum(row["passed"] for row in rows),
                      "groups": groups, "rows": rows}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
