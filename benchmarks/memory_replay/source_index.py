"""Compare lexical and recent-context baselines on authored visibility scopes.

按人工场景标明的披露范围，比较关键词检索和最近窗口。
"""
from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
import math
import heapq

from core.domain.memory.source import Source
from .scoring import Piece

K1, B = 1.2, 0.75


def _tokens(text: str) -> list[str]:
    # Keep the control fixed when the production tokenizer changes.
    # 生产分词调整时，对照组继续使用冻结的分词。
    chars = [char for char in text.lower() if char.isalnum()]
    return chars if len(chars) <= 1 else [a + b for a, b in zip(chars, chars[1:])]


@dataclass(frozen=True)
class RawResult:
    """Source-only context with the same budget as production / 使用与生产相同预算的纯原话上下文。"""

    context: str
    picked: tuple[Piece, ...]
    delivered: tuple[Piece, ...]
    eligible: int


class _Scope:
    def __init__(self) -> None:
        self.rows: dict[str, Source] = {}
        self.terms: dict[str, dict[str, int]] = defaultdict(dict)
        self.lengths: dict[str, int] = {}
        self.length = 0

    def add(self, source: Source) -> None:
        counts = Counter(_tokens(source.text))
        size = sum(counts.values())
        self.rows[source.id] = source
        self.lengths[source.id] = size
        self.length += size
        for term, count in counts.items():
            self.terms[term][source.id] = count

    def rank(self, query: str, k: int) -> list[Source]:
        average = self.length / max(1, len(self.rows))
        if average == 0:
            return []
        scores: dict[str, float] = defaultdict(float)
        for word in dict.fromkeys(_tokens(query)):
            postings = self.terms.get(word, {})
            df = len(postings)
            if not df:
                continue
            idf = math.log1p((len(self.rows) - df + 0.5) / (df + 0.5))
            for identity, count in postings.items():
                scores[identity] += idf * count * (K1 + 1) / (count + K1 * (1 - B + B * self.lengths[identity] / average))
        identities = heapq.nsmallest(k, scores, key=lambda identity: (-scores[identity], identity))
        return [self.rows[identity] for identity in identities]


class SourceIndex:
    """Keep a temporal Source index partitioned by authorized quote scope / 按可引用会话分区维护逐时点原话索引。"""

    def __init__(self, scenes: set[str]) -> None:
        self._scopes = {scene: _Scope() for scene in scenes}

    def add(self, source: Source) -> None:
        """Index only present messages inside their quote scope / 只把当前已发生的消息放入各自可引用的范围。"""
        if source.session_id in self._scopes:
            self._scopes[source.session_id].add(source)

    def query(self, text: str, scene: str, k: int, budget: int, *, recent: bool = False) -> RawResult:
        """Render complete hits without bypassing count or character budgets / 在条数和字数预算内输出完整命中原话。"""
        scope = self._scopes[scene]
        if recent:
            from itertools import islice
            rows = [scope.rows[key] for key in islice(reversed(scope.rows), k)]
        else:
            rows = scope.rank(text, k)
        return render_raw(rows, budget, len(scope.rows))


def render_raw(rows: Sequence[Source], budget: int, eligible: int) -> RawResult:
    """Apply the same whole-message limit after any ranking / 在任何排序之后应用同一完整原话预算。"""
    picked = tuple(Piece(frozenset({row.id}), row.text) for row in rows)
    kept = []
    remaining = budget
    for row, piece in zip(rows, picked):
        # Use explicit dates without consulting future records / 使用明确日期，不读取未来记录。
        body = f"[{row.at[:10]}] {row.text}"
        extra = int(bool(kept))
        if len(body) + extra <= remaining:
            kept.append((body, piece))
            remaining -= len(body) + extra
    return RawResult("\n".join(body for body, _ in kept), picked, tuple(piece for _, piece in kept), eligible)
