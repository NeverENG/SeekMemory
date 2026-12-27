"""Try real local recall with explicitly supplied facts in a disposable store.

在临时库中体验本地记忆。用户指定要保存的事实，不调用模型。
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

if sys.version_info < (3, 10):
    raise SystemExit("请使用 Python 3.10 或更新版本。macOS 可双击 try-memory.command。")

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from adapters.loopback.runtime import MemoryService  # noqa: E402

SPEAKER = "user(demo)"
HELP = "输入「记住 一句话」「问 一个问题」「重开」或「退出」。"
DEMO = (
    "记住 我周六打算去西湖骑车。",
    "记住 我平时喝咖啡喜欢加燕麦奶。",
    "重开",
    "问 我周六打算去哪里骑车？",
    "问 我的生日是几月？",
)


def _remember(service: MemoryService, text: str) -> None:
    code, captured = service.capture({"text": text, "speaker": SPEAKER})
    if code != 200:
        raise RuntimeError("未能接收这句话。")
    code, plan = service.extract_plan({})
    if code != 200 or plan["source_ids"] != [captured["source_id"]]:
        raise RuntimeError("未能匹配这条消息的来源。")
    # The user supplies the entire fact. Use the host's normal commit path.
    fact = {
        "level": "fact", "text": text, "about": "other",
        "subject_kind": "speaker", "subject_id": SPEAKER,
        "evidence_source_ids": plan["source_ids"], "confidence": 1.0,
    }
    code, result = service.extract_commit({
        "task_id": plan["task_id"], "source_ids": plan["source_ids"],
        "chat_response": {"text": json.dumps([fact], ensure_ascii=False)},
    })
    if code != 200 or result["written"] != 1:
        raise RuntimeError("没有写入新记忆。")
    print("已记住。")


def _run(folder: Path, interactive: bool) -> None:
    demo = iter(DEMO)
    saved: set[str] = set()
    while True:
        service = MemoryService(folder, quiet=True)
        try:
            while True:
                line = input("> ") if interactive else next(demo, "退出")
                line = line.strip()
                if line == "退出":
                    return
                if line == "重开":
                    print("关闭并重新打开临时记忆库。")
                    break
                if not interactive:
                    print(f"\n{line}")
                parts = line.split(maxsplit=1)
                if len(parts) != 2 or parts[0] not in ("记住", "问"):
                    print(HELP)
                    continue
                action, text = parts
                if action == "记住":
                    if text in saved:
                        print("这句话已经记过了。")
                        continue
                    _remember(service, text)
                    saved.add(text)
                    continue
                code, result = service.recall({"query": text, "speaker": SPEAKER, "private": True})
                if code != 200:
                    raise RuntimeError("召回失败。")
                block = result["block"]
                print(f"召回片段  {block}" if block else "没有找到相关记忆。")
        finally:
            service.store.close()


def main() -> int:
    """Run a standalone demonstration / 启动独立体验。"""
    parser = argparse.ArgumentParser(description="SeekMemory 离线体验，退出即清空")
    parser.add_argument("--interactive", action="store_true", help="从空库开始，自己输入事实和问题")
    args = parser.parse_args()
    print("SeekMemory 本地体验 · 临时库，退出即清空")
    print("直接保存指定事实，显示实际召回片段。全程不调用模型。")
    if args.interactive:
        print(HELP)
        print("试试输入「记住 我周六去西湖骑车」，再输入「问 周六去哪里骑车？」")
    try:
        with TemporaryDirectory(prefix="seekmemory-try-") as folder:
            _run(Path(folder), args.interactive)
    except (KeyboardInterrupt, EOFError):
        print()
    except RuntimeError as exc:
        print(exc, file=sys.stderr)
        return 1
    print("临时库已清理。")
    if not args.interactive:
        print(f'自己试试  "{sys.executable}" scripts/try_memory.py --interactive')
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
