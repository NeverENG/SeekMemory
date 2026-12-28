"""离线升级或回退 SeekMemory 程序。默认仅预览，不启动宿主，不迁移数据。"""
from __future__ import annotations

import argparse
from contextlib import contextmanager, nullcontext
import hashlib
from io import BytesIO
import json
import os
from pathlib import Path
import re
import stat
import sys
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZipFile
import zlib

if __package__:
    from .check_upgrade import Blocked, Package, assess, installed_release, migration_review, verified_package
    from .release_layout import ASSET_EXTENSIONS, COMMON_FILES, GATEWAY_FILES, RUNTIME_FILES, RUNTIME_PACKAGES
else:
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from check_upgrade import Blocked, Package, assess, installed_release, migration_review, verified_package
    from release_layout import ASSET_EXTENSIONS, COMMON_FILES, GATEWAY_FILES, RUNTIME_FILES, RUNTIME_PACKAGES


_FIXED = COMMON_FILES | GATEWAY_FILES | RUNTIME_FILES
_DEVICE = re.compile(r"(?:aux|nul|con|prn|com[1-9]|lpt[1-9])(?:\..*)?", re.I)
_EXECUTABLE = {"start-gateway.command", "scripts/launch-python.sh"}


def _validate(name: str) -> None:
    if any(part.endswith(".") or _DEVICE.fullmatch(part) for part in name.split("/")):
        raise Blocked("不支持的文件名。")
    if name in _FIXED:
        return
    if name.split("/")[0] in RUNTIME_PACKAGES and re.fullmatch(r"(?:\w+/)+\w+\.py", name, re.ASCII):
        return
    if re.fullmatch(r"persona_seeds/[a-z0-9][a-z0-9._-]+/(?:persona\.json|artwork\.png|LICENSE)", name):
        return
    if re.fullmatch(r"pages/memory/assets/[\w.-]+", name, re.ASCII) and Path(name).suffix in ASSET_EXTENSIONS:
        return
    raise Blocked("发现非发布文件。仅支持独立的程序目录，请勿混放源码、配置或数据。")


def _plain(path: Path) -> None:
    if path.is_symlink() or path.resolve() != path or (path.exists() and os.path.ismount(path)):
        raise Blocked("程序、备份及其内部路径不能是链接或挂载点。")


def _digest(files: dict[str, str]) -> str:
    return hashlib.sha256(json.dumps(files, sort_keys=True).encode()).hexdigest()


def _tree(root: Path, *, include_cache: bool = False) -> str:
    _plain(root)
    if not (root / "metadata.yaml").is_file() or (
        (root / "main.py").is_file() == (root / "scripts/start_gateway.py").is_file()
    ):
        raise Blocked("仅支持已解压的单一程序目录，请勿选择源码或数据目录。")
    files = {}
    total = 0
    dirs = set()
    todo = [root]
    while todo:
        for path in todo.pop().iterdir():
            _plain(path)
            meta = path.lstat()
            if stat.S_ISDIR(meta.st_mode):
                dirs.add(path)
                todo.append(path)
                continue
            if not stat.S_ISREG(meta.st_mode) or meta.st_nlink != 1:
                raise Blocked("发现特殊文件或硬链接。请核对目录。")
            name = path.relative_to(root).as_posix()
            if path.parent.name == "__pycache__" and path.suffix == ".pyc":
                # A running installation creates caches. The retained backup must remain byte-for-byte intact.
                if not include_cache:
                    continue
            else:
                _validate(name)
            total += meta.st_size
            if total > 128 * 1024 * 1024 or len(files) >= 4096:
                raise Blocked("目录超出程序包范围，请核对内容。")
            files[name] = hashlib.sha256(path.read_bytes()).hexdigest()
    allowed = {p for name in files for p in (root / name).parents}
    if any(p not in allowed and not (p.name == "__pycache__" and p.parent in allowed) for p in dirs):
        raise Blocked("程序目录混有其他文件夹，请单独保留数据和配置。")
    return _digest(files)


def stage_package(package: Package, stage: Path | None = None) -> str:
    """Validate the published layout and optionally stage it under a fresh directory."""
    files = {}
    with ZipFile(BytesIO(package.data)) as bundle:
        for entry in bundle.infolist():
            name = entry.filename.removeprefix(package.prefix)
            _validate(name)
            data = bundle.read(entry)
            files[name] = hashlib.sha256(data).hexdigest()
            if stage is not None:
                path = stage / name
                path.parent.mkdir(parents=True, exist_ok=True)
                with path.open("xb") as output:
                    output.write(data)
                if name in _EXECUTABLE:
                    path.chmod(0o755)
    required = COMMON_FILES | RUNTIME_FILES
    if package.prefix:
        required = (required - {"main.py"}) | GATEWAY_FILES
    unexpected = {"main.py"} if package.prefix else GATEWAY_FILES
    if required - files.keys() or files.keys() & unexpected:
        raise Blocked("目标包文件不完整或混用插件和网关，请重新下载完整发行包。")
    return _digest(files)


@contextmanager
def _exclusive(history: Path):
    """An OS lock is released even if the process is interrupted."""
    history.mkdir(mode=0o700, exist_ok=True)
    _plain(history)
    path = history / "lock"
    _plain(path)
    if path.exists() and (not stat.S_ISREG(path.lstat().st_mode) or path.lstat().st_nlink != 1):
        raise Blocked("备份目录锁文件异常。")
    with path.open("a+b") as handle:
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise Blocked("其他升级或回退正在进行，或当前目录不支持加锁。") from None
        yield


def _switch(target: Path, ready: Path, save: Path) -> None:
    """Use sibling renames. Never delete the incumbent, even on double failure."""
    if os.path.lexists(save):
        raise Blocked("备份位置已被占用。请核对升级历史。")
    try:
        target.rename(save)
        ready.rename(target)
    except BaseException:
        if not os.path.lexists(target) and save.is_dir():
            try:
                save.rename(target)
            except OSError:
                raise Blocked("切换中断。原程序已保留，请保持停机并使用 --rollback 恢复。") from None
            print("切换失败，已自动恢复切换前的程序。")
        raise


def _records(history: Path) -> list[Path]:
    if not history.is_dir():
        return []
    return sorted(path for path in history.iterdir() if re.fullmatch(r"[0-9]{8}", path.name))


def _rollback(target: Path, history: Path, confirmed: bool, migration: bool) -> int:
    for record in reversed(_records(history)):
        _plain(record)
        previous = record / "previous"
        _plain(previous)
        if previous.is_dir():
            break
    else:
        raise Blocked("未找到可恢复的程序备份。")
    receipt = record / "receipt.json"
    _plain(receipt)
    if not receipt.is_file() or receipt.stat().st_nlink != 1 or receipt.stat().st_size > 1024:
        raise Blocked("缺少有效的升级记录，请保留备份。")
    expected = json.loads(receipt.read_bytes())
    if not isinstance(expected, dict) or _tree(previous, include_cache=True) != expected.get("before"):
        raise Blocked("程序备份与记录不符，未回退。")
    present = target.exists()
    if present and _tree(target) != expected.get("after"):
        raise Blocked("当前程序已变化，不能覆盖，请先核对目录和备份。")
    old = installed_release(previous)
    print(f"备份 {record.name} · 将恢复 SeekMemory {old.version}。程序回退不会恢复数据库。")
    if present:
        if migration_review(installed_release(target), old, migration):
            return 3
    else:
        # Receipts contain only whole-tree digests. A missing program cannot
        # prove migration compatibility, even after an interrupted switch.
        print("原程序目录缺失，无法核对迁移脚本。请人工核对数据恢复方案并追加 --confirm-migration。")
        if not migration:
            return 3
    if confirmed:
        if os.path.lexists(target) != present:
            raise Blocked("程序目录状态已变化，请重新预览。")
        if present:
            _switch(target, previous, record / "reverted")
        else:
            previous.rename(target)
        print("已恢复原程序。请先核对数据兼容性，再手动启动。")
    else:
        print("程序备份可恢复。请确认旧程序仍兼容当前数据。")
    return 0


def _upgrade(target: Path, history: Path, archive: Path, host: str | None, confirmed: bool,
             migration: bool) -> int:
    before = _tree(target, include_cache=True)
    package = verified_package(archive)
    if not package.prefix and host is None:
        raise Blocked("插件升级需要 --astrbot-version 并填写实际宿主版本。")
    after = stage_package(package)
    code = assess(package, target, host, confirm_migration=migration)
    if code:
        return code
    if _tree(target) == after:
        print("程序文件已一致，无需升级。")
        return 0
    if not confirmed:
        return 0
    with _exclusive(history):
        records = _records(history)
        number = int(records[-1].name) + 1 if records else 1
        record = history / f"{number:08d}"
        record.mkdir(mode=0o700)
        with TemporaryDirectory(dir=record) as tmp:
            stage = Path(tmp) / "program"
            stage.mkdir(mode=stat.S_IMODE(target.stat().st_mode) & 0o777)
            stage_package(package, stage)
            if _tree(stage) != after or _tree(target, include_cache=True) != before:
                raise Blocked("暂存校验失败或原程序已发生变化。未切换。")
            with (record / "receipt.json").open("x", encoding="ascii") as output:
                json.dump({"before": before, "after": after}, output)
                output.flush()
                os.fsync(output.fileno())
            _switch(target, stage, record / "previous")
        print(f"离线升级完成。已保留程序备份 {record.name}，回退时使用 --rollback。请手动启动并验证。")
    return 0


def main() -> int:
    """Preview by default. A stopped host and a separate data backup require explicit confirmation."""
    if sys.version_info < (3, 10):
        print("需要 Python 3.10 或更新版本。")
        return 1
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("archive", nargs="?", type=Path, help="已下载的发布 ZIP")
    parser.add_argument("--installed", type=Path, required=True, help="独立的程序根目录，不是数据目录")
    parser.add_argument("--astrbot-version", help="插件升级时提供实际宿主版本")
    parser.add_argument("--rollback", action="store_true", help="恢复最近一次保留的旧程序")
    parser.add_argument("--confirm-stopped", action="store_true", help="确认已停机、备份数据、核对兼容性并执行程序切换")
    parser.add_argument("--confirm-migration", action="store_true", help="确认已检查迁移脚本差异和恢复方案")
    args = parser.parse_args()
    if args.rollback == bool(args.archive) or (args.rollback and args.astrbot_version):
        parser.error("指定一个 ZIP 或单独使用 --rollback。")
    try:
        path = args.installed.expanduser().absolute()
        target = path.parent.resolve(strict=True) / path.name
        _plain(target)
        if not target.name or target.name in {".", ".."} or Path.cwd().is_relative_to(target):
            raise Blocked("请切换到程序目录之外再运行，明确指定 --installed。")
        history = target.with_name(f".{target.name}.seekmemory-upgrades")
        _plain(history)
        if not args.confirm_stopped:
            print("仅预览。停机并备份完整数据后，追加 --confirm-stopped 才执行。")
        if not args.rollback and not target.is_dir():
            raise Blocked("未发现原程序。若切换曾中断，请使用 --rollback。")
        if args.rollback:
            if not history.is_dir():
                raise Blocked("未找到可恢复的程序备份。")
            with _exclusive(history) if args.confirm_stopped else nullcontext():
                return _rollback(target, history, args.confirm_stopped, args.confirm_migration)
        return _upgrade(target, history, args.archive, args.astrbot_version, args.confirm_stopped,
                        args.confirm_migration)
    except KeyboardInterrupt:
        print("已中断。请检查程序目录，目录缺失时保持停机并使用 --rollback。")
    except Blocked as exc:
        print(f"未执行或未完成  {exc}")
    except (OSError, RuntimeError, ValueError, BadZipFile, EOFError, OverflowError, zlib.error):
        print("未完成。请检查程序目录、校验文件、空间与权限。若原目录缺失，请保持停机并使用 --rollback。")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
