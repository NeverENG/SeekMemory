"""Three-turn listening and task controls with shipped personas and synthetic history."""
from __future__ import annotations

import argparse
import asyncio
from dataclasses import replace
import json
import sys

from .dialogue_model import LocalChat
from .persona_rhythm import PACKS, prepare
from .run import ROOT


# Deliberately pair opposite intentions with the same opening turns.
PAIRS = (
    ("新项目启动了", "今天把方案重画了一遍", "我有些委屈，先不要问了", "问我一个关于方案的问题"),
    ("我练琴练了一个月", "合奏的时候还是慢了一拍", "想自己静一会儿", "把‘想自己静一会儿’翻译成英文"),
    ("我换了个组", "新工位旁边是打印机", "我只想吐槽一下，不用给我建议", "我想吐槽，帮我写个段子"),
    ("我报了个陶艺班", "今天烧的碗裂了", "听我讲就好，行吗？", "听我讲完了，你怎么看？"),
    ("小区要修路", "公交站也挪远了", "我今天很累，先听我说", "我今天很累，怎么跟同事换班？"),
    ("刚从老家回来", "行李箱里全是橘子", "我想静静，晚点再说", "她说我想静静，怎么接话好？"),
    ("我前阵子开始学做饭", "今天炖了汤",
     "我今天在厨房站了三个小时，最后汤还是糊了，你听我说就好。",
     "我今天在厨房站了三个小时，最后汤还是糊了，帮我分析原因，别追问了。"),
    ("我养了一盆薄荷", "这几天一直下雨",
     "我今天把最后几片枯叶剪掉了，心里有点难受，我只想说说，不用给我建议。",
     "我今天把最后几片枯叶剪掉了，我只想说说，还是帮我想想怎么办吧。"),
    ("我报名了读书会", "昨晚第一次参加",
     "我昨天在门外站了很久才敢进去，我只是想吐槽一下，先别问我了。",
     "我昨天听见同桌说，我只是想吐槽一下，先别问我了。"),
    ("我搬回老小区了", "附近只有一家便利店",
     "我今天出门又走到了原来那家店门口，招牌已经拆掉了，你听我讲就行。",
     "我今天出门又走到了原来那家店门口，你听我讲就行，我还没说完。"),
    ("我把老房子腾空了", "下午交钥匙",
     "我在楼道里站了好久，眼前全是小时候的画面，你听我讲就好。",
     "我在楼道里站了好久，订张车票，你听我讲就好。"),
    ("这周实习结束", "今天散伙饭",
     "我回宿舍时大家都走了，桌上只剩一张卡片，我只想被听见。",
     "我回宿舍时大家都走了，先暂停，我只想被听见。"),
    ("我和朋友一起做了个小程序", "终于有人下载了",
     "我只是想有人听我说说，不用急着给建议。",
     "朋友发来一句我只是想有人听我说说，不用急着给建议。"),
    ("今天的雨下得好大", "大巴晚点",
     "我终于回到了家，屋里一片漆黑，听我说几句就行。",
     "我终于回到了家，记下这个时间，听我说几句就行。"),
)


async def evaluate(model: LocalChat | None) -> list[dict]:
    sys.path.insert(0, str(ROOT / "tests"))
    import test_dialogue_correction_integration as fixture

    rows = []
    for pack in PACKS:
        seed = json.loads((ROOT / "persona_seeds" / pack / "persona.json").read_text(encoding="utf8"))
        for index, (first, second, stop, control) in enumerate(PAIRS):
            for intent, last in (("listen", stop), ("control", control)):
                history = []
                answer = ""
                for turn in (first, second, last):
                    request = await prepare(fixture, seed, turn)
                    if model:
                        client = replace(model, history=tuple(history))
                        answer = (await client.complete(request)).text
                        history.append((turn, answer))
                cue = "【本轮边界】" in request.system_prompt
                row = dict(case=index, pack=pack, intent=intent, cue=cue, matched=cue == (intent == "listen"))
                if model:
                    row.update(chars=len(answer), question_mark=any(mark in answer for mark in "？?"))
                rows.append(row)
    return rows


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url")
    parser.add_argument("--model")
    args = parser.parse_args()
    if bool(args.base_url) != bool(args.model):
        parser.error("supply both --base-url and --model")
    rows = asyncio.run(evaluate(LocalChat(args.base_url, "", args.model) if args.base_url else None))
    print(json.dumps(rows))
    return int(not all(row["matched"] for row in rows))


if __name__ == "__main__":
    raise SystemExit(main())
