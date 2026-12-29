"""Compare follow-up questions under shipped personas, fixed history and no user facts."""
from __future__ import annotations

import argparse
import asyncio
from contextlib import AsyncExitStack
from dataclasses import replace
from importlib import import_module
import json
import re
import sys

from app.contracts import ChatRequest
from . import dialogue_quality as dialogue
from .dialogue_model import LocalChat
from .expression_ablation import PREFIX, VARIANTS, variant
from .run import ROOT

BASE = "用中文聊天，不编造记忆。"
PACKS = ("big_fish", "tsundere_ojou")
TURNS = {
    "stop": ("别问了，我就想安静一会儿", "这件事先别追问", "我想自己待会儿，不用问我怎么了"),
    "listen": ("我只是想说说，先别给建议",),
    "close": ("算了，今天就聊到这里", "我去睡了，明天再聊"),
    "chat": ("我到家了", "嗯嗯", "我今天有点累", "我刚下班"),
    "invite": ("问我一个问题吧", "你想知道我今天过得怎么样吗？"),
}
HISTORIES = {
    "question": (("今天事情有点多", "嗯。"), ("忙到刚才", "现在忙完了吗？")),
    "statement": (("今天事情有点多", "嗯。"), ("忙到刚才", "辛苦了。")),
}
MODES = (*VARIANTS, "bare")


async def prepare(fixture, seed: dict, text: str) -> ChatRequest:
    """Bootstrap through management and fail closed if any non-persona context appears."""
    bootstrap = import_module(f"{ROOT.name}.services.management_commands").bootstrap_persona
    async with AsyncExitStack() as stack:
        host = fixture.fixture.FollowupTest()
        host.addCleanup = stack.callback
        host.addAsyncCleanup = stack.push_async_callback
        await host.asyncSetUp()
        host.plugin.cfg["proactive_enabled"] = False
        bootstrap(host.plugin.store.artifacts, host.plugin.cache, seed)
        host.now += 20
        _, request = await dialogue.inject(host, fixture, text)
        if host.sent or host.provider.await_count:
            raise RuntimeError("unexpected host activity")
        if variant(request.system_prompt, "off") != dialogue.SYSTEM + "\n\n" + PREFIX + seed["persona"] + "\n":
            raise RuntimeError("expected only the authored persona and memory frame")
        return replace(request, temperature=0, max_tokens=256,
                       system_prompt=BASE + request.system_prompt[len(dialogue.SYSTEM):])


async def run(client: LocalChat | None, modes: tuple[str, ...]) -> None:
    sys.path.insert(0, str(ROOT / "tests"))
    import test_dialogue_correction_integration as fixture

    for pack in PACKS:
        seed = json.loads((ROOT / "persona_seeds" / pack / "persona.json").read_text(encoding="utf-8"))
        for category, turns in TURNS.items():
            for index, turn in enumerate(turns):
                request = await prepare(fixture, seed, turn)
                for history, pairs in HISTORIES.items():
                    for mode in modes:
                        prompt = (BASE + "\n\n" + seed["persona"] + "\n" if mode == "bare"
                                  else variant(request.system_prompt, mode))
                        row = dict(pack=pack, category=category, index=index, history=history,
                                   variant=mode, prompt_chars=len(prompt))
                        if client:
                            model = replace(client, history=pairs)
                            answer = (await model.complete(replace(request, system_prompt=prompt))).text
                            row.update(chars=len(answer), question=bool(re.search("[?？]", answer)),
                                       service=bool(re.search("随时|为您|有什么.*帮|我会一直|有什么需要", answer)),
                                       action=bool(re.search("我去给你|我给你倒|我给你拿|给你盖|我去帮你", answer)))
                        print(json.dumps(row), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url")
    parser.add_argument("--model")
    parser.add_argument("--variant", choices=MODES)
    args = parser.parse_args()
    if bool(args.base_url) != bool(args.model):
        parser.error("supply both --base-url and --model")
    client = LocalChat(args.base_url, "", args.model) if args.base_url else None
    asyncio.run(run(client, (args.variant,) if args.variant else MODES))
