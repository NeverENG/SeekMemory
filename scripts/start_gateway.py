"""Start a persistent single-user gateway using the DSH doctor's discovery path.

启动单用户本地网关，默认使用 DSH 诊断工具的发现路径。
"""
from __future__ import annotations

import argparse
from functools import partial
import json
from pathlib import Path
import socket
import sys

if sys.version_info < (3, 10):
    raise SystemExit("需要 Python 3.10 或更新版本。")

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts import gateway_manager as manager  # noqa: E402
from adapters.loopback.server import serve  # noqa: E402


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
    parser = argparse.ArgumentParser(description="SeekMemory 本机单用户网关", allow_abbrev=False)
    parser.add_argument("--version", action="version", help="显示本目录版本并退出",
                        version=f"SeekMemory Gateway (本目录) {manager.GATEWAY_VERSION or 'unknown'}")
    parser.add_argument("--data-dir", metavar="DIRECTORY",
                        help="存放 memory.db 的目录，省略时使用 ~/.seekmemory/kernel，请勿填写空值或文件路径")
    parser.add_argument("--connect-dsh", nargs="?", const="", metavar="PROFILE", help="接入指定或唯一的 DSH 配置")
    parser.add_argument("--strict", action="store_true", help="要求正式包资源、运行版本、协议和队列均就绪，仅限 --doctor")
    parser.add_argument("--json", action="store_true", help="输出只读诊断 JSON，仅限 --doctor")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--doctor", action="store_true", help="只读检查安装、鉴权、平台活动与接入指引")
    modes.add_argument("--status", action="store_true", help="查看连接状态和适配器")
    modes.add_argument("--panel", action="store_true", help="打开现有 Dashboard 管理界面，不修改 DSH")
    modes.add_argument("--launch", action="store_true", help="启动 Dashboard 并自动接入唯一 DSH 配置")
    modes.add_argument("--watch", action="store_true", help="持续刷新连接状态")
    modes.add_argument("--enable-autostart", action="store_true", help="安装并启动当前用户的网关服务")
    modes.add_argument("--disable-autostart", action="store_true", help="停止并移除当前用户的网关服务")
    modes.add_argument("--uninstall", nargs="?", const="", metavar="PROFILE", help="恢复 DSH 配置并关闭自启，保留记忆")
    args = parser.parse_args(manager.menu() if sys.argv[1:] == ["--menu"] else None)
    if (args.strict or args.json) and not args.doctor:
        parser.error("--strict 和 --json 仅可与 --doctor 一起使用。")
    if args.connect_dsh is not None and (args.doctor or args.panel or args.status or args.watch or args.disable_autostart or args.uninstall is not None):
        parser.error("接入只能与前台启动或启用自启一起使用。")
    # Path("") silently selects the working directory. Validate before any setup.
    # 空字符串会被 Path 解释为当前目录，必须在创建目录或接入宿主前拦截。
    folder = None
    if args.data_dir is not None and not args.data_dir.strip():
        hint = "--data-dir 不能为空。使用已有记忆库请指定原目录，首次使用默认目录请省略此参数。"
    else:
        try:
            path = Path(args.data_dir) if args.data_dir is not None else Path.home() / ".seekmemory" / "kernel"
            folder = path.expanduser().resolve()
        except (OSError, RuntimeError, ValueError):
            hint = "无法解析 --data-dir。请核对用户主目录，或指定原数据目录的绝对路径。"
    if folder is None:
        if args.doctor:
            from scripts.gateway_doctor import directory_error
            return directory_error(hint, strict=args.strict, as_json=args.json)
        raise SystemExit(hint)
    if args.doctor:
        from scripts.gateway_doctor import diagnose
        return diagnose(folder, strict=args.strict, as_json=args.json)
    if not (args.status or args.watch or args.disable_autostart or args.uninstall is not None):
        issue = manager.data_directory_issue(folder)
        if issue:
            raise SystemExit(issue)
    launch = args.panel or args.launch
    if launch:
        manager.ensure_dashboard()
    automatic = args.launch and args.connect_dsh is None
    if automatic:
        found = manager.profiles()
        if len(found) == 1:
            args.connect_dsh = found[0]
        elif found:
            print("发现多个配置，未修改。请用 --launch --connect-dsh 配置名 选择。")
        else:
            print("未发现 DSH，本次仅打开管理界面。")
    if args.status or args.watch:
        try:
            return manager.status(folder, args.watch)
        except KeyboardInterrupt:
            return 0
    if args.disable_autostart:
        manager.service(folder, False)
        return 0
    if args.uninstall is not None:
        name = manager.select_profile(args.uninstall)
        manager.adapter(folder, name, "check")
        if sys.platform in ("linux", "darwin"):
            manager.service(folder, False)
        manager.adapter(folder, name, "uninstall")
        return 0
    def connect() -> None:
        if args.connect_dsh is None:
            return
        try:
            manager.adapter(folder, manager.select_profile(args.connect_dsh))
        except SystemExit:
            if not automatic:
                raise
            print("DSH 自动接入未完成。请检查 Node.js 22.16+ 和配置，运行 --doctor 复查。继续打开 Dashboard。", file=sys.stderr)

    try:
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        lock_file = (folder / ".gateway.lock").open("a+b")
    except OSError:
        raise SystemExit("无法创建数据目录或打开 .gateway.lock。请检查 --data-dir 和写入权限。") from None
    with lock_file as handle:
        try:
            manager.lock(handle)
        except OSError:
            if launch:
                from scripts.gateway_dashboard import DashboardUnavailable, open_browser
                try:
                    open_browser(folder, before_launch=connect)
                except DashboardUnavailable as exc:
                    raise SystemExit(str(exc)) from None
                except FileNotFoundError:
                    raise SystemExit("尚未发现管理页。请等待启动完成，核对 --data-dir 后重试 --panel。") from None
                return 0
            parser.error("无法锁定数据目录，可能已有网关在运行。")
        runtime = folder / "runtime.json"
        _check_existing(runtime)
        connect()
        if args.enable_autostart:
            handle.close()
            manager.service(folder, True)
            return 0
        print(f"本地记忆库  {folder / 'memory.db'}", flush=True)
        print("请保留此窗口。按 Ctrl+C 停止网关，已保存的记忆会保留。", flush=True)
        from scripts.gateway_dashboard import dashboard
        serve(folder, quiet=True, companion=partial(dashboard, folder, launch=launch))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
