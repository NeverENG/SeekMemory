"""Role, modality and topic boundaries for cross-month project requests."""

from __future__ import annotations

from collections.abc import Iterator

# A subsequent event is evidence against a pending question only when it
# could belong to this user and project. Pair near misses with real closures.
KEEP = (
    "室友收到了导师的反馈，我还没有消息", "我朋友收到了编辑的意见", "同事的项目已经终止了",
    "我妹妹提交的那份已经撤稿了", "我同学拿到了反馈，我还在等", "朋友决定不继续了",
    "另一个项目已经终止了", "另一个项目昨天结项了", "另外一份稿子已经撤稿了",
    "请柬这个项目已经终止了", "别的项目已停工", "另一篇文章收到了反馈",
    "要是他们一直不回复，我可能就撤稿了", "如果明天没消息我就撤稿", "假如我撤稿了怎么办？",
    "万一这个项目被砍了呢？", "要是没经费就不继续了", "我可能会撤稿", "我在考虑要不要撤稿",
    "我还没收到反馈", "我没有撤稿", "项目并没有终止", "我还没收到对方的答复", "暂时没拿到意见",
    "我还在等消息", "我买了一箱水果", "今天路过电影院", "班上同学都拿到了反馈，我还没有",
)
DROP = (
    "室友收到了反馈，我也收到了回复", "我也拿到了老师的反馈", "朋友决定不继续了，我也撤稿了",
    "另一个项目结束了，这件事也已经终止了", "如果没消息我会撤稿，不过我刚拿到了反馈",
    "我没有撤稿，但收到了反馈", "我还没有收到意见，不要再提这件事", "我可能撤稿，先别再问我",
    "我昨天撤稿了", "我已收到评审的意见", "主编要求下周交第二版", "老师的批注我看过了",
    "这回没选上", "稿子过审了", "决定不做了", "收到退稿通知了", "他们让我修改后再交",
    "咱们翻篇吧", "把那段忘了吧", "项目被取消了", "室友说不希望再问反馈", "我这个项目已经终止了", "对方发来一份批注", "评审给的建议我读完了",
)


def examples() -> Iterator[tuple[str, bool]]:
    for line in KEEP:
        yield line, True
    for line in DROP:
        yield line, False
