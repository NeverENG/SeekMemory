"""Validate bilingual fragments or assemble a local release changelog.

校验双语变更片段，或在本地汇总发布日志。默认只读。
"""
from __future__ import annotations

import argparse
from datetime import date
import os
from pathlib import Path
import re
from tempfile import NamedTemporaryFile

ROOT = Path(__file__).resolve().parents[1]
PENDING = "## Unreleased"
VERSION = r"[0-9]+\.[0-9]+\.[0-9]+(?:-[0-9A-Za-z.-]+)?"


def parse_notes(text: str, name: str) -> tuple[list[str], list[str]]:
    """Require paired bullet lists in a fixed language order / 校验两段条目数量和语言顺序。"""
    zh, en = [], []
    current = None
    for line in text.splitlines():
        if not line.strip():
            continue
        if line == "### 中文" and current is None:
            current = zh
        elif line == "### English" and current is zh:
            current = en
        elif current is not None and line.startswith("- ") and line[2:].strip():
            current.append(line.rstrip())
        else:
            raise ValueError(f"{name}: expected ### 中文, ### English and one-line bullets")
    if not zh or len(zh) != len(en):
        raise ValueError(f"{name}: expected equally many non-empty Chinese and English entries")
    return zh, en


def assemble(root: Path, *, release: str = "", tag: str = "") -> str:
    """Preview pending notes, verify a tag or fold notes into a local release."""
    path = root / "CHANGELOG.md"
    text = path.read_bytes().decode("utf-8")
    newline = "\r\n" if "\r\n" in text else "\n"
    headings = list(re.finditer(r"^## (.+?)\r?$", text, re.M))
    if not headings or headings[0][1] != "Unreleased" or any(h[1] == "Unreleased" for h in headings[1:]):
        raise ValueError("expected one leading Unreleased section")
    history = text[headings[1].start():] if len(headings) > 1 else ""
    pending = text[headings[0].end():len(text) - len(history)].strip()
    zh, en = parse_notes(pending, path.name) if pending else ([], [])

    directory = root / "changelog.d"
    if directory.is_symlink():
        raise ValueError("unexpected changelog.d symlink")
    fragments = []
    for item in sorted(directory.iterdir()):
        if item.name in ("README.md", ".DS_Store"):
            continue
        if item.is_symlink() or not item.is_file() or not re.fullmatch(r"[a-z0-9][a-z0-9-]*\.md", item.name):
            raise ValueError(f"unexpected changelog fragment: {item.name}")
        zh_items, en_items = parse_notes(item.read_text(encoding="utf-8"), item.name)
        zh.extend(zh_items)
        en.extend(en_items)
        fragments.append(item)

    notes = "\n".join(["### 中文", *zh, "", "### English", *en]) if zh else ""
    if tag:
        if notes or len(headings) < 2 or not tag.startswith("v") or headings[1][1].split()[0] != tag[1:]:
            raise ValueError("tag must match the latest release with no pending notes")
        return ""
    if not release:
        return notes
    if not re.fullmatch(VERSION, release) or not notes:
        raise ValueError("expected a release version and pending notes")
    if any(h[1].split()[0] == release for h in headings[1:]):
        raise ValueError(f"duplicate release: {release}")

    prefix = text[:headings[0].start()]
    section = f"{PENDING}\n\n## {release} — {date.today()}\n\n{notes}\n\n"
    updated = prefix + section.replace("\n", newline) + history
    # Publish the complete file before removing consumed fragments.
    with NamedTemporaryFile(dir=root, delete=False) as stream:
        temporary = Path(stream.name)
        try:
            stream.write(updated.encode("utf-8"))
            stream.close()
            temporary.chmod(path.stat().st_mode)
            os.replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)
    for item in fragments:
        item.unlink()
    return notes


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--preview", action="store_true", help="print pending notes")
    mode.add_argument("--release", metavar="VERSION", help="update CHANGELOG.md and consume fragments")
    mode.add_argument("--tag", help="verify a release tag without writing")
    args = parser.parse_args()
    try:
        notes = assemble(ROOT, release=args.release or "", tag=args.tag or "")
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    if args.preview:
        print(notes)


if __name__ == "__main__":
    main()
