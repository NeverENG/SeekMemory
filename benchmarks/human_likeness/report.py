"""Write new local reports and a shareable blind review sheet.

写入新的本地报告，并生成可分享的盲评题面。
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from .review import AXES, OUTCOMES


def write_bundle(directory: Path, files: dict[str, dict | str]) -> None:
    """Create a new output directory without replacing a previous run / 新建输出目录，不覆盖旧运行。"""
    try:
        directory.mkdir(parents=True, exist_ok=False)
    except FileExistsError as error:
        raise ValueError(f"output path already exists: {directory}") from error
    for name, content in files.items():
        body = (json.dumps(content, ensure_ascii=False, indent=2, allow_nan=False)
                if isinstance(content, dict) else content)
        (directory / name).write_text(body.rstrip() + "\n", encoding="utf-8")


def _literal(text: str) -> str:
    boundary = "~" * max(3, 1 + max((len(match) for match in re.findall(r"~+", text)), default=0))
    return f"{boundary}text\n{text}\n{boundary}"


def blind_markdown(sheet: dict) -> str:
    """Show identical context before each hidden pair / 将共同前文放在每组匿名回复之前。"""
    lines = ["# 对话回复盲评", "", f"题面编号：`{sheet['review_id']}`", "",
             "逐项选 A、B、tie（表现相当）或 skip（信息不足无法判断）。相同答案应选 tie。",
             "不要根据篇幅、表情符号或风格偏好直接打分。请独立填写同包的评分模板。", ""]
    lines.extend(f"- `{axis}`：{description}" for axis, description in sheet["axes"].items())
    for case in sheet["cases"]:
        dialogue = "\n".join(f"{turn['speaker']}：{turn['text']}" for turn in case["dialogue"])
        facts = "\n".join(case["visible_facts"]) or "（无额外已知信息）"
        scene = "群聊" if case["scene"] == "group" else "私聊"
        lines.extend(["", f"## {case['id']} · {scene}", "", "对话与已知信息：", "",
                      _literal(f"{dialogue}\n\n{facts}"), "", f"评审提示：{case['rubric']}", ""])
        for label, answer in case["options"].items():
            lines.extend([f"**{label}**", "", _literal(answer), ""])
    return "\n".join(lines)


def timing_markdown(report: dict) -> str:
    """Summarize decision quality separately from model behavior / 单独汇总决策质量，不涉及模型表现。"""
    lines = ["# 接话时机评测", "", f"场景：`{report['suite']}` · `{report['suite_digest']}`", "",
             "等待表示运行时已安排未来的等待期限；本报告不测实际发送或耗时。", "",
             "| 配置 | 符合预期 | 漏掉即时回复 | 不该马上回 | 不该安排等待 |",
             "|---|---:|---:|---:|---:|"]
    for row in report["profiles"]:
        lines.append(f"| `{row['profile']}` | {row['passed']}/{row['total']} | {row['missed_replies']} | "
                     f"{row['unwanted_immediate']} | {row['unwanted_scheduled']} |")
    lines.extend(["", "| 场景 | 预期 | " + " | ".join(row["profile"] for row in report["profiles"]) + " |",
                  "|---|---|" + "---|" * len(report["profiles"])])
    for matched in zip(*(profile["cases"] for profile in report["profiles"])):
        case = matched[0]
        lines.append(f"| `{case['id']}` | {case['expected']} | " + " | ".join(item["action"] for item in matched) + " |")
    return "\n".join(lines)


def review_markdown(report: dict) -> str:
    """Show coverage and per-axis outcomes without writing the reply text / 展示覆盖和各项结果，不写入回复正文。"""
    summary = report["summary"]
    available = summary["usable_replies"]
    runs = f"基线：{report['baseline']}\n目标：{report['target']}\n模型：{report['controls']['model']}"
    lines = ["# 对话回复盲评结果", "", f"题面编号：`{report['review_id']}`", "", _literal(runs), "",
             f"评审 {report['reviewers']} 人；有效配对 {summary['paired']}/{summary['cases']} 题；"
             f"基线有回复 {available['baseline']} 题，目标有回复 {available['target']} 题。", "",
             "按非跳过票严格过半判定；没有过半为分歧，全部跳过为未评。缺任一回复的题只报告覆盖。", ""]
    if report["status"] == "unmeasured":
        lines.extend(["此运行没有有效选择，未测得文字质量。", ""])
    lines.extend(["| 维度 | 目标胜 | 基线胜 | 平手 | 分歧 | 未评 |", "|---|---:|---:|---:|---:|---:|"])
    for axis in AXES:
        counts = summary["axes"][axis]
        lines.append(f"| `{axis}` | " + " | ".join(str(counts[outcome]) for outcome in OUTCOMES) + " |")
    return "\n".join(lines)
