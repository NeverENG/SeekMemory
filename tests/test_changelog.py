"""Exercise release preparation in disposable source trees."""

from __future__ import annotations

from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.changelog import assemble  # noqa: E402

HISTORY = "## 0.1.0 — 2026-01-01\n\nPublished history.\n"
FIRST = "### 中文\n- 既有\n\n### English\n- Existing\n"
SECOND = "### 中文\n- 新增\n\n### English\n- Added\n"


class ChangelogTest(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.notes = self.root / "changelog.d"
        self.notes.mkdir()
        self.log = self.root / "CHANGELOG.md"
        self.original = ("# 日志\n\n## Unreleased\n\n" + FIRST + "\n" + HISTORY).encode()
        self.log.write_bytes(self.original)
        self.fragment = self.notes / "abc.md"
        self.fragment.write_text(SECOND, encoding="utf-8")

    def test_preview_and_release_preserve_existing_notes_and_history(self) -> None:
        readme = self.notes / "README.md"
        readme.write_text("Instructions", encoding="utf-8")
        last = self.notes / "xyz.md"
        last.write_text("### 中文\n- 最后\n### English\n- Last", encoding="utf-8")
        preview = assemble(self.root)
        self.assertEqual(preview, "### 中文\n- 既有\n- 新增\n- 最后\n\n### English\n- Existing\n- Added\n- Last")
        self.assertEqual(self.log.read_bytes(), self.original)
        self.assertTrue(self.fragment.exists())
        with self.assertRaises(ValueError):
            assemble(self.root, tag="v0.1.0")
        assemble(self.root, release="0.2.0-rc.1")
        result = self.log.read_text(encoding="utf-8")
        self.assertIn("## Unreleased\n\n## 0.2.0-rc.1 — ", result)
        self.assertTrue(result.endswith(preview + "\n\n" + HISTORY))
        self.assertEqual(list(self.notes.iterdir()), [readme])
        self.assertEqual(assemble(self.root), "")
        assemble(self.root, tag="v0.2.0-rc.1")
        with self.assertRaises(ValueError):
            assemble(self.root, tag="v0.1.0")
        with self.assertRaises(ValueError):
            assemble(self.root, release="0.2.0")

    def test_invalid_fragment_or_duplicate_version_never_consumes_notes(self) -> None:
        with self.assertRaises(ValueError):
            assemble(self.root, release="0.1.0")
        bad = self.notes / "bad.md"
        for text in ("", "### 中文\n- 无翻译", SECOND + "- Extra", SECOND + "## 0.2.0"):
            with self.subTest(text=text):
                bad.write_text(text, encoding="utf-8")
                with self.assertRaisesRegex(ValueError, "bad.md"):
                    assemble(self.root, release="0.2.0")
                self.assertEqual(self.log.read_bytes(), self.original)
                self.assertTrue(self.fragment.exists())
                self.assertTrue(bad.exists())
