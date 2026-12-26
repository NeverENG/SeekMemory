"""Separate synthetic probes for attribute boundaries and evidence precedence."""
from .recall_quality import run
from .recall_quality_cases import Fact, Probe

# Both claims about this week must be recorded in the same calendar week.
PAST = "2026-10-29T10:00:00"


def cases() -> list[Probe]:
    rows = []
    for q, answer, value, noise, other in (
        ("我现在的岗位是啥？", "我在药店当店长", "店长", "我业余做手工", "手工"),
        ("我身份证上的姓名是什么？", "身份证上的姓名是夏芝", "夏芝", "快递收件人是夏奇", "夏奇"),
        ("我的生日是哪天呢？", "生日是五月三号", "五月三号", "姐姐的生日是四月十日", "四月十日"),
        ("我寄包裹要填哪个收件人？", "包裹收件人是李星", "李星", "我叫李江", "李江"),
        ("下周团建定在哪天？", "下周团建定在星期六", "星期六", "本周团建定在星期日", "星期日"),
        ("我叫什么？", "我的本名是杨旭", "杨旭", "身份证上的姓名是孙文", "孙文"),
    ):
        rows.append(Probe("focus", q, Fact(answer, value),
                          (Fact(noise, other, subject="friend" if other == "孙文" else "owner"),)))
    for q, old, v1, new, v2 in (
        ("我的真名是？", "我叫尚安", "尚安", "刚刚写错了，我叫向安", "向安"),
        ("我老家在哪里呀？", "我来自贵阳", "贵阳", "刚才口误，我来自岳阳", "岳阳"),
        ("我生日是几号？", "生日是七月初七", "七月初七", "更正，我生日是七月初九", "七月初九"),
        ("明晚排练改到哪天？", "明晚排练定在周二", "周二", "明晚排练改到周六", "周六"),
        ("快递收件人是谁？", "快递收件人是令文", "令文", "快递收件人改为赵颖", "赵颖"),
    ):
        rows.append(Probe("revision", q, Fact(new, v2), (Fact(old, v1, at=PAST),)))
    for q, old, v1, new, v2 in (
        ("我生日是哪天？", "生日是六月一日", "六月一日", "生日是六月二日", "六月二日"),
        ("我的身份证上的姓名是啥？", "身份证上的姓名是邵南", "邵南", "身份证上的姓名是邵楠", "邵楠"),
        ("取快递写谁的名字？", "快递收件人是秋山", "秋山", "快递收件人是冬木", "冬木"),
        ("本周例会定在哪天？", "本周例会定在周五", "周五", "本周例会定在周三", "周三"),
        ("我现在做什么工作的？", "我想当店长", "店长", "我在读小说", "小说"),
        ("我叫什么名字呢？", "我叫柳青", "柳青", "可能写错了，我叫刘晴", "刘晴"),
        ("我的老家是哪？", "我来自齐齐哈尔", "齐齐哈尔", "不是口误，我来自青岛", "青岛"),
    ):
        rows.append(Probe("abstain", q, None, (Fact(old, v1, at=PAST), Fact(new, v2))))
    return rows


if __name__ == "__main__":
    run(cases())
