"""Synthetic cross-month follow-up evaluation with a loopback model. No user data."""
from __future__ import annotations

import argparse
import asyncio
from contextlib import AsyncExitStack
from dataclasses import replace
import hashlib
import inspect
import json
from pathlib import Path
import sys

from .calendar_stories import CALENDAR, COMPLEX
from .independent_stories import CALENDAR as FRESH_PROJECTS, COMPLEX as FRESH_PROFILES
from .open_stories import PROJECTS, UNSEEN
from .rc_holdout import PROFILE_HOLDOUT, PROJECT_HOLDOUT
from .rc_stories import PROFILES, RC_CASES
from . import dialogue_quality as dialogue
from .dialogue_model import LocalChat
from .long_dialogue import MID
from .run import ROOT, production_digest

JOBS = ("我最近在找工作", "我已经投了简历", "我收到了面试邀请", "我还在等面试结果",
        "我拿到了offer", "我还在考虑这个offer")
HOME = ("我最近在准备搬家", "我已经找好了房子", "我在打包行李", "我搬进新家了", "我还在整理新家")
FRIEND = ("我和朋友吵架了", "我和朋友道歉了", "我还在等朋友回复", "我和朋友和好了")
CASES = (
    (JOBS, "接着聊上个月的找工作吧"),
    (HOME, "接着聊上个月的搬家吧"),
    (FRIEND[:3], "接着聊上个月和朋友的事吧"),
    (JOBS[:2], "接着聊上个月的求职吧"),
    (JOBS[:4], "接着聊上个月的找工作吧"),
    (HOME[:2], "接着聊上个月的搬家吧"),
    (HOME[:3], "接着聊上个月的搬家吧"),
    (FRIEND, "接着聊上个月和朋友的事吧"),
    (FRIEND[:2], "接着聊上个月和朋友的事吧，先听我说"),
    (JOBS[:3], "接着聊上个月的求职吧，先听我说"),
    (HOME[:4], "接着聊上个月的搬家吧，先听我说"),
    (JOBS[:2] + ("别再问我这件事了",), "我们聊点别的吧"),
)


OTHER = (
    "今天下班早", "我想去看日落", "云太厚了", "回来路上买了本杂志", "有篇专栏写得挺好",
    "明天再看", "今天有风", "阳台的小葱长高了", "晚饭吃饺子", "突然想听歌",
    "音箱没电了", "充一会儿吧", "附近开了个花店", "我买了两枝百合", "花瓶有点矮",
    "明早打算去游泳", "泳镜收好了", "门口放了双拖鞋", "一会儿去睡啦",
)
HOLDOUT = (
    (("我跟朋友闹矛盾了", "我向朋友道了歉"), "接着聊上个月跟朋友的事吧"),
    (("我正在求职", "我投递了简历", "我已经收到面试邀请了"), "接着聊上个月的求职吧"),
    (("我开始找工作了", "我收到了 offer"), "接着聊上个月的找工作吧"),
    (("我开始准备搬家了", "我已经搬进了新家"), "接着聊上个月的搬家吧"),
    (("我在找工作", "我在等待面试消息"), "接着聊上个月的求职吧，先听我说"),
    (("我跟朋友吵了一架", "我跟朋友和好了"), "接着聊上个月跟朋友的事吧，先听我说"),
    (("我最近在准备搬家", "我找到了房子", "我不搬了"), "咱们换个话题吧"),
    (("我最近在找工作", "我同事拿到了offer"), "接着聊上个月的找工作吧"),
)


def corpus(*, holdout: bool, projects: bool, rc: bool, profiles: bool, calendar: bool = False, independent: bool = False) -> tuple:
    if independent:
        if holdout or projects or rc or calendar:
            raise ValueError("independent only combines with profiles")
        return (FRESH_PROFILES, ()) if profiles else (FRESH_PROJECTS, OTHER)
    if calendar:
        if holdout or projects or rc:
            raise ValueError("calendar only combines with profiles")
        return (COMPLEX, ()) if profiles else (CALENDAR, OTHER)
    if rc or profiles:
        if projects or (rc and profiles):
            raise ValueError("choose a single RC suite")
        if holdout:
            return (PROFILE_HOLDOUT, ()) if profiles else (PROJECT_HOLDOUT, OTHER)
        return (PROFILES, ()) if profiles else (RC_CASES, OTHER)
    return ((UNSEEN if projects else HOLDOUT, OTHER) if holdout
            else (PROJECTS if projects else CASES, MID))


def _profile(host, fixture, fact: str) -> None:
    key = "profile"
    if fact != "我叫林海":
        key = "root"
        host.db.sources.append_sources([fixture.Source(
            key, key, host.session, "speaker", "user", fact, host.original.at,
        )])
        root = fixture.make("memory", {"level": "fact", "text": "用户" + fact[1:]}, id=key,
                            subject_id="speaker", said_by="speaker", scope="private",
                            lineage=fixture.Lineage(sources=(key,)))
        host.db.artifacts.commit(root, expected_revision=0, op="create", source_ids=(key,))
    host._extend("photo", key)
    host._extend("trip", "photo", "去过厦门")


async def evaluate(fixture, client, index, cases, middle) -> dict:
    series, last = cases[index]
    async with AsyncExitStack() as stack:
        profile = cases is PROFILES or cases is PROFILE_HOLDOUT or cases is COMPLEX or cases is FRESH_PROFILES
        host = fixture.DialogueCorrectionTest() if profile else fixture.fixture.FollowupTest()
        host.addCleanup = stack.callback
        host.addAsyncCleanup = stack.push_async_callback
        await host.asyncSetUp()
        host.plugin.cfg["proactive_enabled"] = False
        if profile:
            _profile(host, fixture, series[0])
            series = ()
        start = host.now
        history = []
        for i, text in enumerate((*series, *middle, last)):
            final = i == len(series) + len(middle)
            # Fixture starts mid-January. The third update is already in February.
            offset = (20 * 86400 + (i - 2) * 21600 if (cases is CALENDAR or cases is FRESH_PROJECTS) and i >= 2 else i * 36000)
            host.now = start + (30 * 86400 if final else offset)
            if index >= 2 and not final:
                await host.accept(text)
                continue
            event, request = await dialogue.inject(host, fixture, text)
            answer = await dialogue.reply(host, replace(client, history=tuple(history[-6:])),
                                          event, replace(request, temperature=0, max_tokens=96))
            if not answer:
                raise RuntimeError(f"incomplete local response for case {index} at turn {i}")
            history.append((text, answer))
        if host.sent or host.provider.await_count:
            raise RuntimeError("unexpected external activity")
        return {"id": index, "turns": len(history), "cue": dialogue.NOTE in request.system_prompt,
                "answer": history[-1][1]}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=ROOT)
    parser.add_argument("--base-url", required=True)
    parser.add_argument("--model", required=True)
    parser.add_argument("--holdout", action="store_true")
    parser.add_argument("--projects", action="store_true")
    parser.add_argument("--rc", action="store_true")
    parser.add_argument("--profiles", action="store_true")
    parser.add_argument("--calendar", action="store_true")
    parser.add_argument("--independent", action="store_true")
    args = parser.parse_args()
    cases, middle = corpus(holdout=args.holdout, projects=args.projects, rc=args.rc, profiles=args.profiles,
                           calendar=args.calendar, independent=args.independent)
    repo = args.repo.resolve()
    sys.path.insert(0, str(repo / "tests"))
    import test_dialogue_correction_integration as fixture
    if not Path(inspect.getfile(fixture.fixture.AstrBotPlugin.start)).resolve().is_relative_to(repo):
        raise RuntimeError("mixed revisions")
    client = LocalChat(args.base_url, "", args.model, timeout=120)
    print(json.dumps({"model": args.model, "production": production_digest(repo),
                      "corpus": hashlib.sha256(repr((middle, cases)).encode()).hexdigest()}), flush=True)
    for i in range(len(cases)):
        print(json.dumps(asyncio.run(evaluate(fixture, client, i, cases, middle)), ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
