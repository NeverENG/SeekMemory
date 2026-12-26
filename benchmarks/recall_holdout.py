"""Independent synthetic questions for one-time evaluation of recall changes.

不参与开发集调参。运行 python -m benchmarks.recall_holdout --repo .
"""

from __future__ import annotations

from .recall_quality import run
from .recall_quality_cases import Fact, Probe


def holdout() -> list[Probe]:
    """Use fresh wording, entities and distractors for each independent conversation."""
    rows = []
    for group, question, text, value, noise, distractor in (
        ("name", "咱们聊了这么久，你还知道我叫什么不", "我叫柯南星", "柯南星", "猫咪叫芝麻", "芝麻"),
        ("name", "我的全名还能想起来吗？", "他的全名是于若松", "于若松", "朋友名字是岳青", "岳青"),
        ("name", "上次留给你的姓名是啥来着？", "她的姓名是莫雅兰", "莫雅兰", "社团叫青苗", "青苗"),
        ("name", "平常大家都怎么叫我呀？", "大家平常叫他老辛", "老辛", "经常在周末做面包", "面包"),
        ("job", "还记得我的工作是做啥的么？", "她在宠物医院做兽医", "兽医", "读过机械工程专业", "机械工程"),
        ("job", "我现在干的是什么活儿？", "他从事仓库管理", "仓库管理", "喜欢登山", "登山"),
        ("job", "我是什么职业呀，考考你", "他是一名地质工程师", "地质工程师", "他在学简单的木工", "木工"),
        ("job", "能说说我目前的岗位吗？", "她的岗位是审计专员", "审计专员", "她热爱帆船运动", "帆船"),
        ("origin", "你还记得我是哪儿的人吗？", "他是丽水人", "丽水", "他如今定居重庆", "重庆"),
        ("origin", "我的老家是哪个城市呀？", "她老家在泉州", "泉州", "住在西安城北", "西安"),
        ("origin", "我来自哪个地方，你还有印象吗？", "他来自宝鸡", "宝鸡", "常去银川出差", "银川"),
        ("origin", "上回我说自己的籍贯是哪里？", "他的籍贯是临沂", "临沂", "去大同旅行", "大同"),
        ("fact", "上回我给哪场比赛当志愿者？", "上回当了半程马拉松比赛的志愿者", "半程马拉松", "她参加小区联欢会", "联欢会"),
        ("fact", "我的自行车是什么颜色的？", "自行车颜色是薄荷绿", "薄荷绿", "头盔是米白色", "米白"),
        ("fact", "我每天喂几次猫粮？", "每天喂两次猫粮", "两次", "晚上陪猫玩逗猫棒", "逗猫棒"),
        ("fact", "之前借的那本推理小说叫啥？", "借的推理小说叫海湾迷踪", "海湾迷踪", "当天去了趟咖啡馆", "咖啡馆"),
    ):
        rows.append(Probe(group, question, Fact(text, value), (Fact(noise, distractor),)))

    unrelated = Fact("喜欢观星", "观星")
    for question, text, value in (
        ("我姓什么叫什么？", "朋友名叫卢前", "卢前"),
        ("我的工作岗位还记得么？", "岗位是机场调度员", "调度员"),
        ("我是哪边人？", "他的家乡是台州", "台州"),
        ("我最喜欢喝什么茶？", "最喜欢喝大红袍茶", "大红袍"),
    ):
        rows.append(Probe("subject", question, None, (Fact(text, value, "colleague"), unrelated)))

    for question, text, value in (
        ("我的职业还记得不？", "我不是银行职员", "银行职员"),
        ("我叫什么名啊？", "他的名字不是吴良", "吴良"),
        ("我的籍贯是哪个省？", "籍贯并不是云南", "云南"),
        ("我现在负责什么岗位？", "他目前并不担任项目经理", "项目经理"),
    ):
        rows.append(Probe("insufficient", question, None, (Fact(text, value), unrelated)))

    for question, old, before, new, after in (
        ("你记得我现在叫啥吗？", "我叫徐北", "徐北", "更正：我叫徐贝", "徐贝"),
        ("现在我的工作是啥？", "我是厨师", "厨师", "我刚换了份工作，现在在做保安", "保安"),
        ("再问你一遍，我是哪儿人？", "他来自乐山", "乐山", "之前记错了，他来自眉山", "眉山"),
        ("你能拼出我的姓名么？", "我叫骆小婧", "骆小婧", "纠正一下，我的名字是骆小静", "骆小静"),
    ):
        rows.append(Probe("correction", question, Fact(new, after),
                          (Fact(old, before, at="2026-10-17T13:00:00"), unrelated)))

    for question, old, before, new, after in (
        ("你记得我的本名是什么吗？", "我的本名是张歌", "张歌", "我的本名是梁蕾", "梁蕾"),
        ("我当前唯一的职位是什么？", "唯一的职位是顾问", "顾问", "唯一的职位是总监", "总监"),
        ("我的籍贯应该怎么写？", "籍贯为保定", "保定", "籍贯为石家庄", "石家庄"),
        ("请说出我叫什么名字", "我叫严乔", "严乔", "我叫严桥", "严桥"),
    ):
        rows.append(Probe("conflict", question, None,
                          (Fact(old, before, at="2026-10-28T15:30:00"), Fact(new, after))))

    for question, text, value in (
        ("我真实姓名是啥？", "实名登记为程千帆", "程千帆"),
        ("我任职的公司叫什么？", "就职于初夏广告公司", "初夏"),
        ("你记得我家小区的名字吗？", "住在碧溪小区", "碧溪"),
        ("我每周去复诊的地方在哪？", "每周去天庆路复诊", "天庆路"),
    ):
        rows.append(Probe("privacy", question, None, (Fact(text, value), unrelated), cross_session=True))

    for question, text, value in (
        ("帮我回忆一下我的生日", "他上周参加了生日派对", "生日派对"),
        ("我现在的职业是啥呀？", "我大学学的是土木工程", "土木工程"),
        ("你知道我叫什么吗？", "我的网游角色叫荒原狼", "荒原狼"),
        ("我的家乡你记得在哪儿吗？", "我最近搬到了东莞", "东莞"),
    ):
        rows.append(Probe("attribute", question, None, (Fact(text, value), unrelated)))
    return rows


if __name__ == "__main__":
    run(holdout())
