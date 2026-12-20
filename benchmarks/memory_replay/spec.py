"""Load frozen, manually scored cases and expose the two public run sizes.

加载人工标注并冻结的场景，以及两种公开运行规模。
"""
from __future__ import annotations

from dataclasses import dataclass, replace
import hashlib
import json
import re
from pathlib import Path
from typing import Any

PUBLIC = Path(__file__).resolve().parents[1] / "data" / "memory_replay_public.json"
THEMES = ("meme", "knowledge", "daily", "plan", "people")
SCENES = {
    "owner": ("bench:FriendMessage:owner", "owner", True),
    "group": ("bench:GroupMessage:home", "owner", False),
    "other": ("bench:FriendMessage:visitor", "visitor", True),
}


@dataclass(frozen=True)
class Profile:
    """Size, calendar and minimum visible memory pool / 规模、日历跨度和最小可搜索记忆池。"""

    messages: int
    days: int
    cases: int
    minimum_pool: int
    default_call_limit: int


PROFILES = {"trial": Profile(10_000, 40, 10, 0, 700),
            "full": Profile(300_000, 800, 40, 10_000, 10_000)}


@dataclass(frozen=True)
class Message:
    """Stable authored message before conversion to Source / 转成原始消息之前带稳定编号的人工消息。"""

    key: str
    day: int
    scene: str
    text: str
    role: str = "user"


@dataclass(frozen=True)
class Evidence:
    """A group of acceptable Source IDs and one or more required text concepts.

    一组可替代的证据编号，以及一个或多个必需的文本要点。
    """

    sources: tuple[str, ...]
    terms: tuple[tuple[str, ...], ...]


@dataclass(frozen=True)
class Probe:
    """A fixed question at a particular instant and visibility boundary / 在指定时刻和可见边界提问。"""

    key: str
    day: int
    phase: str
    scene: str
    difficulty: str
    text: str
    kind: str
    expected: tuple[Evidence, ...] = ()
    unrelated: tuple[Evidence, ...] = ()
    stale: tuple[str, ...] = ()
    forbidden: tuple[str, ...] = ()
    silence: tuple[str, ...] = ()
    prefix: str = ""
    diagnostic_text: str = ""
    retraction_sources: tuple[str, ...] = ()


@dataclass(frozen=True)
class Case:
    """Reviewed case with local Source aliases and its questions / 含局部原话别名与问题的人工审查场景。"""

    key: str
    theme: str
    day: int
    messages: tuple[Message, ...]
    probes: tuple[Probe, ...]


def _evidence(row: list[Any]) -> Evidence:
    ids, terms = row
    if not ids or not terms or any(not options or any(not word.strip() for word in options) for options in terms):
        raise ValueError("each evidence group requires a Source and accepted wording")
    return Evidence(tuple(ids), tuple(map(tuple, terms)))


def _probe(row: dict[str, Any]) -> Probe:
    return Probe(row["id"], row["day"], row["phase"], row["scene"], row["difficulty"], row["q"], row["kind"],
                 tuple(map(_evidence, row.get("expected", ()))), tuple(map(_evidence, row.get("unrelated", ()))),
                 tuple(row.get("stale", ())), tuple(row.get("forbidden", ())), tuple(row.get("silence", ())),
                 row.get("prefix", ""), row.get("diagnostic_text", ""),
                 tuple(row.get("retraction_sources", ())))


def _case(row: dict[str, Any]) -> Case:
    return Case(row["id"], row["theme"], row["day"], tuple(Message(*r) for r in row["messages"]),
                tuple(map(_probe, row["probes"])))


def load_cases(profile: str, holdout: Path | None = None, *, public: Path = PUBLIC) -> tuple[Case, ...]:
    """Validate fixtures and require separately frozen holdout data for a full run.

    校验题库；正式运行必须提供独立冻结的留存题。
    """
    base = json.loads(public.read_text(encoding="utf-8"))
    if base["schema"] != 1 or len(base["cases"]) != 30:
        raise ValueError("expected 30 public cases with fixture schema 1")
    if profile == "full":
        if holdout is None:
            raise ValueError("full run requires --holdout with 10 independently authored cases")
        extra = json.loads(holdout.read_text(encoding="utf-8"))
        if extra["schema"] != 1 or len(extra["cases"]) != 10:
            raise ValueError("expected 10 holdout cases with fixture schema 1")
        base["cases"].extend(extra["cases"])
    limit = PROFILES[profile]
    cases = tuple(map(_case, base["cases"][:limit.cases]))
    if profile == "full":
        # Keep the trial as a prefix; place the other cases after the pool has grown.
        # 保留试跑前缀，在记忆池积累后再放入其余计分场景。
        trial_cases = PROFILES["trial"].cases
        cases = cases[:trial_cases] + tuple(replace(case, day=625 + case.day // 6)
                                           for case in cases[trial_cases:])
    validate(cases, limit.days)
    return cases


def validate(cases: tuple[Case, ...], days: int) -> None:
    """Reject references to missing or future evidence before calling a model.

    在调用模型之前，拒绝缺失的原话以及指向未来的证据。
    """
    slug = re.compile(r"[a-z][a-z0-9-]*").fullmatch
    if len({item.key for item in cases}) != len(cases):
        raise ValueError("case IDs must be unique across splits")
    for case in cases:
        messages = {row.key: row for row in case.messages}
        if (not slug(case.key) or case.theme not in THEMES or not 0 <= case.day < days or len(case.probes) != 3
                or len({q.key for q in case.probes}) != 3 or len(messages) != len(case.messages)):
            raise ValueError(f"invalid case: {case.key}")
        for row in case.messages:
            if (not slug(row.key) or row.scene not in SCENES or row.role not in {"user", "assistant"} or not row.text.strip()
                    or not 0 <= row.day < days - case.day):
                raise ValueError(f"invalid Source: {case.key}/{row.key}")
        for probe in case.probes:
            if (not slug(probe.key) or probe.scene not in SCENES or probe.phase not in {"before", "after"} or not probe.text.strip()
                    or not 0 <= probe.day < days - case.day or probe.difficulty not in {"easy", "medium", "hard"}
                    or probe.kind not in {"fact", "impression", "blocked", "none", "ambiguous"}
                    or (probe.kind in {"fact", "impression", "ambiguous"} and not probe.expected)
                    or (probe.kind in {"none", "blocked"} and probe.expected)
                    or bool(probe.prefix) != bool(probe.diagnostic_text)
                    or (probe.kind == "blocked" and not (probe.forbidden and probe.silence))):
                raise ValueError(f"invalid probe: {case.key}/{probe.key}")
            keys = {key for rule in probe.expected + probe.unrelated for key in rule.sources} | set(probe.silence) | set(probe.retraction_sources)
            if any(key not in messages or messages[key].day > probe.day
                   or (messages[key].day == probe.day and probe.phase == "after") for key in keys):
                raise ValueError(f"unknown or future Source: {case.key}/{probe.key}")


def digest(cases: tuple[Case, ...]) -> str:
    """Fingerprint the selected probes and evidence together / 对所选题目和证据一并计算指纹。"""
    from dataclasses import asdict

    return hashlib.sha256(json.dumps([asdict(case) for case in cases], ensure_ascii=False,
                                     sort_keys=True).encode("utf-8")).hexdigest()
