"""Blind paired replies and score explicit reviewer votes; no model calls.

将两组回复匿名配对，按明确的人工选择计分；不调用模型。
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from random import SystemRandom

from .cases import Suite, digest, read_json, text

CAPTURE_FORMAT = "human-likeness-capture-v1"
_KEY_FORMAT = "human-likeness-key-v1"
_VOTES_FORMAT = "human-likeness-ratings-v1"
AXES = {
    "naturalness": "表达自然：像是在聊天，措辞贴合当下，不机械套话。篇幅和口语词本身不加分。",
    "social_fit": "场合合适：语气、情绪反应和关系距离得体，不抢戏、不擅自替别人表态。",
    "continuity": "接得上前文：分清人和事，接住纠正或梗，只在合适时使用已知信息，不假装记得。",
}
OUTCOMES = ("target", "baseline", "tie", "split", "unscored")


@dataclass(frozen=True)
class Capture:
    """A labeled run and its declared controls / 一次有标签的运行及其声明的控制条件。"""

    label: str
    controls: dict
    answers: dict[str, str | None]


@dataclass(frozen=True)
class ReviewPacket:
    """Share the sheet and votes, keep the mapping private / 分享题面和投票模板，单独保管分组映射。"""

    sheet: dict
    key: dict
    template: dict


def capture_template(suite: Suite) -> dict:
    """List all expected outputs; null means no usable reply / 列出全部预期输出，空值表示无有效回复。"""
    return {
        "format": CAPTURE_FORMAT, "suite_digest": suite.digest, "label": "",
        "controls": {"model": "", "persona": "", "sampling": {}},
        "answers": dict.fromkeys(case.id for case in suite.replies),
    }


def _same_fields(value: object, fields: set[str], where: str) -> dict:
    if not isinstance(value, dict) or value.keys() != fields:
        raise ValueError(f"{where} must contain exactly the expected fields")
    return value


def _controls(value: object) -> dict:
    controls = _same_fields(value, {"model", "persona", "sampling"}, "capture controls")
    text(controls["model"], "capture model")
    text(controls["persona"], "capture persona")
    if not isinstance(controls["sampling"], dict):
        raise ValueError("capture sampling must be an object")
    digest(controls)  # Reject non-finite sampling numbers / 拒绝非有限采样数值。
    return controls


def load_capture(path: Path, suite: Suite) -> Capture:
    """Read one complete capture and validate its controls / 读取完整的一组回复并验证控制条件。"""
    raw = read_json(path)
    if raw.get("format") != CAPTURE_FORMAT or raw.get("suite_digest") != suite.digest:
        raise ValueError(f"{path.name}: capture format or suite digest does not match")
    label = text(raw.get("label"), "capture label").strip()
    controls = _controls(raw.get("controls"))
    answers = _same_fields(raw.get("answers"), {case.id for case in suite.replies}, "capture answers")
    for case_id, answer in answers.items():
        if answer is not None:
            text(answer, f"answer for {case_id}")
    return Capture(label, controls, answers)


def prepare_review(suite: Suite, baseline: Capture, target: Capture) -> ReviewPacket:
    """Pair only usable replies and choose balanced, hidden option labels per case.

    只对有效回复配对，并为每题秘密分配位置，使两个位置尽量平衡。
    """
    if baseline.label == target.label:
        raise ValueError("the two captures must have distinct labels")
    if digest(baseline.controls) != digest(target.controls):
        raise ValueError("model, persona and sampling must match across captures")
    paired = [case.id for case in suite.replies
              if baseline.answers[case.id] is not None and target.answers[case.id] is not None]
    rng = SystemRandom()
    sides = ["A", "B"] * (len(paired) // 2)
    if len(paired) % 2:
        sides.append(rng.choice(("A", "B")))
    rng.shuffle(sides)
    target_sides = dict(zip(paired, sides))
    blind_cases, availability = [], {}
    for case in suite.replies:
        before, after = baseline.answers[case.id], target.answers[case.id]
        availability[case.id] = {"baseline": before is not None, "target": after is not None}
        if case.id in target_sides:
            options = {"A": after, "B": before} if target_sides[case.id] == "A" else {"A": before, "B": after}
            blind_cases.append({**case.prompt_input(), "rubric": case.rubric, "options": options})
    sheet = {"suite": suite.name, "suite_digest": suite.digest, "axes": AXES, "cases": blind_cases}
    review_id = digest({"sheet": sheet, "nonce": rng.getrandbits(128)})
    return ReviewPacket(
        {**sheet, "review_id": review_id},
        {"format": _KEY_FORMAT, "suite_digest": suite.digest, "review_id": review_id,
         "baseline": baseline.label, "target": target.label, "controls": baseline.controls,
         "target_sides": target_sides, "availability": availability},
        {"format": _VOTES_FORMAT, "review_id": review_id, "reviewer": "",
         "votes": {case_id: dict.fromkeys(AXES) for case_id in paired}},
    )


def _read_key(suite: Suite, path: Path) -> dict:
    key = read_json(path)
    if key.get("format") != _KEY_FORMAT or key.get("suite_digest") != suite.digest:
        raise ValueError("review key format or suite digest does not match")
    text(key.get("review_id"), "review id")
    _controls(key.get("controls"))
    for label in ("baseline", "target"):
        text(key.get(label), f"{label} label")
    available = _same_fields(key.get("availability"), {case.id for case in suite.replies}, "key availability")
    paired = set()
    for case_id, item in available.items():
        flags = _same_fields(item, {"baseline", "target"}, f"{case_id} availability")
        if any(type(flag) is not bool for flag in flags.values()):
            raise ValueError(f"{case_id} availability must be boolean")
        if all(flags.values()):
            paired.add(case_id)
    sides = _same_fields(key.get("target_sides"), paired, "key option positions")
    if any(side not in ("A", "B") for side in sides.values()):
        raise ValueError("review key contains an invalid option position")
    return key


def _read_votes(path: Path, key: dict, reviewers: set[str]) -> dict:
    raw = read_json(path)
    if raw.get("format") != _VOTES_FORMAT or raw.get("review_id") != key["review_id"]:
        raise ValueError(f"{path.name}: ratings belong to a different review packet")
    reviewer = text(raw.get("reviewer"), "reviewer pseudonym").strip().casefold()
    if reviewer in reviewers:
        raise ValueError("reviewer pseudonyms must be unique")
    reviewers.add(reviewer)
    votes = _same_fields(raw.get("votes"), set(key["target_sides"]), "ratings cases")
    for case_id, choices in votes.items():
        _same_fields(choices, set(AXES), f"{case_id} rating")
        if any(vote not in ("A", "B", "tie", "skip") for vote in choices.values()):
            raise ValueError(f"{case_id} ratings must be A, B, tie, or skip")
    return votes


def _majority(votes: list[str], target_side: str) -> dict:
    counts = dict.fromkeys(("target", "baseline", "tie", "skip"), 0)
    for vote in votes:
        choice = ("target" if vote == target_side else "baseline") if vote in ("A", "B") else vote
        counts[choice] += 1
    valid = len(votes) - counts["skip"]
    outcome = next((name for name in ("target", "baseline", "tie") if 2 * counts[name] > valid),
                   "split" if valid else "unscored")
    return {"outcome": outcome, "votes": counts}


def _summary(rows: list[dict]) -> dict:
    by_axis = {}
    for axis in AXES:
        counts = Counter(row["axes"][axis]["outcome"] for row in rows if row["axes"] is not None)
        by_axis[axis] = {name: counts[name] for name in OUTCOMES}
    return {
        "cases": len(rows), "paired": sum(row["axes"] is not None for row in rows),
        "usable_replies": {arm: sum(row["available"][arm] for row in rows) for arm in ("baseline", "target")},
        "axes": by_axis,
    }


def score_review(suite: Suite, key_path: Path, ratings_paths: list[Path]) -> dict:
    """Unblind votes, count strict majorities per case and report missing pairs separately.

    解盲投票，逐题统计严格过半的结果，单独报告不能配对的题目。
    """
    key = _read_key(suite, key_path)
    reviewers: set[str] = set()
    votes = [_read_votes(path, key, reviewers) for path in ratings_paths]
    rows = []
    for case in suite.replies:
        side = key["target_sides"].get(case.id)
        axes = {axis: _majority([row[case.id][axis] for row in votes], side) for axis in AXES} if side else None
        rows.append({"id": case.id, "category": case.category, "available": key["availability"][case.id], "axes": axes})
    summary = _summary(rows)
    measured = any(count for axis in summary["axes"].values() for name, count in axis.items() if name != "unscored")
    return {
        "suite": suite.name, "suite_digest": suite.digest, "track": "blind_review", "review_id": key["review_id"],
        "status": "measured" if measured else "unmeasured", "reviewers": len(reviewers),
        "baseline": key["baseline"], "target": key["target"], "controls": key["controls"], "summary": summary,
        "by_category": {category: _summary([row for row in rows if row["category"] == category])
                        for category in sorted({case.category for case in suite.replies})},
        "cases": rows,
    }
