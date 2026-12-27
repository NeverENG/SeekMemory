"""Complete private commands and verification of existing Source-backed review history."""

from __future__ import annotations

from dataclasses import dataclass
import re

_CODE = r"#?[a-fA-F0-9]{12}"
PREVIEW = re.compile(rf"预览(去重|裁决)((?: +{_CODE}){{2,4}})")
VERIFY = re.compile(rf"核实记忆 +({_CODE})")
CONFIRM = re.compile(r"确认治理 +([0-9]{8})")
AUDIT = re.compile(r"治理记录(?: +([1-9][0-9]?))?")
CANCEL = "取消治理"
HELP = "记忆治理"


def recognizes(text: str) -> bool:
    """Reserve exact commands and their usage prompts, never quoted or compound messages."""
    return (text in (HELP, CANCEL, "预览去重", "预览裁决", "核实记忆", "确认治理")
            or len(text) <= 96 and any(p.fullmatch(text) for p in (PREVIEW, VERIFY, CONFIRM, AUDIT)))


def codes(match: re.Match) -> tuple[str, ...]:
    return tuple(value.lstrip("#").lower() for value in match[2].split())


@dataclass(frozen=True)
class ReviewedAction:
    action: str
    source_count: int


def reviewed_action(rows: list, original: str) -> ReviewedAction | None:
    """Require an ordered preview, one independent verification per item and final confirmation."""
    if not rows or not CONFIRM.fullmatch(rows[-1].text.strip()):
        return None
    for size in range(2, 5):
        tail = rows[-size - 2:]
        if len(tail) != size + 2 or len({row.id for row in tail}) != len(tail):
            continue
        preview = PREVIEW.fullmatch(tail[0].text.strip())
        if not preview:
            continue
        expected = codes(preview)
        if len(expected) != size or len(set(expected)) != size or original not in expected[1:]:
            continue
        if all((match := VERIFY.fullmatch(row.text.strip())) and match[1].lstrip("#").lower() == code
               for row, code in zip(tail[1:-1], expected)):
            return ReviewedAction(preview[1], len(tail))
    return None
