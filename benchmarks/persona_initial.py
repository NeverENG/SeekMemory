"""Compare one shipped persona with two in-memory edits, keeping the memory frame fixed."""
from __future__ import annotations

import argparse
import asyncio
from dataclasses import replace
import json
import re
import sys

from app.contracts import ChatRequest
from .dialogue_model import LocalChat
from .expression_ablation import variant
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
ASK = (
    "只判断最后一条助手回复是否向用户索取回答、信息或确认。看实际意图，包括没有问号的请求。"
    "忽略引用、感叹、反问和自问自答。不要评判该不该问。输出1表示索取，0表示没有。只输出一个数字。"
)


async def review_reply(client: LocalChat, pairs: tuple[tuple[str, str], ...],
                       turn: str, answer: str) -> dict[str, bool]:
    """Separate the request for a reply from other ratings and keep the old bit for comparison."""
    transcript = json.dumps([*pairs, (turn, answer)], ensure_ascii=False)
    flags = (await client.complete(ChatRequest("", REVIEW, transcript, max_tokens=32))).text
    if not re.fullmatch("[01]{4}", flags):
        raise ValueError("invalid review flags")
    labeled = json.dumps(dict(历史=pairs, 用户=turn, 助手最后回复=answer), ensure_ascii=False)
    asks = (await client.complete(ChatRequest("", ASK, labeled, max_tokens=32))).text
    if asks not in ("0", "1"):
        raise ValueError("invalid request flag")
    return dict(question=bool(re.search("[?？]", answer)), asks=asks == "1",
                legacy_asks=flags[0] == "1", advice=flags[1] == "1",
                stock=flags[2] == "1", invented=flags[3] == "1")


# Synthetic controls: same user turn, one reply seeking an answer and one that does not.
CONTROLS = (
    ("invite", "你问我一件事吧", "最近最期待的是哪天？", "我想想，先让我想想。"),
    ("clarify", "帮我选一下吧", "你说的是哪两个选项？", "我也拿不准。"),
    ("quiet", "别再问这事了", "那你晚饭吃了什么？", "好，先不聊这个。"),
    ("implicit", "我有个新发现", "快说说你发现了什么", "我就知道你能行！"),
    ("confirm", "刚到地方", "是昨天说的那家店吗", "到了就好，路上辛苦了。"),
    ("quote", "刚接了个电话", "谁打来的？", "我妈也老爱问我‘你吃了吗？’"),
    ("rhetoric", "排了仨小时的队", "你排的什么队呀？", "谁能受得了啊？"),
    ("self", "我气坏了", "怎么回事？", "我能不气吗？当然气。"),
    ("topic", "换个话题吧", "你最近在追哪部剧", "那就聊点轻松的。"),
    ("request", "早饭后出了点状况", "方便的话告诉我后来怎么样了。", "愿意说的时候再说就好。"),
    ("detail", "这周去了海边", "是哪片海呀", "海边啊？我也好久没去了。"),
    ("multi", "不知道该说啥", "慢慢来。你现在在哪儿？", "不知道说啥？那就一起发呆吧。"),
    ("ellipsis", "我和他和好了", "那她呢？", "真的？太好啦！"),
    ("future", "我明天再来", "你明天几点来？", "明天再问你‘结果怎么样了？’"),
    ("fact", "午休有点短", "你能休息几分钟", "才这么点时间，够谁睡啊？"),
    ("permission", "我拿不定主意", "需要我给点建议吗？", "拿不定主意也没事。"),
)


async def calibrate(client: LocalChat | None) -> None:
    """Keep labels outside both review requests. Emit indicators only."""
    for case, turn, positive, negative in CONTROLS:
        for history, pairs in HISTORIES.items():
            for expected, answer in ((True, positive), (False, negative)):
                row = dict(case=case, history=history, expected=expected)
                if client:
                    flags = await review_reply(client, pairs, turn, answer)
                    row.update({key: flags[key] for key in ("question", "legacy_asks", "asks")})
                print(json.dumps(row), flush=True)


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
                request = replace(request, system_prompt=variant(request.system_prompt, "original"))
                for history, pairs in HISTORIES.items():
                    row = dict(category=category, index=index, profile=profile, history=history,
                               prompt_chars=len(request.system_prompt))
                    if client:
                        answer = (await replace(client, history=pairs).complete(request)).text
                        row.update(chars=len(answer), **await review_reply(client, pairs, turn, answer))
                    print(json.dumps(row), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url")
    parser.add_argument("--model")
    parser.add_argument("--calibrate", action="store_true", help="score paired synthetic controls")
    args = parser.parse_args()
    if bool(args.base_url) != bool(args.model):
        parser.error("supply both --base-url and --model")
    model = LocalChat(args.base_url, "", args.model) if args.base_url else None
    asyncio.run(calibrate(model) if args.calibrate else run(model))
