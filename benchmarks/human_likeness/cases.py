"""Load frozen synthetic scenes and reject incomplete inputs.

读取冻结的合成场景，拒绝不完整的输入。
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

DEFAULT_SUITE = Path(__file__).resolve().parents[1] / "data" / "human_likeness_v1.json"
ACTIONS = ("reply", "wait", "quiet")
SCENES = ("private", "group")


@dataclass(frozen=True)
class Turn:
    """One line and the observable host cues / 一句对话及平台可观察到的提示。"""

    speaker: str
    text: str
    addressed: bool = False
    owner: bool = False


@dataclass(frozen=True)
class TimingCase:
    """The final turn is the scored decision / 最后一条消息是计分探针。"""

    id: str
    scene: str
    turns: tuple[Turn, ...]
    expected: str
    rubric: str


@dataclass(frozen=True)
class ReplyCase:
    """Shared chat context; the rubric is given only to reviewers.

双方使用同一对话上下文；针对本题的判据只提供给评审。
"""

    id: str
    scene: str
    category: str
    dialogue: tuple[Turn, ...]
    visible_facts: tuple[str, ...]
    rubric: str

    def prompt_input(self) -> dict:
        """Export common inputs without evaluation hints / 导出不含判分提示的共同输入。"""
        return {
            "id": self.id, "scene": self.scene,
            "dialogue": [{"speaker": turn.speaker, "text": turn.text} for turn in self.dialogue],
            "visible_facts": list(self.visible_facts),
        }


@dataclass(frozen=True)
class Suite:
    """Versioned scenes tied to a digest of the actual fixture / 与实际样本摘要绑定的版本化场景。"""

    name: str
    digest: str
    timing: tuple[TimingCase, ...]
    replies: tuple[ReplyCase, ...]


def digest(value: Any) -> str:
    """Hash canonical JSON to bind captures to a fixture or sheet / 用规范 JSON 的摘要绑定样本或题面。"""
    data = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(data.encode("utf-8")).hexdigest()


def read_json(path: Path) -> dict:
    """Read an object without silently accepting duplicate keys / 读取对象，拒绝重复键。"""
    def unique(pairs: list[tuple[str, Any]]) -> dict:
        result: dict = {}
        for key, value in pairs:
            if key in result:
                raise ValueError(f"duplicate JSON field: {key}")
            result[key] = value
        return result

    result = json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=unique)
    if not isinstance(result, dict):
        raise ValueError(f"{path.name} must contain a JSON object")
    return result


def text(value: Any, where: str) -> str:
    """Require non-blank text / 要求非空文本。"""
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{where} must be non-blank text")
    return value


def _rows(value: Any, where: str) -> list[dict]:
    if not isinstance(value, list) or not value or not all(isinstance(row, dict) for row in value):
        raise ValueError(f"{where} must be a non-empty list of objects")
    return value


def _turns(value: Any, where: str, *, cues: bool = False) -> tuple[Turn, ...]:
    turns = []
    for index, row in enumerate(_rows(value, where), 1):
        item = f"{where} turn {index}"
        allowed = {"speaker", "text", "addressed", "owner"} if cues else {"speaker", "text"}
        if row.keys() - allowed:
            raise ValueError(f"{item} has unknown fields")
        addressed, owner = row.get("addressed", False), row.get("owner", False)
        if type(addressed) is not bool or type(owner) is not bool:
            raise ValueError(f"{item} host cues must be booleans")
        turns.append(Turn(text(row.get("speaker"), item), text(row.get("text"), item), addressed, owner))
    return tuple(turns)


def _header(row: dict, seen: set[str]) -> tuple[str, str, str]:
    case_id = text(row.get("id"), "case id")
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,63}", case_id) or case_id in seen:
        raise ValueError(f"invalid or duplicate case id: {case_id}")
    seen.add(case_id)
    scene = row.get("scene")
    if scene not in SCENES:
        raise ValueError(f"{case_id} has an unknown scene")
    return case_id, scene, text(row.get("rubric"), f"{case_id} rubric")


def load_suite(path: Path = DEFAULT_SUITE) -> Suite:
    """Validate both tracks before creating comparable inputs / 生成可比较输入前校验两条评测线。"""
    raw = read_json(path)
    if type(raw.get("schema")) is not int or raw["schema"] != 1:
        raise ValueError("unsupported human-likeness suite schema")
    timing, replies = [], []
    seen: set[str] = set()
    for row in _rows(raw.get("timing"), "timing cases"):
        case_id, scene, rubric = _header(row, seen)
        expected = row.get("expected")
        if expected not in ACTIONS:
            raise ValueError(f"{case_id} has an unknown expected action")
        timing.append(TimingCase(case_id, scene, _turns(row.get("turns"), case_id, cues=True), expected, rubric))
    for row in _rows(raw.get("replies"), "reply cases"):
        case_id, scene, rubric = _header(row, seen)
        facts = row.get("visible_facts")
        if not isinstance(facts, list):
            raise ValueError(f"{case_id} visible_facts must be a list")
        replies.append(ReplyCase(
            case_id, scene, text(row.get("category"), f"{case_id} category"),
            _turns(row.get("dialogue"), case_id), tuple(text(fact, case_id) for fact in facts), rubric,
        ))
    return Suite(text(raw.get("name"), "suite name"), digest(raw), tuple(timing), tuple(replies))
