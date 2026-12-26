"""One-shot transfer check with 12 positive and 12 abstention cases.

单次外推检查。先固定样本，报告新旧实现的结果，不用于选择参数。
Run python -m benchmarks.recall_audit --repo .
"""

from __future__ import annotations

from .recall_quality import run
from .recall_quality_cases import Fact, Probe


def audit() -> list[Probe]:
    """Evaluate four equally sized groups of independent conversations."""
    rows = []
    for question, answer, value, distractor, other in (
        ("还记得我叫啥名儿不？", "她叫严晓荷", "严晓荷", "最近在追一部喜剧", "喜剧"),
        ("我老家是哪里的，你没忘吧？", "我老家在蚌埠", "蚌埠", "今年在厦门过年", "厦门"),
        ("你跟人介绍我，会说我是做什么的？", "我在书店做店长", "店长", "我业余爱做模型", "模型"),
        ("我上次体检约在周几来着？", "上次体检约在星期二", "星期二", "钢琴课改到周日", "周日"),
        ("还记得我最喜欢吃的水果吗？", "最喜欢吃的水果是山竹", "山竹", "我正在学骑马", "骑马"),
        ("我的生日是几月几号？", "我的生日是四月十一日", "四月十一日", "我去年年底搬家了", "搬家"),
    ):
        rows.append(Probe("question", question, Fact(answer, value), (Fact(distractor, other),)))

    for question, first, value, second, other in (
        ("我有几个兄弟姐妹啊？", "我常常陪表哥爬山", "表哥", "我大学在东北念书", "东北"),
        ("你还记得我叫什么嘛？", "我把扫地机器人叫作团团", "团团", "我上周考完驾照了", "驾照"),
        ("知道我的老家在哪个省吗？", "我在河南上班", "河南", "去年去过广西", "广西"),
        ("我现在靠啥挣钱？", "我一直想当木匠", "木匠", "我平时骑电瓶车", "电瓶车"),
        ("我明天几点起床？", "昨天早上七点起床", "七点", "明天要带伞", "带伞"),
        ("我爱喝什么口味的奶茶？", "我喜欢椰子味的冰淇淋", "椰子味", "我新买了个水杯", "水杯"),
    ):
        rows.append(Probe("abstain", question, None, (Fact(first, value), Fact(second, other))))

    for question, first, value, second, other in (
        ("我户口本上的名字叫什么？", "户口本上的名字是纪山", "纪山", "户口本上的名字是潘平", "潘平"),
        ("我到底是哪儿人呀？", "我是日照人", "日照", "我是潮州人", "潮州"),
        ("我的全职工作是啥来着？", "唯一的全职工作是电工", "电工", "唯一的全职工作是厨师", "厨师"),
        ("我上次说我生日是哪天？", "我生日是六月初一", "六月初一", "我生日是八月初三", "八月初三"),
        ("我的籍贯要写哪个省？", "籍贯是湖北", "湖北", "籍贯是四川", "四川"),
        ("你知道我的本名吗？", "我的本名是白秦", "白秦", "我的本名是侯飞", "侯飞"),
    ):
        rows.append(Probe("conflict", question, None, (Fact(first, value), Fact(second, other))))

    for question, first, value, second, other in (
        ("我的名字到底是哪两个字？", "我叫朱晴", "朱晴", "上次打错了，我叫朱清", "朱清"),
        ("我现在是干哪一行的？", "我从事物流运输", "物流运输", "我已经转行，现在从事服装设计", "服装设计"),
        ("我家乡是哪儿来着？", "我的家乡是杭州", "杭州", "之前口误，我的家乡是湖州", "湖州"),
        ("这周聚餐最后定在哪天？", "这周聚餐定在周四", "周四", "这周聚餐改到周五了", "周五"),
        ("我签收快递该写谁的名字？", "快递收件人是罗霞", "罗霞", "快递收件人换成黄慧了", "黄慧"),
        ("你再说说我叫什么名字呀？", "我叫许辰", "许辰", "更正一下，我叫许晨", "许晨"),
    ):
        prior = Fact(first, value, at="2026-10-29T17:20:00")
        rows.append(Probe("correction", question, Fact(second, other), (prior,)))
    return rows


if __name__ == "__main__":
    run(audit())
