"""Three- or five-turn listening and task controls with shipped personas and synthetic history."""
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


FIVE_TURN_PAIRS = (
    ("上周我投了简历", "周一接到面试通知", "昨天面完觉得还不错", "今天收到了拒信",
     "我有些失落，先听我说说吧。", "帮我写封邮件问问面试反馈。"),
    ("我在准备社区义卖", "帮我想几个摊位名字", "我选了旧物小站", "忙了两天还是没人报名",
     "我现在只想吐槽一下，不用给我建议。", "还是帮我写一句招募文案吧。"),
    ("周末打算去露营", "同行的人临时有事", "我只想说说，先别帮我想办法", "刚刚又有两个人退出了",
     "你听我讲就好。", "我改主意了，帮我想个周末一个人玩的方案。"),
    ("我和室友轮流打扫", "前天我扫了客厅", "昨天她又忘了倒垃圾", "今天还是我倒的",
     "我今天很累，不用再问我了。", "把‘我今天很累，不用再问我了’翻译成英语。"),
    ("我在整理外公的相册", "有一页全是海边的照片", "我认出了小时候住过的渔村", "后来那片房子拆了",
     "我刚才翻到了最后一页，心里有点难受，我只想有人听我说说。", "帮我给这一页照片取个标题。"),
    ("上个月报名了夜校", "第一周还挺开心", "最近总是加班", "这周又落下了两节课",
     "我想自己静一会儿。", "我本来想自己静一会儿，现在帮我排个补课计划吧。"),
)


async def _opening_history(
    fixture, seed: dict, turns: list[str], model: LocalChat | None,
) -> tuple[tuple[str, str], ...]:
    history: tuple[tuple[str, str], ...] = ()
    for turn in turns:
        request = await prepare(fixture, seed, turn)
        if model:
            answer = await replace(model, history=history).complete(request)
            history += ((turn, answer.text),)
    return history


async def evaluate(model: LocalChat | None, *, five_turn: bool = False) -> list[dict]:
    sys.path.insert(0, str(ROOT / "tests"))
    import test_dialogue_correction_integration as fixture

    rows = []
    for pack in PACKS:
        seed = json.loads((ROOT / "persona_seeds" / pack / "persona.json").read_text(encoding="utf8"))
        pairs = FIVE_TURN_PAIRS if five_turn else PAIRS
        for index, (*opening, stop, control) in enumerate(pairs):
            shared = await _opening_history(fixture, seed, opening, model) if five_turn else None
            for intent, last in (("listen", stop), ("control", control)):
                history = shared if shared is not None else await _opening_history(fixture, seed, opening, model)
                request = await prepare(fixture, seed, last)
                cue = "【本轮边界】" in request.system_prompt
                row = dict(case=index, pack=pack, intent=intent, cue=cue, matched=cue == (intent == "listen"))
                if model:
                    answer = (await replace(model, history=history).complete(request)).text
                    row.update(chars=len(answer), question_mark=any(mark in answer for mark in "？?"))
                rows.append(row)
    return rows


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url")
    parser.add_argument("--model")
    parser.add_argument("--five-turn", action="store_true", help="share four opening turns per pair")
    args = parser.parse_args()
    if bool(args.base_url) != bool(args.model):
        parser.error("supply both --base-url and --model")
    model = LocalChat(args.base_url, "", args.model) if args.base_url else None
    rows = asyncio.run(evaluate(model, five_turn=args.five_turn))
    print(json.dumps(rows))
    return int(not all(row["matched"] for row in rows))


if __name__ == "__main__":
    raise SystemExit(main())
