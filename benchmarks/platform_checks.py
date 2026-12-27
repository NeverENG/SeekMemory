"""Private transport acceptance through production hooks and SQLite, with offline SDK events."""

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

from .platform_adapters import ACCOUNT, QQ, TG, WEBHOOK, WX, sdk_event
from .run import ROOT, production_digest, revision

CASES = (
    QQ, WEBHOOK, TG, WX, ACCOUNT, "sdk_false", "sdk_error", "sdk_none", "pending",
    "unbound", "unauthorized", "group", "bot", "unsupported", "stale", "no_id",
    "no_native", "wrong_code", "other_session", "other_adapter", "misrouted", "expired",
    "restart", "retry", "duplicate", "same_id", "failed_final", "two_platforms", "owner_changed",
    "quoted",
    *(f"{variant}:{adapter}" for variant in ("line", "whole", "legacy", "quote", "code_span")
      for adapter in (QQ, WEBHOOK, TG, WX, ACCOUNT)),
)


async def evaluate(key, fixture) -> bool:
    async with AsyncExitStack() as stack:
        host = fixture.FollowupTest()
        host.addCleanup = stack.callback
        host.addAsyncCleanup = stack.push_async_callback
        await host.asyncSetUp()
        plugin = host.plugin
        name = key if key in CASES[:5] or key == "unsupported" else QQ
        variant, separator, adapter = key.partition(":")
        if separator:
            name = adapter
        command = {WX: "收发验收", WEBHOOK: "/sm check", "quoted": "他说收发验收"}.get(key, "/sm_check")
        start = sdk_event(fixture, key, name, command, host.now)
        session = start.unified_msg_origin
        if key != "unbound":
            plugin.cfg["owner_umo"] = session
        if key == "unauthorized":
            plugin.cfg.update(open_to="owner_only", owner_umo="other:FriendMessage:owner")
            await plugin.stop()
            await plugin.start()
            plugin.actions.message_factory = str
        if key == "bot":
            start.role = "bot"
        if key == "stale":
            start.created_at -= 301
        if key == "no_id":
            start.message_id = start.message_obj.message_id = ""
        if key == "no_native":
            del start.send

        def owner():
            return getattr(plugin.hooks, "owner_check", lambda: None)()

        def overview():
            return getattr(plugin.hooks, "platform_checks", list)()

        async def dispatch(event):
            await plugin.attention.attention_gate(event)
            if not event.stop_event.called:
                await plugin.hooks.buffer_message(event)

        pending = []
        codes = []
        receipts = []

        async def send(body):
            receipts.append(body)
            codes.append(re.search(r"确认收到 ([0-9]{6})", body)[1])
            pending.append(owner())
            if key == "sdk_error":
                raise OSError
            if key == "sdk_false":
                return False
            return None if key == "sdk_none" else True

        if key != "no_native":
            start.send = send
        await dispatch(start)

        def clean():
            rows = plugin.store.sources.session_sources(session, since="2000-01-01T00:00:00+00:00", limit=1)
            return not (rows or host.sent or host.provider.await_count or plugin.hooks.platform_activity())

        if key == "quoted":
            return not codes and not owner() and not host.sent and not start.stop_event.called
        if not clean():
            return False
        if key in {"group", "bot", "unsupported", "no_id", "no_native", "unbound", "unauthorized", "stale"}:
            return not codes and not owner() and not overview()
        if len(codes) != 1 or not owner() or not pending[0]:
            return False
        if key == "pending":
            return pending[0]["attempted"] == 1 and not pending[0]["accepted"] and not pending[0]["confirmed"]
        if owner()["confirmed"] or owner()["attempted"] != 1:
            return False
        if key in {"sdk_error", "sdk_false"}:
            return not owner()["accepted"]
        if not owner()["accepted"]:
            return False
        if key == "sdk_none":
            return overview() == [owner()]
        host.now += 300 if key == "expired" else 16
        if key == "restart":
            await plugin.stop()
            await plugin.start()
            plugin.actions.message_factory = str
        if key == "retry":
            retry = sdk_event(fixture, "", name, command, host.now)
            retry.message_obj.message_id = "202"
            retry.send = send
            await dispatch(retry)
            if len(codes) != 2 or codes[0] == codes[1] or overview()[0]["attempted"] != 2:
                return False
        if key == "two_platforms":
            other = sdk_event(fixture, "", TG, command, host.now)
            await dispatch(other)
            if len(overview()) != 2 or owner()["name"] != "QQ 官方机器人":
                return False
        if key == "owner_changed":
            plugin.cfg["owner_umo"] = "other:FriendMessage:owner"
            return not owner() and len(overview()) == 1
        code = codes[0] if key != "wrong_code" else f"{(int(codes[0]) + 1) % 1_000_000:06d}"
        text = ("/sm_ack " if name == TG else "确认收到 ") + code
        if separator:
            confirmation = f"确认收到 {code}"
            if variant == "line":
                text = receipts[0].splitlines()[-1]
                if text != confirmation:
                    return False
            else:
                text = {
                    "whole": receipts[0],
                    "legacy": f"{owner()['name']} · 已收到验收请求。请在 5 分钟内在本私聊回复“{confirmation}”。",
                    "quote": f"「{confirmation}」",
                    "code_span": f"`/sm_ack {code}`",
                }[variant]
        ack = sdk_event(fixture, "", WX if key == "other_adapter" else name, text, host.now)
        ack.message_obj.message_id = "101" if key == "same_id" else "303"
        if key in {"other_session", "misrouted"}:
            ack.unified_msg_origin = session.replace("instance:", "other:")
            if key == "other_session":
                ack.get_platform_id = lambda: "other"
        if key == "failed_final":
            ack.send.return_value = False
        await dispatch(ack)
        if key == "duplicate":
            ack.stop_event.reset_mock()
            await dispatch(ack)
        if not clean():
            return False
        if separator and variant != "line":
            return ack.stop_event.called and not ack.send.await_count and not owner()["confirmed"]
        if key in {"expired", "restart"}:
            return not owner() and not overview() and not ack.send.await_count
        if key in {"retry", "wrong_code", "other_session", "misrouted", "other_adapter", "same_id"}:
            return not owner()["confirmed"] and not ack.send.await_count
        return (owner()["confirmed"] == 1 and ack.send.await_count == 1
                and "已确认收到" in ack.send.await_args.args[0] and code not in ack.send.await_args.args[0])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=ROOT)
    repo = parser.parse_args().repo.resolve()
    sys.path.insert(0, str(repo / "tests"))
    import test_proactive_followup_integration as fixture
    if not Path(inspect.getfile(fixture.AstrBotPlugin.start)).resolve().is_relative_to(repo):
        raise RuntimeError("mixed host revisions")
    rows = [{"id": key, "passed": asyncio.run(evaluate(key, fixture))} for key in CASES]
    adapter = hashlib.sha256()
    for path in sorted((repo / "adapters" / "astrbot").glob("*.py")):
        adapter.update(path.name.encode())
        adapter.update(path.read_bytes().replace(b"\r\n", b"\n"))
    print(json.dumps({"adapter_sha256": adapter.hexdigest(), "revision": revision(repo), "production_sha256": production_digest(repo),
                      "corpus_sha256": hashlib.sha256(json.dumps(CASES).encode()).hexdigest(),
                      "total": len(rows), "passed": sum(row["passed"] for row in rows),
                      "rows": rows}, indent=2))


if __name__ == "__main__":
    main()
