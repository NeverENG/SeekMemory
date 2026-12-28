"""Randomize paired synthetic answers. Give judges only blind.json."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import secrets

from .open_stories import PROJECTS, UNSEEN
from .life_dialogue import CASES, HOLDOUT, MID, OTHER


def pair(before: Path, after: Path, output: Path, holdout: bool, projects: bool = False) -> None:
    """Check the complete corpus and balance positions without leaking version labels."""
    cases, middle = ((UNSEEN if projects else HOLDOUT, OTHER) if holdout
                     else (PROJECTS if projects else CASES, MID))
    corpus = hashlib.sha256(repr((middle, cases)).encode()).hexdigest()
    baseline, current = (list(map(json.loads, path.read_text(encoding="utf-8").splitlines()))
                         for path in (before, after))
    for run in (baseline, current):
        if (len(run) != len(cases) + 1 or run[0]["corpus"] != corpus
                or run[0]["model"] != baseline[0]["model"]):
            raise ValueError("incompatible runs")
    order = list("AB" * (len(cases) // 2))
    secrets.SystemRandom().shuffle(order)
    rows = []
    for i, (facts, last) in enumerate(cases):
        old, new = baseline[i + 1], current[i + 1]
        turns = len(facts) + len(middle) + 1 if i < 2 else 1
        if any(row["id"] != i or row["turns"] != turns or not row["answer"].strip()
               for row in (old, new)):
            raise ValueError("incomplete case")
        a, b = (new, old) if order[i] == "A" else (old, new)
        rows.append(dict(id=i, facts=facts, last=last, A=a["answer"], B=b["answer"]))
    output.mkdir(parents=True, exist_ok=False)
    for name, data in (("blind", dict(intervening=middle, cases=rows)), ("key", order)):
        (output / f"{name}.json").write_text(json.dumps(data, ensure_ascii=False, indent=2),
                                              encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("before", type=Path)
    parser.add_argument("after", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--holdout", action="store_true")
    parser.add_argument("--projects", action="store_true")
    args = parser.parse_args()
    pair(args.before, args.after, args.output, args.holdout, args.projects)
