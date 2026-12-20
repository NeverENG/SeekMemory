"""Persist and resume only completed replay days / 保存并恢复已完成的重放日。"""
from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
from typing import Callable


@dataclass(frozen=True)
class Checkpoint:
    """The last committed replay point and its paired database / 最近一次已完成的重放时点及配对数据库。"""

    database: Path
    days: int
    report: dict
    corpus_sha256: str


def load_checkpoint(folder: Path) -> Checkpoint:
    """Read the atomic checkpoint pointer; never open the unfinished working store.

    读取原子检查点指针，不打开尚未完成的工作库。
    """
    data = json.loads((folder / "checkpoint.json").read_text(encoding="utf-8"))
    days = data["days"]
    if data.get("schema") != 1 or type(days) is not int or days < 1 or data.get("slot") not in (0, 1):
        raise ValueError("invalid replay checkpoint")
    database = folder / f"checkpoint-{data['slot']}.db"
    report = data["report"]
    if not database.is_file() or report.get("completed_days") != days:
        raise ValueError("missing or mismatched replay checkpoint")
    return Checkpoint(database, days, report, data["corpus_sha256"])


def save_checkpoint(folder: Path, backup: Callable[[Path], None], days: int,
                    report: dict, corpus_sha256: str, model: dict) -> None:
    """Publish a SQLite backup and scores together; retain the last valid pair on failure.

    一起发布 SQLite 备份与评分，失败时保留上一组有效结果。
    """
    pointer = folder / "checkpoint.json"
    slot = 0 if not pointer.exists() else 1 - int(json.loads(pointer.read_text(encoding="utf-8"))["slot"])
    working = folder / "checkpoint-writing.db"
    backup(working)
    working.replace(folder / f"checkpoint-{slot}.db")
    pending = pointer.with_suffix(".tmp")
    data = {"schema": 1, "days": days, "slot": slot, "corpus_sha256": corpus_sha256,
            "report": {**report, "model": model}}
    pending.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    pending.replace(pointer)
