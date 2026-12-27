"""Check the Vite asset list embedded in the published HTML / 校验管理页资源清单。"""
from __future__ import annotations

import base64
import hashlib
from pathlib import Path
import re


def asset_manifest(html: str, refs: list[str]) -> dict[str, str]:
    """Parse the same production index for a ZIP and an installed Dashboard."""
    marker = "data-seekmemory-assets"
    if marker not in html:
        return {}  # Legacy bundles only list entry scripts and styles.
    match = re.search(r'data-seekmemory-assets="v1:([A-Za-z0-9+/=]+)"', html)
    if not match or html.count(marker) != 1:
        raise ValueError("Dashboard 资源清单格式无效")
    try:
        entries = base64.b64decode(match[1], validate=True).decode("ascii").split("\n")
    except ValueError as exc:
        raise ValueError("Dashboard 资源清单无法读取") from exc

    seen = {}
    for entry in entries:
        row = re.fullmatch(r"(assets/[A-Za-z0-9_-][A-Za-z0-9_.-]*) ([a-f0-9]{64})", entry)
        if not row or row[1] in seen:
            raise ValueError("Dashboard 资源清单包含无效或重复条目")
        seen[row[1]] = row[2]
    if any(ref.removeprefix("./") not in seen for ref in refs):
        raise ValueError("Dashboard 资源清单缺少入口文件")
    return seen


def verify_assets(view: Path, html: str, refs: list[str]) -> None:
    """Validate this build only. Older tabs may still need other files in assets/."""
    assets = asset_manifest(html, refs)
    if assets and (view / "assets").is_symlink():
        raise ValueError("Dashboard 资源目录不能是符号链接")
    for name, expected in assets.items():
        path = view / name
        if (path.is_symlink() or not path.is_file() or not path.stat().st_size
                or hashlib.sha256(path.read_bytes()).hexdigest() != expected):
            raise ValueError(f"Dashboard 资源缺失或损坏：{name}")
