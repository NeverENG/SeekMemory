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


def _case_context(case: dict) -> tuple[str, str]:
    scene = "群聊" if case["scene"] == "group" else "私聊"
    dialogue = "\n".join(f"{turn['speaker']}：{turn['text']}" for turn in case["dialogue"])
    facts = "\n".join(case["visible_facts"]) or "（无额外已知信息）"
    return scene, f"{dialogue}\n\n{facts}"


def author_markdown(inputs: dict) -> str:
    """Render a blank authoring sheet without model text or scores / 生成不含模型输出或评分提示的撰写题面。"""
    lines = ["# 真人回复采集 · 12 题", "", inputs["author_brief"], "",
             "请独立完成，不使用 AI、也不要先看其他人的答案。填写评测代号即可，不需要姓名或个人聊天。",
             "每题只写小寻下一条要发的话；不作答就留空。可以按题号交回这一页，或填写同包的 JSON 模板。", "",
             f"题库摘要：`{inputs['suite_digest']}`", "", "评测代号：________________"]
    for number, case in enumerate(inputs["cases"], start=1):
        scene, context = _case_context(case)
        lines.extend(["", f"## {number}. {scene} · {case['id']}", "", _literal(context), "", "回复：________________"])
    return "\n".join(lines)


def blind_markdown(sheet: dict) -> str:
    """Show identical context before each hidden pair / 将共同前文放在每组匿名回复之前。"""
    lines = ["# 对话回复盲评", "", f"题面编号：`{sheet['review_id']}`", "",
             "逐项选 A、B、tie（表现相当）或 skip（信息不足无法判断）。相同答案应选 tie。",
             "不要根据篇幅、表情符号或风格偏好直接打分。请独立填写同包的评分模板。", ""]
    lines.extend(f"- `{axis}`：{description}" for axis, description in sheet["axes"].items())
    if "human_guess" in sheet:
        lines.extend(["", sheet["human_guess"]])
    for case in sheet["cases"]:
        scene, context = _case_context(case)
        lines.extend(["", f"## {case['id']} · {scene}", "", "对话与已知信息：", "",
                      _literal(context), "", f"评审提示：{case['rubric']}", ""])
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
    human = report["track"] == "human_vs_ai"
    title = "# 真人 vs AI 盲评结果" if human else "# 对话回复盲评结果"
    lines = [title, "", f"题面编号：`{report['review_id']}`", "", _literal(runs), "",
             f"评审 {report['reviewers']} 人；有效配对 {summary['paired']}/{summary['cases']} 题；"
             f"基线有回复 {available['baseline']} 题，目标有回复 {available['target']} 题。", "",
             "按非跳过票严格过半判定；没有过半为分歧，全部跳过为未评。缺任一回复的题只报告覆盖。", ""]
    if report["status"] == "unmeasured":
        lines.extend(["此运行没有有效的质量选择，未测得文字质量。", ""])
    wins = "AI 胜 | 真人胜" if human else "目标胜 | 基线胜"
    lines.extend([f"| 维度 | {wins} | 平手 | 分歧 | 未评 |", "|---|---:|---:|---:|---:|---:|"])
    for axis in AXES:
        counts = summary["axes"][axis]
        lines.append(f"| `{axis}` | " + " | ".join(str(counts[outcome]) for outcome in OUTCOMES) + " |")
    if human:
        lines.extend(["", "下面是辨认真人的票，与上面的质量偏好分别统计。误认率只计算明确选了 A 或 B 的票。", "",
                      "| 场合 | 有效配对 | 选中真人 | AI 被认成真人 | 分不清 | AI 误认率 |",
                      "|---|---:|---:|---:|---:|---:|"])
        for label, block in (("全部", summary), ("私聊", report["by_scene"]["private"]),
                             ("群聊", report["by_scene"]["group"])):
            counts = block["authorship"]
            rate = counts["ai_mistaken_rate"]
            formatted = f"{rate:.1%}" if rate is not None else "—"
            lines.append(f"| {label} | {block['paired']}/{block['cases']} | {counts['human_chosen']} | "
                         f"{counts['ai_chosen']} | {counts['unsure']} | {formatted} |")
    return "\n".join(lines)
