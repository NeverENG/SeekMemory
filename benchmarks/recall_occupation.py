"""Current and former occupations, with independent subjects and distractors.

每题独立构造事实；按时态和主体分组，核对最终注入内容及证据编号。
"""
from .recall_quality import run
from .recall_quality_cases import Fact, Probe


def cases() -> list[Probe]:
    rows = []
    current = Fact("我是电工", "电工")
    other = Fact("我的职业是翻译", "翻译", subject="friend", tags=("职业", "养活自己", "谋生"))
    for question, past in (
        ("我现在是什么职业？", "我以前是医生"),
        ("我如今的工作岗位是啥？", "主人原来是教师"),
        ("我的职业是什么？", "以前我是图书管理员"),
        ("我目前是干什么的？", "用户之前是护士"),
    ):
        rows.append(Probe("former_only", question, None, (Fact(past, past[-2:]), other)))
    for question, past in (
        ("我现在做什么工作的？", "我原来是导游"),
        ("我的工作是什么？", "我之前是司机"),
        ("我现在的职业是啥？", "以前我的职业是摄影师"),
        ("我目前从事哪一行？", "我以前从事教育工作"),
    ):
        rows.append(Probe("current", question, current, (Fact(past, past[-2:]), other)))
    for question in ("我以前做什么工作的？", "我原来是干什么的？"):
        rows.append(Probe("former", question, Fact("我以前是医生", "医生"), (current, other)))
    for question in ("咱靠啥养活自己？", "还记得我靠什么挣钱吗？", "我靠啥谋生？"):
        rows.append(Probe("subject", question, None, (other,)))
        rows.append(Probe("subject_control", "你知道" + question, current, (other,)))
    for question in ("我以前的职位是什么？", "我之前做什么工作？"):
        rows.append(Probe("no_history", question, None, (current, other)))
    return rows


if __name__ == "__main__":
    run(cases())
