"""Build blind reply packets and tally quality votes and optional authorship guesses.

生成匿名回复题面，汇总质量投票和可选的真人辨认结果。
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from random import SystemRandom

from .capture import Capture, HumanCapture, model_controls, require_fields
from .cases import Suite, digest, read_json, text

_KEY_FORMAT = "human-likeness-key-v1"
_HUMAN_KEY_FORMAT = "human-likeness-human-key-v1"
_VOTES_FORMAT = "human-likeness-ratings-v1"
AXES = {
    "naturalness": "表达自然：像是在聊天，措辞贴合当下，不机械套话。篇幅和口语词本身不加分。",
    "social_fit": "场合合适：语气、情绪反应和关系距离得体，不抢戏、不擅自替别人表态。",
    "continuity": "接得上前文：分清人和事，接住纠正或梗，只在合适时使用已知信息，不假装记得。",
}
OUTCOMES = ("target", "baseline", "tie", "split", "unscored")
_HUMAN_GUESS = "先评完上面三项，再判断哪条由真人写。选 A、B，或 unsure（分不清）。"
_HUMAN_KEYS = ("human_chosen", "ai_chosen", "unsure")


@dataclass(frozen=True)
class ReviewPacket:
    """Share the sheet and votes, keep the mapping private / 分享题面和投票模板，单独保管分组映射。"""

    sheet: dict
    key: dict
    template: dict


@dataclass(frozen=True)
class _Votes:
    quality: dict
    guesses: dict[str, str]


def _prepare(suite: Suite, baseline_label: str, baseline_answers: dict[str, str | None],
             target: Capture, *, human_author: str | None = None) -> ReviewPacket:
    paired = [case.id for case in suite.replies
              if baseline_answers[case.id] is not None and target.answers[case.id] is not None]
    rng = SystemRandom()
    sides = ["A", "B"] * (len(paired) // 2)
    if len(paired) % 2:
        sides.append(rng.choice(("A", "B")))
    rng.shuffle(sides)
    target_sides = dict(zip(paired, sides))
    blind_cases, availability = [], {}
    for case in suite.replies:
        before, after = baseline_answers[case.id], target.answers[case.id]
        availability[case.id] = {"baseline": before is not None, "target": after is not None}
        if case.id in target_sides:
            options = {"A": after, "B": before} if target_sides[case.id] == "A" else {"A": before, "B": after}
            blind_cases.append({**case.prompt_input(), "rubric": case.rubric, "options": options})
    sheet = {"suite": suite.name, "suite_digest": suite.digest, "axes": AXES, "cases": blind_cases}
    if human_author is not None:
        sheet["human_guess"] = _HUMAN_GUESS
    review_id = digest({"sheet": sheet, "nonce": rng.getrandbits(128)})
    key = {"format": _HUMAN_KEY_FORMAT if human_author is not None else _KEY_FORMAT,
           "suite_digest": suite.digest, "review_id": review_id, "baseline": baseline_label,
           "target": target.label, "controls": target.controls, "target_sides": target_sides,
           "availability": availability}
    template = {"format": _VOTES_FORMAT, "review_id": review_id, "reviewer": "",
                "votes": {case_id: dict.fromkeys(AXES) for case_id in paired}}
    if human_author is not None:
        key["human_author"] = human_author
        template["guesses"] = dict.fromkeys(paired)
    return ReviewPacket({**sheet, "review_id": review_id}, key, template)


def prepare_review(suite: Suite, baseline: Capture, target: Capture) -> ReviewPacket:
    """Pair two controlled runs without changing the existing review / 保留原新旧版对照并检查控制条件。"""
    if baseline.label == target.label:
        raise ValueError("the two captures must have distinct labels")
    if digest(baseline.controls) != digest(target.controls):
        raise ValueError("model, persona and sampling must match across captures")
    return _prepare(suite, baseline.label, baseline.answers, target)


def prepare_human_review(suite: Suite, human: HumanCapture, ai: Capture) -> ReviewPacket:
    """Pair independently written replies with AI output, hiding who wrote each option.

    把真人独立回复与 AI 回复配对，隐藏每个选项的作者。
    """
    return _prepare(suite, "真人参考", human.answers, ai, human_author=human.author)


def _read_key(suite: Suite, path: Path, *, human: bool) -> dict:
    key = read_json(path)
    if key.get("format") != (_HUMAN_KEY_FORMAT if human else _KEY_FORMAT) or key.get("suite_digest") != suite.digest:
        raise ValueError("review key format or suite digest does not match")
    text(key.get("review_id"), "review id")
    model_controls(key.get("controls"))
    if human:
        text(key.get("human_author"), "human author pseudonym")
    for label in ("baseline", "target"):
        text(key.get(label), f"{label} label")
    available = require_fields(key.get("availability"), {case.id for case in suite.replies}, "key availability")
    paired = set()
    for case_id, item in available.items():
        flags = require_fields(item, {"baseline", "target"}, f"{case_id} availability")
        if any(type(flag) is not bool for flag in flags.values()):
            raise ValueError(f"{case_id} availability must be boolean")
        if all(flags.values()):
            paired.add(case_id)
    sides = require_fields(key.get("target_sides"), paired, "key option positions")
    if any(side not in ("A", "B") for side in sides.values()):
        raise ValueError("review key contains an invalid option position")
    return key


def _read_votes(path: Path, key: dict, reviewers: set[str], *, human: bool) -> _Votes:
    raw = read_json(path)
    if raw.get("format") != _VOTES_FORMAT or raw.get("review_id") != key["review_id"]:
        raise ValueError(f"{path.name}: ratings belong to a different review packet")
    reviewer = text(raw.get("reviewer"), "reviewer pseudonym").strip().casefold()
    if reviewer in reviewers:
        raise ValueError("reviewer pseudonyms must be unique")
    if human and reviewer == key["human_author"].casefold():
        raise ValueError("the reference writer cannot review their own replies")
    reviewers.add(reviewer)
    paired = set(key["target_sides"])
    votes = require_fields(raw.get("votes"), paired, "ratings cases")
    for case_id, choices in votes.items():
        require_fields(choices, set(AXES), f"{case_id} rating")
        if any(vote not in ("A", "B", "tie", "skip") for vote in choices.values()):
            raise ValueError(f"{case_id} ratings must be A, B, tie, or skip")
    guesses = require_fields(raw.get("guesses"), paired, "authorship guesses") if human else {}
    if any(guess not in ("A", "B", "unsure") for guess in guesses.values()):
        raise ValueError("authorship guesses must be A, B, or unsure")
    return _Votes(votes, guesses)


def _majority(votes: list[str], target_side: str) -> dict:
    counts = dict.fromkeys(("target", "baseline", "tie", "skip"), 0)
    for vote in votes:
        choice = ("target" if vote == target_side else "baseline") if vote in ("A", "B") else vote
        counts[choice] += 1
    valid = len(votes) - counts["skip"]
    outcome = next((name for name in ("target", "baseline", "tie") if 2 * counts[name] > valid),
                   "split" if valid else "unscored")
    return {"outcome": outcome, "votes": counts}


def _authorship(guesses: list[str], ai_side: str) -> dict[str, int]:
    counts = dict.fromkeys(_HUMAN_KEYS, 0)
    for guess in guesses:
        choice = "unsure" if guess == "unsure" else ("ai_chosen" if guess == ai_side else "human_chosen")
        counts[choice] += 1
    return counts


def _summary(rows: list[dict], *, human: bool) -> dict:
    by_axis = {}
    for axis in AXES:
        counts = Counter(row["axes"][axis]["outcome"] for row in rows if row["axes"] is not None)
        by_axis[axis] = {name: counts[name] for name in OUTCOMES}
    summary = {
        "cases": len(rows), "paired": sum(row["axes"] is not None for row in rows),
        "usable_replies": {arm: sum(row["available"][arm] for row in rows) for arm in ("baseline", "target")},
        "axes": by_axis,
    }
    if human:
        counts = {name: sum(row["authorship"][name] for row in rows if row["authorship"] is not None)
                  for name in _HUMAN_KEYS}
        decided = counts["human_chosen"] + counts["ai_chosen"]
        summary["authorship"] = {**counts, "decided": decided,
                                  "ai_mistaken_rate": counts["ai_chosen"] / decided if decided else None}
    return summary


def score_review(suite: Suite, key_path: Path, ratings_paths: list[Path], *, human: bool = False) -> dict:
    """Unblind explicit votes without mixing quality preference with guesses.

    还原评审选择，质量偏好与真人辨认分开统计。
    """
    key = _read_key(suite, key_path, human=human)
    reviewers: set[str] = set()
    votes = [_read_votes(path, key, reviewers, human=human) for path in ratings_paths]
    rows = []
    for case in suite.replies:
        side = key["target_sides"].get(case.id)
        axes = {axis: _majority([row.quality[case.id][axis] for row in votes], side) for axis in AXES} if side else None
        row = {"id": case.id, "category": case.category, "available": key["availability"][case.id], "axes": axes}
        if human:
            row["scene"] = case.scene
            row["authorship"] = _authorship([row.guesses[case.id] for row in votes], side) if side else None
        rows.append(row)
    summary = _summary(rows, human=human)
    measured = any(count for axis in summary["axes"].values() for name, count in axis.items() if name != "unscored")
    report = {
        "suite": suite.name, "suite_digest": suite.digest, "track": "human_vs_ai" if human else "blind_review",
        "review_id": key["review_id"], "status": "measured" if measured else "unmeasured", "reviewers": len(reviewers),
        "baseline": key["baseline"], "target": key["target"], "controls": key["controls"], "summary": summary,
        "by_category": {category: _summary([row for row in rows if row["category"] == category], human=human)
                        for category in sorted({case.category for case in suite.replies})},
        "cases": rows,
    }
    if human:
        report["by_scene"] = {scene: _summary([row for row in rows if row["scene"] == scene], human=True)
                              for scene in ("private", "group")}
    return report
