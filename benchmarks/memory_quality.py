"""Read-only owner quality review using the selected production plugin and temporary SQLite."""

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
from unittest.mock import Mock

from .run import ROOT, production_digest, revision

NAME = "我叫林溪"
CASES = (
    "duplicate", "punctuation", "whitespace", "name", "birthday", "birthplace", "polarity",
    "no_lineage", "missing_link", "source_disagrees", "missing_source", "unbound", "denied",
    "different_drinks", "different_roles", "past", "uncertain", "nickname", "empty", "forgotten",
    "expired", "secret", "shadow", "shared", "other_subject", "other_chat", "mixed", "assistant",
    "derived", "no_anchor", "alias", "group", "commands", "slash", "quote", "limit_codes", "limit_groups",
)


async def evaluate(key: str, fixture) -> bool:
    async with AsyncExitStack() as stack:
        host = fixture.fixture.FollowupTest()
        host.addCleanup = stack.callback
        host.addAsyncCleanup = stack.push_async_callback
        await host.asyncSetUp()
        plugin = host.plugin
        session = host.session
        if key != "unbound":
            plugin.cfg["owner_umo"] = session
        db = plugin.store

        def add(index, text, *, source=None, subject="speaker", state="active", scope="private",
                role="user", shareable="private_only", chat=session, extra=(), derived=(), time=None):
            mid = f"raw_{index}"
            row = fixture.Source(mid, mid, chat, "speaker", role, text if source is None else source,
                                 "2026-10-01T12:00:00+00:00")
            db.sources.append_sources([row])
            ids = (mid, *extra)
            lineage = () if key == "no_lineage" else ids
            art = fixture.make("memory", {"level": "fact", "text": text}, time=time,
                               id=f"artifact_{index}", scope=scope, subject_id=subject, said_by="speaker",
                               state=state, shareable=shareable,
                               lineage=fixture.Lineage(sources=lineage, derived_from=derived))
            db.artifacts.commit(art, expected_revision=0, op="create",
                                source_ids=() if key == "no_anchor" else (mid,) if key == "missing_link" else ids)

        first, second = {
            "birthday": ("我的生日是5月3日", "我的生日是6月3日"),
            "birthplace": ("我出生在上海", "我出生在北京"),
            "polarity": ("我喜欢喝红茶", "我不喜欢喝红茶"),
            "different_drinks": ("我喜欢喝红茶", "我喜欢喝绿茶"),
            "different_roles": ("我的兼职是老师", "我的主业是医生"),
            "past": ("我以前叫阿宁", NAME),
            "uncertain": ("我可能叫江川", NAME),
            "nickname": ("我的昵称是大鱼", NAME),
            "name": ("我叫江川", NAME),
            "punctuation": (NAME + "。", NAME),
            "whitespace": (" " + NAME, NAME),
        }.get(key, (NAME, NAME))
        if key != "empty":
            add(0, first, source="我叫江川" if key == "source_disagrees" else None,
                extra=("absent",) if key == "missing_source" else ())
        if key not in {"empty", "no_lineage", "source_disagrees", "missing_source", "no_anchor"}:
            add(1, second, scope=key if key in ("shadow", "shared") else "private",
                subject={"other_subject": "other", "alias": "owner"}.get(key, "speaker"),
                state="forgotten" if key == "forgotten" else "active",
                role="assistant" if key == "assistant" else "user",
                shareable="secret" if key == "secret" else "private_only",
                time={"valid_to": "2001-01-01"} if key == "expired" else None,
                chat="other:FriendMessage:speaker" if key in ("other_chat", "mixed") else session,
                extra=("raw_0",) if key in ("mixed", "missing_link") else (),
                derived=("artifact_0",) if key == "derived" else ())
        if key in {"limit_codes", "limit_groups"}:
            for i in range(2, 28):
                add(i, NAME if key == "limit_codes" else f"我收藏了编号{i // 2}的唱片")
        before = list(db.ledger.entries())
        if key in {"commands", "slash", "group", "quote"}:
            event = fixture.fixture.Event("command")
            event.created_at = host.now
            event.unified_msg_origin = session if key != "group" else "bot:GroupMessage:room"
            event.is_private_chat = lambda: key != "group"
            event.message_str = {"slash": "/sm_quality", "quote": "朋友说记忆体检"}.get(key, "记忆体检")
            event.stop_event = Mock()
            await plugin.hooks.buffer_message(event)
            if key in {"group", "quote"}:
                return not host.sent
            return (len(host.sent) == 1 and "疑似重复" in host.sent[0][1] and "查看记忆来源" in host.sent[0][1]
                    and NAME not in host.sent[0][1] and not host.provider.await_count)
        read = getattr(plugin.services.management_service, "memory_quality", None)
        access = plugin.services.access_service
        if key == "denied":
            access = type(access)(type(access.policy)(mode="owner_only"))
        report = read(access) if read else None
        if report is None:
            return key in {"unbound", "denied"}
        if (list(db.ledger.entries()) != before or not db.ledger.verify()
                or any(s in str(report) for s in ("raw_", "artifact_", "speaker", "FriendMessage", "林溪", "江川"))):
            return False
        if key == "limit_groups":
            return report["duplicate"] == 14 and len(report["issues"]) == 12 and report["limited"]
        if key == "limit_codes":
            return len(report["issues"][0]["codes"]) == 4 and report["limited"]
        if key in CASES[:11]:
            kind = "duplicate" if key in CASES[:3] else "conflict" if key in CASES[3:7] else "evidence"
            if len(report["issues"]) != 1 or report[kind] != 1:
                return False
            issue = report["issues"][0]
            return (issue["kind"] == kind and bool(issue["reason"] and issue["advice"])
                    and len(issue["codes"]) == (0 if kind == "evidence" else 2)
                    and all(re.fullmatch("[a-f0-9]{12}", code) for code in issue["codes"]))
        expected = 0 if key in {"empty", "no_anchor"} else 2 if key in CASES[13:18] else 1
        return report["checked"] == expected and not report["issues"]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=ROOT)
    repo = parser.parse_args().repo.resolve()
    sys.path.insert(0, str(repo / "tests"))
    import test_dialogue_correction_integration as fixture
    if not Path(inspect.getfile(fixture.fixture.AstrBotPlugin.start)).resolve().is_relative_to(repo):
        raise RuntimeError("mixed host revisions")
    rows = [{"id": key, "passed": asyncio.run(evaluate(key, fixture))} for key in CASES]
    print(json.dumps({"revision": revision(repo), "production_sha256": production_digest(repo),
                      "corpus_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                      "total": len(rows), "passed": sum(row["passed"] for row in rows),
                      "rows": rows}, indent=2))


if __name__ == "__main__":
    main()
