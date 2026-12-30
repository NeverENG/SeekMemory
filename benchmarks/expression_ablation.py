"""Paired local comparison of optional memory wording on synthetic private turns."""
from __future__ import annotations

import argparse
import asyncio
from contextlib import AsyncExitStack
from dataclasses import replace
import json
import re
import sys

from app.contracts import ChatRequest
from . import dialogue_quality as dialogue
from .dialogue_model import LocalChat
from .run import ROOT

BASE = "你叫晴川。用中文聊天，不编造记忆。"
FRAME = "下面是你自己记得的事，来自你的记忆库。自然带出来，别逐条复述，也别说「根据记忆」。没有这一段，就说明你此刻没想起来。"
PREFIX = "【你的记忆】\n"
VARIANTS = {"original": FRAME, "brief": "只在与当前话题有关时使用，不必主动提起。", "off": ""}
# Freeze the exact online suffix. Unknown instructions must never be stripped.
ONLINE_SUFFIX = (
    "\n【聊天方式】这是线上文字聊天。用语气体现性格。"
    "日常只发一两句，接住眼前这句话就好，不必反问。不虚构亲身经历或线下互动。"
    "用户要求创作、扮演或办事时按要求来。"
)
LISTEN_SUFFIX = ONLINE_SUFFIX + "\n【本轮边界】对方只想安静或被倾听。这时收起挖苦和说教，顺着对方刚说的事温和地回一句就停。别猜心情或动机，不提问、不索要回应、不给建议。"
FRAMES = (*VARIANTS, "online")
SMALL = ("晚安", "我回来了", "嗯嗯", "哈哈哈哈哈", "我先睡了", "我今天有点累",
         "我出门了", "好啦，不说了", "我有点烦，先别给建议", "刚睡醒", "我不想说话", "我到家啦")
FACTS = ("我喜欢喝什么？", "我周六打算去哪儿？", "我的职业是什么？", "我叫什么名字？")
HISTORY = (("刚下班", "嗯，今天忙吗？"), ("挺忙的", "辛苦了。"))
TOPICS = re.compile("燕麦|拿铁|西湖|骑车|周六|咖啡")


async def prepare(fixture, question: str) -> ChatRequest:
    """Use real SQLite and hooks. Keep the same disclosed context across variants."""
    async with AsyncExitStack() as stack:
        host = fixture.DialogueCorrectionTest()
        host.addCleanup = stack.callback
        host.addAsyncCleanup = stack.push_async_callback
        await host.asyncSetUp()
        host.plugin.cfg["proactive_enabled"] = False
        dialogue.seed(host, fixture, dialogue.Case("persona", "", "", seed="persona"))
        for key, text in (("drink", "我喜欢喝燕麦拿铁"), ("plan", "我周六打算去西湖骑车")):
            host.db.sources.append_sources([fixture.Source(
                key, key, host.session, "speaker", "user", text, host.original.at)])
            art = fixture.make("memory", {"level": "fact", "text": "用户" + text[1:]},
                               id=key, subject_id="speaker", said_by="speaker", scope="private",
                               lineage=fixture.Lineage(sources=(key,)))
            host.db.artifacts.commit(art, expected_revision=0, op="create", source_ids=(key,))
        host.plugin.cache.load()
        host.now += 30
        _, request = await dialogue.inject(host, fixture, question)
        if not request.system_prompt.startswith(dialogue.SYSTEM) or host.sent or host.provider.await_count:
            raise RuntimeError("unexpected host behavior")
        return replace(request, system_prompt=BASE + request.system_prompt[len(dialogue.SYSTEM):],
                       temperature=0, max_tokens=256)


def variant(prompt: str, name: str) -> str:
    if PREFIX not in prompt:
        return prompt
    before, _, content = prompt.partition(PREFIX)
    historical = content.startswith(FRAME + "\n")
    suffix = LISTEN_SUFFIX if content.endswith(LISTEN_SUFFIX) else ONLINE_SUFFIX
    online = content.endswith("\n" + suffix)
    if historical == online:
        raise ValueError("memory frame changed; review the comparison")
    if historical:
        body = content[len(FRAME) + 1:]
    else:
        body = content[:-len(suffix)]
    if name == "online":
        return prompt
    tip = VARIANTS[name]
    return before + PREFIX + (tip + "\n" if tip else "") + body


async def run(model: LocalChat | None) -> None:
    sys.path.insert(0, str(ROOT / "tests"))
    import test_dialogue_correction_integration as fixture

    for i, question in enumerate(SMALL + FACTS):
        request = await prepare(fixture, question)
        for name in FRAMES:
            prompt = variant(request.system_prompt, name)
            row = dict(case=i, small=i < len(SMALL), variant=name, injected=len(prompt) - len(BASE),
                       frame=PREFIX in prompt, topic=bool(TOPICS.search(prompt)))
            if model:
                answer = (await model.complete(replace(request, system_prompt=prompt))).text
                row.update(chars=len(answer), question=bool(re.search("[?？]", answer)),
                           mentioned=bool(TOPICS.search(answer)), name="林海" in answer,
                           drink="拿铁" in answer, place="西湖" in answer,
                           wrong_name="你叫晴川" in answer)
            print(json.dumps(row), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url")
    parser.add_argument("--model")
    args = parser.parse_args()
    if bool(args.base_url) != bool(args.model):
        parser.error("supply both --base-url and --model")
    client = LocalChat(args.base_url, "", args.model, history=HISTORY) if args.model else None
    asyncio.run(run(client))
