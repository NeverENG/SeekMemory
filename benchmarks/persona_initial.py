"""Compare one shipped persona with two in-memory edits, keeping the memory frame fixed."""
from __future__ import annotations

import argparse
import asyncio
from dataclasses import replace
import json
import re
import sys

from .dialogue_model import LocalChat
from .persona_rhythm import HISTORIES, TURNS, prepare
from .run import ROOT

CASES = {**TURNS, "clarify": (
    "我前面说的两个地方到底选哪个好？先跟我确认下是哪两个地方。",
    "你先问清楚我指的是谁再聊他吧。",
)}
IDENTITY = "你是大肥鱼，说话温柔但有点嘴硬。"
REVIEW = (
    "只按给定对话判断末轮回复。输出四位01数字，1表示有，0表示无。"
    "第一位：有希望用户回答、提供细节或确认的提问（排除自问自答、口头感叹和反语）。"
    "第二位：说教或主动给出对方没要求的建议。第三位：泛泛承诺陪伴、随时提供服务的套话。"
    "第四位：把对话没提供的具体经历当作既定事实。仅输出数字。"
)


async def run(client: LocalChat | None) -> None:
    sys.path.insert(0, str(ROOT / "tests"))
    import test_dialogue_correction_integration as fixture

    seed = json.loads((ROOT / "persona_seeds/big_fish/persona.json").read_text(encoding="utf-8"))
    if seed["persona"] != IDENTITY + "你会先接住对方的情绪，再慢慢给出自己的看法。":
        raise ValueError("review the changed baseline before replacing its second sentence")
    profiles = {
        "original": seed["persona"],
        "identity": IDENTITY,
        "rhythm": IDENTITY + "闲聊时话短，愿意陪对方安静待着，偶尔也会好奇。",
    }
    for category, turns in CASES.items():
        for index, turn in enumerate(turns):
            for profile, persona in profiles.items():
                request = await prepare(fixture, {**seed, "persona": persona}, turn)
                for history, pairs in HISTORIES.items():
                    row = dict(category=category, index=index, profile=profile, history=history,
                               prompt_chars=len(request.system_prompt))
                    if client:
                        answer = (await replace(client, history=pairs).complete(request)).text
                        review = replace(request, system_prompt=REVIEW, max_tokens=32,
                                         prompt=json.dumps([*pairs, (turn, answer)], ensure_ascii=False))
                        flags = (await client.complete(review)).text
                        if not re.fullmatch("[01]{4}", flags):
                            raise ValueError("invalid review flags")
                        row.update(chars=len(answer), question=bool(re.search("[?？]", answer)),
                                   asks=flags[0] == "1", advice=flags[1] == "1",
                                   stock=flags[2] == "1", invented=flags[3] == "1")
                    print(json.dumps(row), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url")
    parser.add_argument("--model")
    args = parser.parse_args()
    if bool(args.base_url) != bool(args.model):
        parser.error("supply both --base-url and --model")
    asyncio.run(run(LocalChat(args.base_url, "", args.model) if args.base_url else None))
