"""Read-only evidence timelines. These hints never authorize a revision or retirement."""

from __future__ import annotations

from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from itertools import combinations

from .access_service import AccessService
from .lifecycle_claims import grounded, relation
from .lifecycle_trends import Observation, Trend, describe, switches
from .memory_quality import _normalize
from .owner_facts import owner_facts
from .self_management import PrivateMemories

_ZONE = timezone(timedelta(hours=8))
_LABELS = {"expired": "已过期", "preference": "偏好变化", "conflict": "跨日差异", "similar": "近似表述"}
_NOTES = {
    "expired": ("按宿主日历已超过记录中的有效截止日。", "该事实已不在有效期内，保留历史即可。"),
    "preference": ("不同日期的原话显示偏好程度、方向或首选发生变化。", "核对当时语境，过去的喜好可能仍然成立。"),
    "conflict": ("同一资料项在不同日期出现不同说法。", "核实是情况变化还是记错，不能仅凭先后决定取舍。"),
    "similar": ("措辞不同，但原话指向同一资料值或相同偏好。", "可能是多次独立表达，先核实来源，保留有意义的重复。"),
}


def _local_clock() -> datetime:
    return datetime.now().astimezone()


def _day(value: str, now: datetime | None) -> date | None:
    try:
        instant = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if instant.tzinfo is None or (now is not None and instant > now):
            return None
        return instant.astimezone(_ZONE).date()
    except (ValueError, OverflowError):
        return None


def _point(day: date, code: str | None, event: str = "statement") -> dict:
    return {"date": day.isoformat(), "code": code, "event": event}


def _issue(kind: str, timeline: list[dict], trend: Trend | None = None) -> dict:
    reason, advice = (trend.reason, trend.advice) if trend else _NOTES[kind]
    return {"kind": kind, "reason": reason, "advice": advice, "timeline": timeline}


def _comparison(kind: str, members: list[Observation], *, compare_values: bool) -> dict:
    points = sorted(members, key=lambda item: (item.day, item.code))
    trend = describe(points, compare_values=compare_values) if kind != "similar" else None
    if len(points) > 4:
        # Keep the evidence behind the summary even when the display is capped.
        anchors = list(trend.anchors) if trend and trend.anchors else members[:2]
        others = [p for p in points if p not in anchors]
        if len(anchors) < 4:
            anchors.extend(others[-(4 - len(anchors)):])
        points = sorted(anchors, key=lambda item: (item.day, item.code))
    return _issue(kind, [_point(p.day, p.code) for p in points], trend)


def lifecycle(view: PrivateMemories, access: AccessService, *, today: date | None = None) -> dict | None:
    """Dates denote statements and explicit validity bounds, never inferred event dates."""
    # Match valid_at's host-local calendar day for validity. Compare Source
    # instants before formatting in UTC+8, which can be a different calendar day.
    now = _local_clock() if today is None else None
    window = owner_facts(view, access, lifecycle_day=now.date() if now else today)
    if window is None:
        return None
    slots: dict[str, list[Observation]] = defaultdict(list)
    issues = []
    limited = window.limited
    checked = 0
    for fact in window.facts:
        days = [_day(at, now) for at in fact.timestamps]
        if not days or any(d is None or (today is not None and d > today) for d in days):
            continue
        last = max(d for d in days if d is not None)
        if fact.expired:
            if last <= fact.expired:
                checked += 1
                issues.append(_issue("expired", [_point(last, None), _point(fact.expired, None, "expiry")]))
            continue
        checked += 1
        if not fact.code or not fact.original:
            continue
        claim = grounded(fact.text, fact.original)
        if claim:
            slots[claim.slot].append(Observation(last, fact.code, _normalize(fact.text), claim))

    for slot in slots.values():
        groups = defaultdict(dict)
        ordered = sorted(slot, key=lambda item: (item.day, item.code))
        for first, later in combinations(ordered, 2):
            kind = relation(first.claim, later.claim, distinct_days=first.day < later.day)
            if not kind or (kind == "similar" and first.text == later.text):
                continue
            subject = first.claim if kind == "similar" else None
            if kind == "preference":
                if first.claim.value == later.claim.value:
                    subject = first.claim.value
                elif first.claim.emphasis != "favorite" or later.claim.emphasis != "favorite":
                    continue
            groups[kind, subject].update({first.code: first, later.code: later})
        if ordered[0].claim.slot.startswith("preference:"):
            for chain in switches(ordered):
                limited |= len(chain) > 4
                issues.append(_comparison("preference", chain, compare_values=True))
        for (kind, subject), members in groups.items():
            # Pair comparisons may have omitted an agreeing observation on a
            # conflicting day. Reconstruct just this subject from eligible rows.
            if kind == "preference":
                for item in ordered:
                    eligible = (item.claim.value == subject if subject is not None
                                else item.claim.emphasis == "favorite")
                    if eligible and item.claim.period != "past":
                        members[item.code] = item
            elif kind == "conflict":
                members.update((item.code, item) for item in ordered if item.claim.period != "past")
            limited |= len(members) > 4
            issues.append(_comparison(kind, list(members.values()), compare_values=subject is None))
    issues.sort(key=lambda item: item["timeline"][-1]["date"], reverse=True)
    counts = Counter(item["kind"] for item in issues)
    return {"checked": checked, "limited": limited or len(issues) > 12, "issues": issues[:12],
            **{kind: counts[kind] for kind in _LABELS}}


def _label(point: dict) -> str:
    suffix = "#" + point["code"] if point["code"] else ("截止" if point["event"] == "expiry" else "发言")
    return f"{point['date']} {suffix}"


def summary(report: dict | None) -> str:
    if report is None:
        return "暂时无法核对记忆变迁，请稍后重试。"
    lines = [f"记忆变迁 · 已检查 {report['checked']} 条。发言日按北京时间，截止日按宿主日历。",
             "，".join(f"{label} {report[kind]} 组" for kind, label in _LABELS.items()) + "。"]
    for item in report["issues"][:3]:
        lines.append(_LABELS[item["kind"]] + " · " + " → ".join(map(_label, item["timeline"])))
        if item["reason"] != _NOTES[item["kind"]][0]:
            lines.append(item["reason"])
        lines.append(item["advice"])
    if report["limited"] or len(report["issues"]) > 3:
        lines.append("检查或展示已达上限。可在记忆库核对。")
    lines.append("可发“查看记忆来源 #编号”核实有效条目。本次未修改记忆。")
    return "\n".join(lines)
