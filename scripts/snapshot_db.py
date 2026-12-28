"""Atomically publish a consistent SQLite snapshot, including WAL contents.

原子发布包含 WAL 内容的一致 SQLite 快照。
"""
from __future__ import annotations
import argparse
from contextlib import closing
import os
import sqlite3
import sys
import tempfile
from pathlib import Path


if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from store.sqlite import verify_snapshot  # noqa: E402


def _require_fresh(path: Path) -> None:
    for suffix in ("", "-wal", "-shm", "-journal"):
        try:
            Path(str(path) + suffix).lstat()
        except FileNotFoundError:
            continue
        raise FileExistsError("目标或 SQLite 日志已存在。请改用独立的新路径，不要删除日志。")


def snapshot(source: str, destination: str) -> None:
    """Close both handles before publishing; failures preserve the old destination.

关闭两端连接后才发布，失败保留原目标文件。
    """
    src_path = Path(source).expanduser().resolve()
    dst_path = Path(destination).expanduser().absolute()
    if not src_path.exists():
        raise FileNotFoundError(str(src_path))
    if src_path == dst_path.resolve() or (dst_path.exists() and src_path.samefile(dst_path)):
        raise ValueError("snapshot source and destination must differ")
    dst_path.parent.mkdir(parents=True, exist_ok=True)
    _require_fresh(dst_path)
    descriptor, name = tempfile.mkstemp(prefix=f".{dst_path.name}.", suffix=".tmp", dir=dst_path.parent)
    os.close(descriptor)
    temporary = Path(name)
    try:
        with closing(sqlite3.connect(src_path.as_uri() + "?mode=ro", uri=True)) as src:
            with closing(sqlite3.connect(temporary)) as dst:
                src.backup(dst)
        # Verify the standalone file, ignoring any temporary journal. Never
        # open the destination through SQLite, which might replay stale WAL.
        with closing(sqlite3.connect(temporary.as_uri() + "?immutable=1", uri=True)) as db:
            verify_snapshot(db)
        _require_fresh(dst_path)
        # Atomic no-clobber publication on the same filesystem. A concurrent
        # writer creating the target must not lose its database to replace().
        os.link(temporary, dst_path)
    finally:
        temporary.unlink(missing_ok=True)


def main() -> int:
    """Snapshot the supplied database and report the destination after success.

    为给定数据库创建快照，成功后报告目标。
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True)
    parser.add_argument("--destination", required=True, help="独立的新文件路径，不能有同名数据库或日志")
    args = parser.parse_args()
    try:
        snapshot(args.source, args.destination)
    except FileExistsError:
        print("目标或日志已存在。保留原文件，换用全新备份路径。", file=sys.stderr)
        return 1
    print(f"snapshot: {args.destination}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
