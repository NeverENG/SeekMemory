"""Exercise owner reviews through real hook dispatch, temporary SQLite, cache and version ledger."""

from __future__ import annotations

import argparse
import asyncio
from contextlib import AsyncExitStack
from dataclasses import replace
import hashlib
import inspect
from importlib import import_module
import json
from pathlib import Path
import re
import sys
from unittest.mock import AsyncMock, Mock

from .run import ROOT, production_digest, revision

CASES = (
    "pair", "triple", "four", "reverse", "bare_codes", "conflict", "audit", "restart_audit",
    "restore", "restore_conflict", "repeat_confirmation", "preview_only", "checked_only",
    "wrong_number", "cancel", "expired", "restart_pending", "partial", "other_session",
    "failed_preview", "other_confirm", "wrong_action", "repeated_code", "missing_code", "unknown",
    "secret", "missing_link", "dependency", "stale_keeper", "stale_target", "unbound", "group", "quote",
)


async def evaluate(key: str, fixture) -> bool:
    async with AsyncExitStack() as stack:
        host = fixture.MemoryQualityTest()
        host.addCleanup = stack.callback
        host.addAsyncCleanup = stack.push_async_callback
        await host.asyncSetUp()
        plugin = host.plugin
        conflict = key in ("conflict", "restore_conflict")
        count = 4 if key == "four" else 3 if key == "triple" else 2
        ids = ["profile"]
        for i in range(1, count):
            ids.append(f"copy{i}")
            host.add(ids[-1], "用户叫江川" if conflict else "他叫林海",
                     original="我叫江川" if conflict else "我叫林海")
        plugin.cache.load()
        codes = host.inspect()["issues"][0]["codes"]
        if key == "reverse":
            codes.reverse()
        action = "裁决" if conflict or key == "wrong_action" else "去重"
        requested = list(codes)
        if key == "repeated_code":
            requested[1] = requested[0]
        if key == "missing_code":
            requested.pop()
        if key == "unknown":
            requested[1] = "000000000000"
        prefix = "" if key == "bare_codes" else "#"
        preview = "预览" + action + " " + " ".join(prefix + code for code in requested)
        before = list(host.db.ledger.entries())

        async def send(text, other=False, group=False, fail=False):
            host.now += 2
            event = fixture.fixture.fixture.Event(str(host.now))
            event.created_at = host.now
            event.unified_msg_origin = "other:FriendMessage:speaker" if other else host.session
            if group:
                event.unified_msg_origin = "bot:GroupMessage:group"
                event.is_private_chat = lambda: False
            event.message_str = text
            event.stop_event = Mock()
            if fail:
                event.send = AsyncMock(return_value=False)
            size = len(host.sent)
            await plugin.hooks.buffer_message(event)
            return host.sent[-1][1] if len(host.sent) > size else ""

        async def restart():
            await plugin.stop()
            await plugin.start()
            plugin.actions.message_factory = str
            host.db = plugin.store
            host.services = plugin.services
            host.manager = plugin.services.management_service

        def unchanged():
            return (list(host.db.ledger.entries()) == before and not host.provider.await_count
                    and all(host.db.artifacts.get(i).header.state == "active" for i in ids))

        if key == "unbound":
            plugin.cfg["owner_umo"] = ""
        if key in ("quote", "group", "unbound", "other_session"):
            body = await send(("朋友说" if key == "quote" else "") + preview,
                              other=key == "other_session", group=key == "group")
            return "林海" not in body and "保留 #" not in body and unchanged()
        body = await send(preview, fail=key == "failed_preview")
        if key in ("wrong_action", "repeated_code", "missing_code", "unknown"):
            return "林海" not in body and "保留 #" not in body and unchanged()
        if key == "failed_preview":
            await send("核实记忆 #" + codes[0])
            last = await send("核实记忆 #" + codes[1])
            return "确认治理" not in last and unchanged()
        if (f"保留 #{codes[0]}" not in body or not all(code in body for code in codes)
                or "林海" not in body or not unchanged()):
            return False
        if key == "preview_only":
            return True
        for code in reversed(codes):
            result = await send("核实记忆 #" + code)
            if key == "partial":
                again = await send("核实记忆 #" + code)
                return "确认治理" not in again and unchanged()
        match = re.search(r"确认治理 ([0-9]{8})", result)
        if not match or not unchanged():
            return False
        confirm = match[0]
        if key == "checked_only":
            return True
        if key == "wrong_number":
            confirm = f"确认治理 {(int(match[1]) + 1) % 100000000:08d}"
        if key == "cancel":
            await send("取消治理")
        if key == "expired":
            host.now += 300
        if key == "restart_pending":
            await restart()
        if key in {"stale_keeper", "stale_target", "secret", "missing_link", "dependency"}:
            # Use the selected checkout’s public revision labels to prepare concurrent edits.
            if key == "dependency":
                parent = fixture.fixture.make("memory", {"level": "impression", "text": "关联印象"},
                    id="parent", subject_id="speaker", scope="private",
                    lineage=fixture.fixture.Lineage(derived_from=tuple(ids), sources=("old",)))
                host.db.artifacts.commit(parent, expected_revision=0, op="create", source_ids=("old",))
            else:
                expected = codes[0 if key == "stale_keeper" else 1]
                label = import_module(f"{fixture.fixture.package}.services.self_management").memory_code
                for node in ids:
                    art = host.db.artifacts.get(node)
                    selected = label(host.session, "speaker", node, art.header.revision)
                    if selected == expected:
                        updated = replace(art, header=replace(art.header, revision=2,
                            shareable="secret" if key == "secret" else art.header.shareable))
                        host.db.artifacts.commit(updated, expected_revision=1, op="revise",
                            source_ids=() if key == "missing_link" else art.header.lineage.sources)
                        break
            before = list(host.db.ledger.entries())
        body = await send(confirm, other=key == "other_confirm")
        if key not in CASES[:11]:
            return unchanged() and "已停止召回" not in body
        if key == "repeat_confirmation":
            await send(confirm)
        if key == "restart_audit":
            await restart()
        if (f"已停止召回 {count - 1} 条" not in body or not host.db.ledger.verify()
                or len(list(host.db.ledger.entries())) != len(before) + count - 1):
            return False
        visible = await send("查看我的记忆")
        for node in ids:
            art = host.db.artifacts.get(node)
            if (plugin.cache.get(node) is not None) != (art.header.state == "active"):
                return False
        if codes[0] not in visible or any(code in visible for code in codes[1:]):
            return False
        audit = await send("治理记录")
        recover = re.findall(r"恢复编号 #([a-f0-9]{12})", audit)
        if len(recover) != count - 1 or "林海" in audit or "江川" in audit:
            return False
        if key in ("restore", "restore_conflict"):
            await restart()
            result = await send("确认恢复 #" + recover[0])
            if "已恢复" not in result or "已恢复" not in await send("治理记录"):
                return False
            return host.inspect()["conflict" if conflict else "duplicate"] == 1
        return not host.provider.await_count


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=ROOT)
    repo = parser.parse_args().repo.resolve()
    sys.path.insert(0, str(repo / "tests"))
    import test_memory_quality_integration as fixture
    if not Path(inspect.getfile(fixture.fixture.fixture.AstrBotPlugin.start)).resolve().is_relative_to(repo):
        raise RuntimeError("mixed host revisions")
    rows = [{"id": key, "passed": asyncio.run(evaluate(key, fixture))} for key in CASES]
    print(json.dumps({"revision": revision(repo), "production_sha256": production_digest(repo),
                      "corpus_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                      "total": len(rows), "passed": sum(row["passed"] for row in rows),
                      "rows": rows}, indent=2))


if __name__ == "__main__":
    main()
