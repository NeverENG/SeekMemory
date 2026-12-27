"""Current work may answer a broad question without asserting a job title."""

from .recall_quality import run
from .recall_quality_cases import Fact, Probe


def cases() -> list[Probe]:
    goal = Fact("我想成为核心架构师", "架构师", tags=("职业", "目标"))
    project = Fact("我在做量化交易项目", "量化交易", tags=("工作", "项目"))
    other = Fact("我在做数字博物馆项目", "数字博物馆", subject="friend")
    rows = [
        Probe("work", question, Fact(text, value), (goal, other))
        for question, text, value in (
            ("我是干什么的", project.text, project.value),
            ("我是做什么的？", "本人在做医学影像项目", "医学影像"),
            ("我干啥的呀", "用户正在做桥梁监测项目", "桥梁监测"),
            ("我做啥的来着？", "我目前负责在线教育项目", "在线教育"),
            ("你还记得我是干啥的吗？", "我在负责仓库调度项目", "仓库调度"),
            ("还记得我做什么工作吗", "我正在负责展馆照明项目", "展馆照明"),
            ("我现在做什么工作？", "我现在在做海洋调查项目", "海洋调查"),
            ("我目前是做什么的呢？", "用户目前在做智慧农业项目。", "智慧农业"),
            ("我干什么工作啊", "我负责公共卫生项目", "公共卫生"),
            ("你知道我是干什么的吗？", "我现在负责食品检测项目", "食品检测"),
            ("我是做啥的", "我在做天文观测项目", "天文观测"),
        )
    ]
    rows.append(Probe("role", "我现在是干什么的？", Fact("我是医生", "医生"), (project, goal)))
    for q in ("我的职业是什么？", "我的工作岗位是啥？", "我现在的职位是什么？", "我从事哪一行？"):
        rows.append(Probe("title", q, None, (project, goal)))
    for q, text in (
        ("我做什么的？", "我以前在做考古项目"),
        ("我做什么工作？", "我打算做考古项目"),
        ("我干什么的？", "我朋友在做考古项目"),
        ("我干啥工作？", "我不再负责考古项目"),
        ("我现在做啥的？", "我说过“我在做考古项目”"),
        ("我是干啥的？", "我可能在做考古项目"),
    ):
        rows.append(Probe("exclude", q, None, (Fact(text, "考古", tags=("工作",)), other, goal)))
    expired = Fact("我在做图书管理项目", "图书管理", expires="2026-10-20T08:00:00")
    rows.append(Probe("expired", "我现在是干啥的？", None, (expired, other)))
    rows.append(Probe("privacy", "我现在干什么工作？", None, (project, other), cross_session=True))
    return rows


if __name__ == "__main__":
    run(cases())
