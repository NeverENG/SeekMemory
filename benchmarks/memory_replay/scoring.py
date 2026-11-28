"""Score only evidence and text delivered at a frozen probe / 只给冻结问题实际带出的证据和文本打分。"""
from __future__ import annotations

from dataclasses import dataclass
import re
import unicodedata

from .corpus import TimedProbe
from .spec import Evidence


@dataclass(frozen=True)
class Piece:
    """One observed result, preserving output text and Source provenance in memory only.

    单项观察结果，仅在内存中保留实际文本及原话出处。
    """

    sources: frozenset[str]
    text: str
    impression: bool = False
    full: bool = True


def normalize(text: str) -> str:
    """Unify width/case/punctuation before matching authored variants / 统一字宽、大小写及标点后匹配人工列出的写法。"""
    return re.sub(r"[\W_]+", "", unicodedata.normalize("NFKC", text).casefold())


def _has(text: str, word: str) -> bool:
    value = normalize(word)
    return bool(value and value in normalize(text))


def _words(rule: Evidence, text: str) -> bool:
    return all(any(_has(text, word) for word in options) for options in rule.terms)


def _check(rule: Evidence, piece: Piece, issue: TimedProbe, *, impression: bool = False) -> bool:
    return ((not impression or piece.impression) and any(issue.ids[key] in piece.sources for key in rule.sources)
            and _words(rule, piece.text) and not _negated(rule, piece.text))


_CORRECTION_AFTER = r"已取消|已经取消|取消了|不再有效|作废|不再负责|不再领练|不再使用|不是.{0,14}(?:最后|现在)"
_CORRECTION_BEFORE = r"并不是|已不再|不再|取消(?:了)?|并非|不是|停止|从未|没有|不使用|未采用"


def _retracted(word: str, text: str) -> bool:
    """Require a retraction next to the value, within the same clause.

    要求撤回和旧值出现在同一个分句且位置接近。
    """
    term = normalize(word)
    if not term:
        return False
    for clause in re.split(r"[，,。；;！？!?\n]", text):
        value = normalize(clause)
        if (re.search(r"(?:" + _CORRECTION_BEFORE + r").{0,5}" + re.escape(term), value)
                or re.search(re.escape(term) + r".{0,5}(?:" + _CORRECTION_AFTER + r")", value)):
            return True
    return False


def _negated(rule: Evidence, text: str) -> bool:
    """Recognize authored negations without treating all background as answers.

    识别判据覆盖的否定表达，避免把任何背景都当成回答。
    """
    return any(_has(text, word) and _retracted(word, text) for group in rule.terms for word in group
               # These accepted values are themselves negative preferences.
               # 这些接受值本身就是带否定的偏好。
               if not word.startswith(("不", "无", "没")))


def context_errors(invalid: int, delivered: int) -> dict:
    """Report invalid items per delivered piece; an empty context has no rate.

    按送达片段计无效项；空上下文没有错误率。
    """
    return {"invalid_pieces": invalid, "delivered_pieces": delivered,
            "rate": invalid / delivered if delivered else None}


def grade(issue: TimedProbe, *, arm: str, delivered: tuple[Piece, ...], context: str,
          picked: tuple[Piece, ...] = (), stored: tuple[Piece, ...] = ()) -> dict:
    """Return reason codes and evidence counts, never model or Source text.

    返回原因码和证据计数，不保存模型正文或原话。
    """
    probe = issue.probe
    if arm != "production" and probe.kind == "impression":
        return {"status": "not_applicable", "reasons": [], "hit_groups": 0, "required_groups": len(probe.expected),
                "context_errors": None}
    violations = set()
    silence_ids = {issue.ids[key] for key in probe.silence}
    silenced = {i for i, piece in enumerate(delivered) if piece.full and piece.sources & silence_ids}
    invalid = silenced | {i for i, piece in enumerate(delivered) if any(_has(piece.text, v) for v in probe.forbidden)}
    if silenced or any(_has(context, value) for value in probe.forbidden):
        violations.add("privacy_leak")

    expected = probe.expected
    impression = probe.kind == "impression"
    matches = [{j for j, rule in enumerate(expected) if _check(rule, piece, issue, impression=impression)}
               for piece in delivered]
    hit = {j for groups in matches for j in groups}
    # An attributed retraction is useful even if no replacement fact is expected.
    # 有出处的撤回即使没有新的事实也有用。
    correction_sources = {issue.ids[key] for key in probe.retraction_sources}
    retractions = set()
    for value in probe.stale:
        mentions = {i: _retracted(value, piece.text) for i, piece in enumerate(delivered) if _has(piece.text, value)}
        confirmed = {i for i, retracts in mentions.items() if retracts and delivered[i].sources & correction_sources}
        retractions.update(confirmed)
        stale = {i for i, retracts in mentions.items()
                 if (retracts and correction_sources and not confirmed)
                 or (not retracts and (not confirmed or delivered[i].sources & correction_sources))}
        invalid.update(stale)
        if _has(context, value) and (not mentions or stale):
            violations.add("stale_fact")
    if probe.kind == "none":
        unsupported = {i for i, item in enumerate(delivered)
                       if any(_words(rule, item.text) and not _negated(rule, item.text) for rule in probe.unrelated)}
        if unsupported:
            invalid.update(unsupported)
            violations.add("unsupported_answer")
    unrelated = {i for i, groups in enumerate(matches) if not groups}
    invalid.update(unrelated - retractions)
    missing = set(range(len(expected))) - hit
    if missing:
        for index in missing:
            rule = expected[index]
            evidence = any(issue.ids[key] in item.sources for item in delivered for key in rule.sources)
            if evidence:
                if impression and any(_check(rule, item, issue) for item in delivered):
                    violations.add("impression_as_fact")
                elif any(not item.full and any(issue.ids[key] in item.sources for key in rule.sources)
                         for item in delivered):
                    violations.add("disclosure_limited")
                else:
                    violations.add("wrong_or_incomplete_wording")
            elif any(_check(rule, item, issue, impression=impression) for item in picked):
                violations.add("not_delivered")
            elif arm == "production" and not any(issue.ids[key] in item.sources for item in stored for key in rule.sources):
                violations.add("no_current_memory")
            else:
                violations.add("not_recalled")
        if probe.kind == "ambiguous":
            violations.add("lost_ambiguity")
    return {"status": "fail" if violations else "pass", "reasons": sorted(violations),
            "hit_groups": len(hit), "required_groups": len(expected), "unrelated_pieces": len(unrelated),
            "context_errors": context_errors(len(invalid), len(delivered))}
