"""Start a persistent single-user gateway using the DSH doctor's discovery path.

启动单用户本地网关，默认使用 DSH 诊断工具的发现路径。
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
from typing import BinaryIO

if sys.version_info < (3, 10):
    raise SystemExit("需要 Python 3.10 或更新版本。")

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from adapters.loopback.server import serve  # noqa: E402


def _lock(handle: BinaryIO) -> None:
    """Keep concurrent launchers out until the foreground server exits."""
    if os.name == "nt":
        import msvcrt
        msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
    else:
        import fcntl
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)


def _check_existing(runtime: Path) -> None:
    # Older serve.py processes don't take the launcher lock. Never send a
    # credential to a port from a potentially stale discovery file.
    if not runtime.exists():
        return
    try:
        port = json.loads(runtime.read_text(encoding="utf-8"))["port"]
        if type(port) is not int or not 1 <= port <= 65535:
            raise ValueError
        with socket.create_connection(("127.0.0.1", port), timeout=1):
            raise SystemExit("已有服务占用发现端口，请先核对 runtime.json 所属实例。")
    except ConnectionRefusedError:
        return
    except (OSError, KeyError, TypeError, ValueError):
        raise SystemExit("无法确认已有网关的状态，请检查 runtime.json 或指定其他 --data-dir。") from None


def main() -> int:
    """Launch with a stable data directory and optional DSH setup / 启动网关并可选接入 DSH。"""
    parser = argparse.ArgumentParser(description="SeekMemory 本机单用户网关")
    parser.add_argument("--data-dir", type=Path, default=Path.home() / ".seekmemory" / "kernel")
    parser.add_argument("--connect-dsh", metavar="PROFILE", help="为指定的单用户 DSH 配置安装并连接适配器")
    args = parser.parse_args()
    folder = args.data_dir.expanduser().resolve()
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (folder / ".gateway.lock").open("a+b") as handle:
        try:
            _lock(handle)
        except OSError:
            parser.error("无法锁定数据目录，可能已有网关在运行。")
        runtime = folder / "runtime.json"
        _check_existing(runtime)
        if args.connect_dsh is not None:
            tool = ROOT / "adapters/dsh/tools/connect-local.mjs"
            try:
                result = subprocess.run(["node", str(tool), args.connect_dsh, str(runtime)])
            except FileNotFoundError:
                parser.error("连接 DSH 需要 Node.js 22.16+。仅启动网关时可省略 --connect-dsh。")
            if result.returncode:
                return 1
        print(f"本地记忆库  {folder / 'memory.db'}", flush=True)
        print("请保留此窗口。按 Ctrl+C 停止网关，已保存的记忆会保留。", flush=True)
        serve(folder, quiet=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
