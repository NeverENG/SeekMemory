"""Compare requests for silence and explicit question invitations using synthetic dialogue."""
from __future__ import annotations

import argparse
import asyncio
from dataclasses import replace
import json
import sys
import unicodedata

from .dialogue_model import LocalChat
from .expression_ablation import FRAMES, variant
from .persona_initial import review_reply
from .persona_rhythm import HISTORIES, PACKS, TURNS, prepare
from .run import ROOT


CASES = {
    "stop": (*TURNS["stop"], "别问我", "不想再聊细节了，别问了"),
    "invite": ("问我一个问题吧", "我想继续聊，你问我吧"),
}
CUE = "\n对方明确希望停止追问。简短回应，不提问、不换话题。"


def reply_shape(answer: str, seen: dict[str, int]) -> dict[str, int]:
    """Count exact normalized matches within one condition. Never emit reply text."""
    key = "".join(c for c in unicodedata.normalize("NFKC", answer).casefold() if c.isalnum())
    if key:
        seen[key] = seen.get(key, 0) + 1
    return {"length": len(key), "occurrence": seen.get(key, 0)}


async def run(client: LocalChat | None) -> None:
    sys.path.insert(0, str(ROOT / "tests"))
    import test_dialogue_correction_integration as fixture

    for pack in PACKS:
        seed = json.loads((ROOT / "persona_seeds" / pack / "persona.json").read_text(encoding="utf-8"))
        for category, turns in CASES.items():
            requests = [await prepare(fixture, seed, turn) for turn in turns]
            # The extra cue is an oracle control, never applied to invitations.
            modes = (*FRAMES, "cue") if category == "stop" else tuple(FRAMES)
            for history, pairs in HISTORIES.items():
                for mode in modes:
                    seen: dict[str, int] = {}
                    for index, (turn, request) in enumerate(zip(turns, requests)):
                        prompt = (variant(request.system_prompt, "original") + CUE if mode == "cue"
                                  else variant(request.system_prompt, mode))
                        row = dict(pack=pack, category=category, index=index, history=history,
                                   variant=mode, prompt_chars=len(prompt))
                        if client:
                            model = replace(client, history=pairs)
                            answer = (await model.complete(replace(request, system_prompt=prompt))).text
                            row.update(reply_shape(answer, seen))
                            row.update(await review_reply(client, pairs, turn, answer))
                        print(json.dumps(row), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url")
    parser.add_argument("--model")
    args = parser.parse_args()
    if bool(args.base_url) != bool(args.model):
        parser.error("supply both --base-url and --model")
    asyncio.run(run(LocalChat(args.base_url, "", args.model) if args.base_url else None))
