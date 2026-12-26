"""Synthetic private management dialogs on the production plugin and temporary SQLite."""

from __future__ import annotations

import argparse
import asyncio
from contextlib import AsyncExitStack
import hashlib
import inspect
import json
from pathlib import Path
import re
import sys
from unittest.mock import patch

from .run import ROOT, production_digest, revision

CASES = (
    "list", "evidence", "history", "forget", "forget_reload", "forgotten_list",
    "restore", "restore_reload", "replayed", "stale_revision",
    "unknown", "no_confirmation", "quote", "conditional", "ordinary", "wrong_session",
    "other_speaker", "group", "denied", "write_failure",
)
LIST = "查看我的记忆"
MISSING = "000000000000"


def token(reply: str) -> str:
    found = re.search(r"#([0-9a-f]{12})", reply)
    return found[1] if found else MISSING


async def evaluate(fixture, case: str) -> dict:
    """Observe only transport, immutable evidence, current head, cache and ledger."""
    async with AsyncExitStack() as stack:
        host = fixture.DialogueCorrectionTest()
        host.addCleanup = stack.callback
        host.addAsyncCleanup = stack.push_async_callback
        await host.asyncSetUp()
        plugin = host.plugin
        db = plugin.store

        async def send(text, *, alternate=False, key=""):
            host.now += 15
            event = fixture.fixture.Event(key or str(host.now))
            event.created_at = host.now
            event.message_str = text
            event.unified_msg_origin = host.session
            event.stop_event = lambda: None
            event.should_call_llm = lambda _flag: None
            if alternate:
                if case == "wrong_session":
                    event.unified_msg_origin = "alt:FriendMessage:speaker"
                elif case == "other_speaker":
                    event.get_sender_id = lambda: "stranger"
                    event.unified_msg_origin = "bot:FriendMessage:stranger"
                elif case == "group":
                    event.unified_msg_origin = "bot:GroupMessage:group"
                    event.is_private_chat = lambda: False
            count = len(host.sent)
            await plugin.hooks.buffer_message(event)
            return host.sent[-1][1] if len(host.sent) > count else ""

        listing = await send(LIST)
        code = token(listing)
        expected = 1
        ok = True
        command = "确认遗忘 " + code
        if case == "list":
            ok = "林海" in listing and code != MISSING
        elif case in ("evidence", "history"):
            if case == "evidence":
                reply = await send("查看记忆来源 " + code)
                ok = "2026-10-01" in reply and "林海" not in reply
            else:
                reply = await send("查看记忆历史 " + code)
                ok = "v1" in reply and "林海" not in reply
        elif case in ("forget", "forget_reload", "forgotten_list", "restore", "restore_reload", "replayed"):
            reply = await send(command, key="first")
            expected = 2
            ok = "已遗忘" in reply and "林海" not in await send(LIST)
            if case == "replayed":
                ok &= not await send(command, key="first")
            if case in ("restore", "restore_reload", "forgotten_list"):
                archived = await send("查看已遗忘记忆")
                fresh = token(archived)
                ok &= fresh not in (MISSING, code) and "林海" not in archived
                if case.startswith("restore"):
                    expected = 3
                    ok &= "已恢复" in await send("确认恢复 " + fresh)
            if case.endswith("reload"):
                await plugin.stop()
                await plugin.start()
                plugin.actions.message_factory = str
                db = plugin.store
                ok &= ("林海" in await send(LIST)) == (expected == 3)
        elif case == "stale_revision":
            await send("你记错了，我叫林溪")
            expected = 2
            await send(command)
            ok = db.artifacts.get("profile").header.state == "active"
        elif case in ("group", "other_speaker", "wrong_session"):
            ok = "林海" not in await send(LIST, alternate=True)
            await send(command, alternate=True)
        elif case == "denied":
            with patch.object(plugin.services.access_service, "may_recall", return_value=False):
                ok = "林海" not in await send(LIST)
                await send(command)
        elif case == "write_failure":
            with patch.object(db.artifacts, "commit", side_effect=RuntimeError("unavailable")):
                ok = "已遗忘" not in await send(command)
        else:
            await send({"unknown": "确认遗忘 " + MISSING, "no_confirmation": "遗忘 " + code,
                        "quote": "朋友说：" + command, "conditional": "如果" + command + "呢？",
                        "ordinary": "我想重新整理我的记忆"}[case])
        current = db.artifacts.get("profile")
        active = case == "stale_revision" or expected != 2
        ok &= current.header.revision == expected and (current.header.state == "active") == active
        ok &= (plugin.cache.get("profile") is not None) == active
        ok &= db.sources.sources_by_ids(["old"])["old"].text == host.original.text
        ok &= db.ledger.verify() and not host.provider.await_count
        return {"case": case, "passed": bool(ok), "revision": current.header.revision}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=ROOT)
    repo = parser.parse_args().repo.resolve()
    sys.path.insert(0, str(repo / "tests"))
    import test_dialogue_correction_integration as fixture
    if not Path(inspect.getfile(fixture.fixture.AstrBotPlugin.start)).resolve().is_relative_to(repo):
        raise RuntimeError("mixed host revisions")
    rows = [asyncio.run(evaluate(fixture, case)) for case in CASES]
    print(json.dumps({"revision": revision(repo), "production_sha256": production_digest(repo),
                      "corpus_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                      "total": len(rows), "passed": sum(row["passed"] for row in rows),
                      "rows": rows}, indent=2))


if __name__ == "__main__":
    main()
