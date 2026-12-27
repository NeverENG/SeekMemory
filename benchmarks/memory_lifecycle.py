"""Reproducible owner timeline checks through production SQLite and offline plugin dispatch."""

from __future__ import annotations

import argparse
import asyncio
from contextlib import AsyncExitStack
from datetime import date
import hashlib
import inspect
import json
from pathlib import Path
import re
import sys
from unittest.mock import Mock

from .run import ROOT, production_digest, revision

DAY = date(2025, 6, 30)
FIRST = "2025-04-01T02:12:00Z"
LAST = "2025-06-20T03:15:00+08:00"
COFFEE = "我喜欢喝咖啡"
TEA = "我喜欢喝红茶"
NAME = "我叫林溪"
PAIRS = {
    "opposite": (COFFEE, "我不喜欢喝咖啡", "preference"),
    "no_longer": (COFFEE, "我不再喜欢喝咖啡了", "preference"),
    "changed": (COFFEE, "我现在改喝红茶了", "preference"),
    "prefer_now": (COFFEE, "我最近更喜欢喝红茶", "preference"),
    "old_new": ("我以前喜欢喝咖啡", "我现在喜欢喝红茶", "preference"),
    "favorite": ("我最喜欢吃面条", "我最喜欢吃米饭", "preference"),
    "reversal": ("我讨厌听摇滚", "我喜欢听摇滚", "preference"),
    "name": ("我叫林海", NAME, "conflict"),
    "occupation": ("我的职业是教师", "我的职业是医生", "conflict"),
    "birthplace": ("我出生于杭州", "我出生在南京", "conflict"),
    "birthday": ("我的生日是3月2日", "我的生日是3月3日", "conflict"),
    "similar_name": (NAME, "我的名字是林溪", "similar"),
    "similar_drink": (COFFEE, "我爱喝咖啡", "similar"),
    "similar_birth": ("我出生于杭州", "我出生在杭州", "similar"),
    "similar_day": ("我的生日是3月2日", "我的生日是03月02号", "similar"),
    "food": ("我喜欢香菜", "我不喜欢香菜", "preference"),
    "distinct_favorites": ("我最喜欢猫", "我最喜欢吉他", ""),
    "invalid_day": ("我的生日是2月31日", "我的生日是3月3日", ""),
    "different_verbs": (COFFEE, "我讨厌吃咖啡", ""),
    "both": (COFFEE, TEA, ""),
    "hobbies": ("我喜欢听摇滚", "我喜欢听爵士", ""),
    "question": (NAME, "我叫江川吗？", ""),
    "approximate": (NAME, "我可能叫李梅", ""),
    "third_party": (NAME, "我朋友叫江川", ""),
    "nickname": (NAME, "我的昵称是阿海", ""),
    "past_job": ("我以前的职业是医生", "我现在的职业是老师", ""),
    "past_name": ("我以前叫林海", NAME, ""),
    "exact": (NAME, NAME + "。", ""),
    "different_target": (COFFEE, "我不再喜欢喝红茶", ""),
    "different_intensity": (COFFEE, "我最喜欢喝咖啡", ""),
    "conditional": (COFFEE, "如果我喜欢喝咖啡", ""),
}
DATES = {"expires", "valid_to", "earlier_end", "inclusive", "not_started", "malformed", "inverted"}
EXCLUDED = {"missing_link", "foreign", "secret", "assistant", "shadow", "derived", "forgotten",
            "wrong_subject", "other_author", "naive", "future_source", "broken_time"}
CHAT = {"command", "slash", "group", "other_chat", "quoted"}
CASES = (*PAIRS, *sorted(DATES | EXCLUDED | CHAT), "unbound", "denied", "same_day", "timezone",
         "extraction_error", "multi_source", "hidden_expiry", "old_claim", "reordered")


async def evaluate(key: str, fixture, *, pair: tuple[str, str, str] | None = None) -> bool:
    async with AsyncExitStack() as stack:
        host = fixture.fixture.FollowupTest()
        host.addCleanup = stack.callback
        host.addAsyncCleanup = stack.push_async_callback
        await host.asyncSetUp()
        plugin, session = host.plugin, host.session
        if key != "unbound":
            plugin.cfg["owner_umo"] = session
        db = plugin.store
        first, last, expected = pair or PAIRS.get(key, ("我叫林海", NAME, "conflict"))
        if key in DATES | {"hidden_expiry"}:
            expected = "expired" if key in {"expires", "valid_to", "earlier_end"} else ""
        if key == "inclusive":
            expected = "conflict"
        if key in EXCLUDED | {"same_day", "extraction_error", "multi_source", "old_claim"}:
            expected = ""
        stamps = [FIRST, LAST]
        stamps[1] = {"naive": "2025-06-20T04:00:00", "same_day": "2025-04-01T10:00:00Z",
                     "future_source": "2026-01-01T10:00:00Z", "broken_time": "invalid",
                     "timezone": "2025-06-19T17:00:00Z"}.get(key, LAST)
        if key == "reordered":
            stamps.reverse()
        for index, text in enumerate((first, last)):
            mode = key if index == 1 else ""
            node = f"node_{index}"
            source = f"source_{index}"
            raw = {"extraction_error": "我叫别名", "old_claim": "我以前叫林溪"}.get(mode, text)
            row = fixture.Source(source, source, "other:FriendMessage:speaker" if mode == "foreign" else session,
                                 "stranger" if mode == "other_author" else "speaker",
                                 "assistant" if mode == "assistant" else "user", raw, stamps[index])
            db.sources.append_sources([row])
            span = {"expires": {"expires": "2025-06-28"}, "valid_to": {"valid_to": "2025-06-28"},
                    "earlier_end": {"valid_to": "2025-06-28", "expires": "2025-06-29"},
                    "inclusive": {"valid_to": DAY.isoformat()}, "not_started": {"valid_from": "2025-07-01"},
                    "malformed": {"expires": "invalid"}, "hidden_expiry": {"expires": "2025-06-28"},
                    "inverted": {"valid_from": "2025-06-29", "valid_to": "2025-06-28"}}.get(mode)
            links = (source, "source_0") if mode in {"multi_source", "missing_link"} else (source,)
            art = fixture.make("memory", {"level": "fact", "text": text}, id=node, time=span,
                               said_by="speaker", subject_id="other" if mode == "wrong_subject" else "speaker",
                               scope="shadow" if mode == "shadow" else "private",
                               shareable="secret" if mode in {"secret", "hidden_expiry"} else "private_only",
                               state="forgotten" if mode == "forgotten" else "active",
                               lineage=fixture.Lineage(sources=links, derived_from=("node_0",) if mode == "derived" else ()))
            db.artifacts.commit(art, expected_revision=0, op="create",
                                source_ids=(source,) if mode == "missing_link" else links)
        before = list(db.ledger.entries())
        if key in CHAT:
            event = fixture.fixture.Event("timeline")
            event.unified_msg_origin = {"other_chat": "alt:FriendMessage:speaker",
                                        "group": "bot:GroupMessage:room"}.get(key, session)
            event.is_private_chat = lambda: key != "group"
            event.message_str = {"quoted": "朋友说记忆变迁", "slash": "/sm_timeline"}.get(key, "记忆变迁")
            event.created_at, event.stop_event = host.now, Mock()
            await plugin.hooks.buffer_message(event)
            body = "".join(text for _, text in host.sent)
            if key in {"quoted", "group"}:
                return not body
            if key == "other_chat":
                return "仅主人" in body and "#" not in body
            return ("跨日差异" in body and "2025-04-01" in body and NAME not in body
                    and not host.provider.await_count and before == list(db.ledger.entries()))
        manager, access = plugin.services.management_service, plugin.services.access_service
        if key == "denied":
            access = type(access)(type(access.policy)(mode="owner_only"))
        read = getattr(manager, "memory_lifecycle", None)
        report = read(access, today=DAY) if read else None
        if report is None:
            return key in {"unbound", "denied"}
        if (before != list(db.ledger.entries()) or not db.ledger.verify() or report["limited"]
                or any(token in str(report) for token in ("node_", "source_", "speaker", "FriendMessage", first, last))):
            return False
        if not expected:
            if key in EXCLUDED | {"hidden_expiry", "not_started", "malformed", "inverted"}:
                return not report["issues"] and report["checked"] == 1
            return not report["issues"] and report["checked"] == 2
        if report["checked"] != 2 or len(report["issues"]) != 1 or report[expected] != 1:
            return False
        issue = report["issues"][0]
        points = issue["timeline"]
        if len(points) != 2 or issue["kind"] != expected or not issue["reason"] or not issue["advice"]:
            return False
        if expected == "expired":
            return points == [{"date": "2025-06-20", "event": "statement", "code": None},
                              {"date": "2025-06-28", "event": "expiry", "code": None}]
        return ([p["date"] for p in points] == ["2025-04-01", "2025-06-20"]
                and all(p["event"] == "statement" and re.fullmatch("[a-f0-9]{12}", p["code"]) for p in points))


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
