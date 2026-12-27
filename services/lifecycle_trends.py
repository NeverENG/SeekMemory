"""Describe changes in permitted statements. No inference about the user's current state."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from itertools import groupby
from typing import Iterator

from .lifecycle_claims import Claim, relation


@dataclass(frozen=True, repr=False)
class Observation:
    day: date
    code: str
    text: str
    claim: Claim


@dataclass(frozen=True)
class Trend:
    reason: str
    advice: str
    anchors: tuple[Observation, ...] = ()


def switches(ordered: list[Observation]) -> Iterator[list[Observation]]:
    """Chain only explicit replacements with a single supported predecessor."""
    candidates: dict[str, Observation | None] = {}
    past: dict[Claim, Observation] = {}
    chain: list[Observation] = []
    for _, group in groupby(ordered, key=lambda p: p.day):
        day = list(group)
        items = [item for item in day if item.claim.period != "past"]
        if not items:
            # Retrospectives can explain an explicit past/present contrast only.
            # They cannot replace a current candidate or select among several.
            if not candidates:
                past.update((item.claim, item) for item in day)
            continue
        unique = len({item.claim for item in items}) == 1
        later = items[0]
        previous = next(iter(candidates.values())) if len(candidates) == 1 else None
        if not candidates and len(past) == 1 and later.claim.period == "present":
            previous = next(iter(past.values()))
        past.clear()
        if (unique and chain and chain[-1] == previous and previous.claim.value == later.claim.value
                and later.claim.polarity == 1):
            chain.append(later)
        elif (unique and previous and previous.claim.value != later.claim.value
                and not (previous.claim.emphasis == later.claim.emphasis == "favorite")
                and relation(previous.claim, later.claim, distinct_days=True) == "preference"):
            if chain and chain[-1] != previous:
                yield chain
                chain = []
            if not chain:
                chain.append(previous)
            chain.append(later)
        # Coexisting interests or opposing statements cannot be ordered by code.
        # A new explicit switch can still seed the next comparison on its own.
        if unique and later.claim.emphasis == "switch" and later.claim.polarity == 1:
            candidates.clear()
        for item in items:
            if item.claim.polarity == 1 or item.claim.value in candidates:
                candidates[item.claim.value] = item if unique and item.claim.polarity == 1 else None
    if chain:
        yield chain


def describe(points: list[Observation], *, compare_values: bool) -> Trend | None:
    """Compare consecutive days, retaining evidence for the visible explanation."""
    points = [p for p in points if p.claim.period != "past"]
    if len({p.day for p in points}) < 2:
        return None
    states: list[tuple[str | int, Observation]] = []
    for _, group in groupby(points, key=lambda p: p.day):
        observed = {p.claim.value if compare_values else p.claim.polarity: p for p in group}
        if len(observed) > 1:
            pair = tuple(observed.values())[:2]
            other_day = next(p for p in reversed(points) if p.day != pair[0].day)
            return Trend("同一天有不同说法，无法确定变化顺序。", "先核对同日原话，暂不判断哪条适用于现在。",
                         (*pair, other_day))
        states.append(observed.popitem())
    if len(states) < 3:
        return None
    runs = [list(stage)[-1] for _, stage in groupby(states, key=lambda state: state[0])]
    if len(runs) >= 4 and runs[-4][0] == runs[-2][0] and runs[-3][0] == runs[-1][0]:
        return Trend("不同日期的说法多次反复。", "保留各阶段的记录，使用前先确认现在的情况。",
                     tuple(p for _, p in runs[-4:]))
    earlier = next((p for value, p in reversed(runs[:-1]) if value == runs[-1][0]), None)
    if earlier:
        return Trend("最近的说法又回到了早先的表述。", "核对中间的变化，旧记录未必有误。",
                     (earlier, runs[-2][1], runs[-1][1]))
    if len(runs) >= 2 and states[-1][0] == states[-2][0]:
        changed = next(p for value, p in states if value != states[0][0])
        anchors = dict.fromkeys((states[0][1], changed, states[-2][1], states[-1][1]))
        return Trend("说法发生变化后，最近多日一致。", "可以先核对近期原话，不能仅凭重复认定当前结论。",
                     tuple(anchors))
    return None
