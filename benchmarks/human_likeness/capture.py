"""Validate model and independently written human replies for a frozen suite.

校验同一冻结题集的模型回复及真人独立撰写的回复。
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from .cases import Suite, digest, read_json, text

_MODEL_FORMAT = "human-likeness-capture-v1"
_HUMAN_FORMAT = "human-likeness-human-capture-v1"
_HUMAN_METHOD = "independent-human"


@dataclass(frozen=True)
class Capture:
    """A labeled run and its declared controls / 一次有标签的运行及其声明的控制条件。"""

    label: str
    controls: dict
    answers: dict[str, str | None]


@dataclass(frozen=True)
class HumanCapture:
    """A single independent writer's responses; use a pseudonym / 一位真人独立写的回复，使用评测代号。"""

    author: str
    answers: dict[str, str | None]


def capture_template(suite: Suite) -> dict:
    """List model outputs; null means no usable reply / 列出模型输出，空值表示无有效回复。"""
    return {
        "format": _MODEL_FORMAT, "suite_digest": suite.digest, "label": "",
        "controls": {"model": "", "persona": "", "sampling": {}},
        "answers": dict.fromkeys(case.id for case in suite.replies),
    }


def human_capture_template(suite: Suite) -> dict:
    """Give writers a separate capture format without model settings / 提供不含模型设置的真人回复模板。"""
    return {
        "format": _HUMAN_FORMAT, "suite_digest": suite.digest, "author": "", "method": _HUMAN_METHOD,
        "answers": dict.fromkeys(case.id for case in suite.replies),
    }


def require_fields(value: object, fields: set[str], where: str) -> dict:
    """Read an object with exactly the declared keys / 读取字段恰好符合约定的对象。"""
    if not isinstance(value, dict) or value.keys() != fields:
        raise ValueError(f"{where} must contain exactly the expected fields")
    return value


def model_controls(value: object) -> dict:
    """Validate the settings declared for model runs / 校验声明的模型运行设置。"""
    controls = require_fields(value, {"model", "persona", "sampling"}, "capture controls")
    text(controls["model"], "capture model")
    text(controls["persona"], "capture persona")
    if not isinstance(controls["sampling"], dict):
        raise ValueError("capture sampling must be an object")
    digest(controls)  # Reject non-finite sampling numbers / 拒绝非有限采样数值。
    return controls


def _capture(path: Path, suite: Suite, format_name: str) -> dict:
    raw = read_json(path)
    if raw.get("format") != format_name or raw.get("suite_digest") != suite.digest:
        raise ValueError(f"{path.name}: capture format or suite digest does not match")
    answers = require_fields(raw.get("answers"), {case.id for case in suite.replies}, "capture answers")
    for case_id, answer in answers.items():
        if answer is not None:
            text(answer, f"answer for {case_id}")
    return raw


def load_capture(path: Path, suite: Suite) -> Capture:
    """Read a complete model capture / 读取完整的模型回复集。"""
    raw = _capture(path, suite, _MODEL_FORMAT)
    return Capture(text(raw.get("label"), "capture label").strip(), model_controls(raw.get("controls")), raw["answers"])


def load_human_capture(path: Path, suite: Suite) -> HumanCapture:
    """Require the writer's declaration; labels cannot verify actual authorship.

    要求作者声明来源；标签无法证明确实由真人撰写。
    """
    raw = _capture(path, suite, _HUMAN_FORMAT)
    require_fields(raw, {"format", "suite_digest", "author", "method", "answers"}, "human capture")
    if raw["method"] != _HUMAN_METHOD:
        raise ValueError("reference replies must be independently human-written")
    return HumanCapture(text(raw["author"], "human author pseudonym").strip(), raw["answers"])
