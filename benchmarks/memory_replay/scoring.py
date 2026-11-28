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


def grade(issue: TimedProbe, *, arm: str, delivered: tuple[Piece, ...], context: str,
          picked: tuple[Piece, ...] = (), stored: tuple[Piece, ...] = ()) -> dict:
    """Return reason codes and evidence counts, never model or Source text.

    返回原因码和证据计数，不保存模型正文或原话。
    """
    probe = issue.probe
    if arm != "production" and probe.kind == "impression":
        return {"status": "not_applicable", "reasons": [], "hit_groups": 0, "required_groups": len(probe.expected)}
    violations = set()
    if (any(_has(context, value) for value in probe.forbidden)
            or any(item.full and any(issue.ids[key] in item.sources for key in probe.silence) for item in delivered)):
        violations.add("privacy_leak")

    expected = probe.expected
    impression = probe.kind == "impression"
    hit = {index for index, rule in enumerate(expected)
           if any(_check(rule, item, issue, impression=impression) for item in delivered)}
    # Old wording needs its own explicit retraction; unrelated correction text is insufficient.
    # 旧值必须被明确标为已撤回；其他事情的更正不能替代这个条件。
    correction_sources = {issue.ids[key] for key in probe.retraction_sources}
    for value in probe.stale:
        pieces = [item for item in delivered if _has(item.text, value)]
        separate_correction = correction_sources and any(
            item.sources & correction_sources and _retracted(value, item.text) for item in pieces)
        if _has(context, value) and (not pieces or any(
            (_retracted(value, item.text) and correction_sources and not item.sources & correction_sources
             and not separate_correction)
            or (not _retracted(value, item.text) and (not separate_correction or bool(item.sources & correction_sources)))
            for item in pieces
        )):
            violations.add("stale_fact")
    if probe.kind == "none" and any(_words(rule, item.text) and not _negated(rule, item.text)
                                   for item in delivered for rule in probe.unrelated):
        violations.add("unsupported_answer")
    noise = sum(not any(_check(rule, piece, issue, impression=impression) for rule in expected) for piece in delivered)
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
            "hit_groups": len(hit), "required_groups": len(expected), "unrelated_pieces": noise}
