"""Exercise the offline first-run experience through its CLI."""

import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

CLI = Path(__file__).resolve().parents[1] / "scripts" / "try_memory.py"


class TryMemoryTest(unittest.TestCase):
    def run_cli(self, *args: str, commands: str = "") -> str:
        with tempfile.TemporaryDirectory() as folder:
            sentinel = Path(folder) / "memory.db"
            sentinel.write_bytes(b"untouched")
            result = subprocess.run(
                [sys.executable, "-B", "-S", str(CLI), *args],
                cwd=folder, input=commands, text=True, capture_output=True, timeout=15,
                env={**os.environ, "TMPDIR": folder, "TEMP": folder, "TMP": folder},
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(sentinel.read_bytes(), b"untouched")
            self.assertEqual(list(Path(folder).iterdir()), [sentinel])
            return result.stdout

    def test_demo_recalls_after_reopen_and_reports_a_miss(self):
        output = self.run_cli()
        self.assertIn("重新打开", output)
        self.assertIn("西湖", output.split("重新打开", 1)[1])
        self.assertIn("没有找到相关记忆", output)

    def test_interactive_session_starts_empty_and_survives_reopen(self):
        output = self.run_cli("--interactive", commands=(
            "问 周六去哪里骑车？\n记住 我周六去青山湖骑车。\n重开\n问 周六去哪里骑车？\n退出\n"
        ))
        self.assertIn("没有找到相关记忆", output)
        self.assertIn("青山湖", output.split("重新打开", 1)[1])
        self.assertNotIn("西湖", output.split("重新打开", 1)[1])

    def test_duplicate_after_reopen_is_skipped_and_session_stays_usable(self):
        output = self.run_cli("--interactive", commands=(
            "记住 我喜欢喝拿铁。\n重开\n记住 我喜欢喝拿铁。\n问 我喜欢喝什么？\n"
        ))
        self.assertEqual(output.count("已记住。"), 1)
        self.assertIn("已经记过", output)
        self.assertIn("拿铁", output)

    def test_invalid_commands_and_eof_leave_no_data(self):
        output = self.run_cli("--interactive", commands="记住\n问\n无效指令\n问 你记得什么？\n")
        self.assertIn("没有找到相关记忆", output)
        self.assertNotIn("已记住", output)
