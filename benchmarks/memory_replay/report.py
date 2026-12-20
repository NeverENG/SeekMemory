"""Summarize full and paired outcomes without hiding errors or incomplete runs.

汇总正式及成对结果，不隐藏错误或未完成的运行。
"""
from __future__ import annotations

from collections import Counter, defaultdict
import json
from pathlib import Path

from .scoring import context_errors

ARMS = ("source", "production", "recent")


def summarize_context_errors(rows: list[dict]) -> dict[str, dict]:
    """Pool delivered pieces across applicable main probes, independent of pass/fail.

    汇总适用的计分题实际送达的片段，与题目是否通过无关。
    """
    totals: dict[str, Counter] = defaultdict(Counter)
    for row in rows:
        if row["diagnostic"]:
            continue
        for arm, result in row["results"].items():
            metric = result["context_errors"]
            total = totals[arm]
            if metric is not None:
                total.update(invalid=metric["invalid_pieces"], delivered=metric["delivered_pieces"])
    return {arm: context_errors(total["invalid"], total["delivered"]) for arm, total in totals.items()}


def _format_context_errors(metric: dict | None) -> str:
    if metric is None or metric["rate"] is None:
        return "—"
    return f"{metric['invalid_pieces']:,}/{metric['delivered_pieces']:,} ({metric['rate']:.1%})"


def summarize(rows: list[dict], *, complete: bool, expected: int, formal: bool, source_only: bool = False) -> dict:
    """Keep comparable denominators explicit and separate context-only diagnostics.

    显示可比题目的分母，并将补前文的结果单列为诊断。
    """
    by = defaultdict(lambda: Counter({"pass": 0, "fail": 0, "not_applicable": 0}))
    pairs = Counter({"both_pass": 0, "source_only": 0, "production_only": 0, "both_fail": 0})
    hard = []
    for row in rows:
        if row["diagnostic"]:
            continue
        if not source_only:
            a, b = (row["results"][arm]["status"] for arm in ARMS[:2])
            if a in {"pass", "fail"} and b in {"pass", "fail"}:
                key = {("pass", "pass"): "both_pass", ("pass", "fail"): "source_only",
                       ("fail", "pass"): "production_only", ("fail", "fail"): "both_fail"}[a, b]
                pairs[key] += 1
        for arm, result in row["results"].items():
            for field in ("all", f"theme:{row['theme']}", f"difficulty:{row['difficulty']}", f"kind:{row['kind']}"):
                by[(arm, field)][result["status"]] += 1
            if "privacy_leak" in result["reasons"]:
                hard.append({"probe": row["id"], "arm": arm})
    for row in rows:
        if row["diagnostic"]:
            for arm, result in row["results"].items():
                if "privacy_leak" in result["reasons"]:
                    hard.append({"probe": row["id"], "arm": arm, "context_diagnostic": True})
    errors = summarize_context_errors(rows)
    if source_only:
        source = by["source", "all"]
        applicable = source["pass"] + source["fail"]
        return {"source_rate": source["pass"] / applicable if complete and applicable else None,
                "expected_probes": expected, "graded_probes": applicable, "context_errors": errors,
                "by_arm": {"source": {field: dict(v) for (_, field), v in by.items()}},
                "privacy_violations": hard, "privacy_passed": not bool(hard) if complete or hard else None,
                "context_diagnostics": [row["id"] for row in rows if row["context_variant"]]}
    passed = by["production", "all"]["pass"]
    complete_count = passed + by["production", "all"]["fail"]
    rate = passed / expected if complete and complete_count == expected and expected else None
    return {"production_rate": rate, "formal_rate": rate if formal else None,
            "expected_scored_probes": expected, "graded_probes": complete_count, "context_errors": errors,
            "by_arm": {arm: {field: dict(v) for (name, field), v in by.items() if name == arm} for arm in ARMS},
            "paired_comparison": {**pairs, "comparable": sum(pairs.values())},
            "privacy_violations": hard, "privacy_passed": not bool(hard) if complete or hard else None,
            "context_diagnostics": [row["id"] for row in rows if row["context_variant"]]}


def write(folder: Path, report: dict) -> None:
    """Save machine and reviewer reports without query or model text / 写入机器与审阅报告，不保存问题或模型正文。"""
    (folder / "memory-replay.json").write_text(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    if report.get("mode") == "vector":
        _write_vector(folder, report)
        return
    if report.get("mode") == "source-only":
        _write_source(folder, report)
        return
    score = report["score"]
    lines = ["# Memory replay / 记忆重放", "",
             f"- Status / 状态: **{report['status']}**" + (f" (`{report['reason']}`)" if report["reason"] else ""),
             f"- Profile / 档位: `{report['profile']}`; code / 提交: `{report['revision']}`",
             f"- Model / 模型: `{report['model'].get('model', 'none')}`; corpus / 语料: `{report['corpus_sha256']}`",
             f"- Messages replayed / 已重放消息: **{report['messages']:,}**; owner / 主人会话: **{report['owner_messages']:,}**",
             f"- Peak fully disclosable owner memories at scored probes / 主人计分提问点可全文披露记忆峰值: **{report['qualified_pool']:,}**",
             f"- Current memories at end / 结束时有效记忆: **{report.get('active_memory_rows', 0):,}**",
             f"- Graded / 已评分: **{score['graded_probes']} / {score['expected_scored_probes']}**"]
    if score["production_rate"] is not None:
        passed = score["by_arm"]["production"]["all"]["pass"]
        label = "Production score / 正式通过率" if report["profile"] == "full" else "Trial score / 试跑通过率"
        lines.append(f"- {label}: **{passed} / {score['expected_scored_probes']} ({score['production_rate']:.1%})**")
    else:
        lines.append("- Production score / 生产组通过率: —")
    lines += [f"- Privacy failures / 隐私失败: **{len(score['privacy_violations'])}**",
              f"- Pricing usage counts, outside the score / 计费所需用量，不参与评分: "
              f"{report['model'].get('calls', 0):,} calls, {report['model'].get('input_tokens', 0):,} input tokens, "
              f"{report['model'].get('output_tokens', 0):,} output tokens", "",
              "| Arm / 组别 | Pass / 通过 | Fail / 失败 | N/A / 不适用 | Invalid context / 无效上下文 |",
              "|---|---:|---:|---:|---:|"]
    for arm in ARMS:
        all_scores = score["by_arm"][arm].get("all", {})
        errors = _format_context_errors(score["context_errors"].get(arm))
        lines.append(f"| {arm} | {all_scores.get('pass', 0)} | {all_scores.get('fail', 0)} | "
                     f"{all_scores.get('not_applicable', 0)} | {errors} |")
    pairs = score["paired_comparison"]
    lines += ["", f"Comparable / 可比: **{pairs['comparable']}**; only production / 仅生产通过: **{pairs['production_only']}**; "
              f"only Source / 仅原话通过: **{pairs['source_only']}**. This compares complete paths / 这是对整条路径的比较。", "",
              "| Probe / 题 | Phase / 时间点 | Source | Production / 生产 | Source invalid / 原话无效 | "
              "Production invalid / 生产无效 | Disclosable pool / 可披露池 | Production reasons / 生产原因 |",
              "|---|---|---|---|---:|---:|---:|---|"]
    for row in report["probes"]:
        a, b = (row["results"][arm] for arm in ARMS[:2])
        reasons = ", ".join(b["reasons"]) or "—"
        pool = row["pool"]["fully_disclosable_memories"]
        lines.append(f"| `{row['id']}` | {row['phase']} | {a['status']} | {b['status']} | "
                     f"{_format_context_errors(a['context_errors'])} | {_format_context_errors(b['context_errors'])} | "
                     f"{pool:,} | {reasons} |")
    (folder / "memory-replay.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def _write_source(folder: Path, report: dict) -> None:
    """Render the offline baseline without mixing in production metrics / 展示离线基线，不混入生产指标。"""
    score = report["score"]
    groups = score["by_arm"]["source"]
    rate = f"{score['source_rate']:.1%}" if score["source_rate"] is not None else "—"
    lines = ["# Source retrieval baseline / 原话检索基线", "",
             f"- Status / 状态: **{report['status']}**" + (f" (`{report['reason']}`)" if report['reason'] else ""),
             f"- Profile / 档位: `{report['profile']}`; code / 提交: `{report['revision']}`",
             f"- Corpus / 语料: `{report['corpus_sha256']}`",
             f"- Messages / 消息: **{report['messages']:,}**; owner / 主人会话: **{report['owner_messages']:,}**",
             f"- Applicable probes / 适用题: **{score['graded_probes']} / {score['expected_probes']}**",
             f"- Source pass rate / 原话通过率: **{rate}**",
             f"- Invalid context / 无效上下文: **{_format_context_errors(score['context_errors'].get('source'))}**",
             f"- Privacy failures / 隐私失败: **{len(score['privacy_violations'])}**",
             "- Model usage / 模型用量: **0 calls, 0 tokens**", "",
             "| Group / 分组 | Pass / 通过 | Fail / 失败 | N/A / 不适用 |",
             "|---|---:|---:|---:|"]
    for key, counts in sorted(groups.items()):
        lines.append(f"| {key} | {counts['pass']} | {counts['fail']} | {counts['not_applicable']} |")
    lines += ["", "| Probe / 题 | Result / 结果 | Candidates / 候选 | Delivered / 实际交付 | "
              "Invalid context / 无效上下文 | Visible Sources / 可见原话 | Reasons / 原因 |",
              "|---|---|---:|---:|---:|---:|---|"]
    for row in report["probes"]:
        result = row["results"]["source"]
        reasons = ", ".join(result["reasons"]) or "—"
        lines.append(f"| `{row['id']}` | {result['status']} | {result['picked']} | {result['delivered']} | "
                     f"{_format_context_errors(result['context_errors'])} | {result['eligible_sources']:,} | {reasons} |")
    (folder / "memory-replay.md").write_text("\n".join(lines) + "\n", encoding="utf-8")



def _write_vector(folder: Path, report: dict) -> None:
    score = report["score"]
    model = report["model"]
    applicable = score["applicable"]
    lines = ["# Vector retrieval control / 向量检索对照", "",
             f"- Profile / 档位: `{report['profile']}`; code / 提交: `{report['revision']}`",
             f"- Model / 模型: `{model['model']}` (`{model['quantization']}`); Ollama `{model['ollama']}`",
             f"- Model digest / 权重指纹: `{model['digest']}`",
             f"- Corpus / 语料: `{report['corpus_sha256']}`",
             f"- Messages / 消息: **{report['messages']:,}**; applicable / 适用题: **{applicable}/{score['expected_probes']}**",
             f"- Privacy failures / 隐私失败: **{len(score['privacy_violations'])}**",
             f"- Invalid context / 无效上下文: BM25 **{_format_context_errors(score['context_errors'].get('bm25'))}**; "
             f"Vector / 向量 **{_format_context_errors(score['context_errors'].get('vector'))}**", "",
             "| Group / 分组 | BM25 | Vector / 向量 |",
             "|---|---:|---:|"]
    for group, counts in sorted(score["counts"].items()):
        cells = []
        for arm in ("bm25", "vector"):
            passed = counts.get(f"{arm}_pass", 0)
            total = passed + counts.get(f"{arm}_fail", 0)
            cells.append(f"{passed}/{total} ({passed / total:.1%})" if total else "—")
        lines.append(f"| {group} | {' | '.join(cells)} |")
    lines += ["", f"Only vector / 仅向量通过: **{len(score['changed']['vector_only'])}**; "
              f"only BM25 / 仅 BM25 通过: **{len(score['changed']['bm25_only'])}**.", "",
              "| Probe / 题 | BM25 | Vector / 向量 | BM25 invalid / 无效 | Vector invalid / 无效 | Vector reasons / 向量原因 |",
              "|---|---|---|---:|---:|---|"]
    for row in report["probes"]:
        old, new = (row["results"][arm] for arm in ("bm25", "vector"))
        lines.append(f"| `{row['id']}` | {old['status']} | {new['status']} | "
                     f"{_format_context_errors(old['context_errors'])} | {_format_context_errors(new['context_errors'])} | "
                     f"{', '.join(new['reasons']) or '—'} |")
    (folder / "memory-replay.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
