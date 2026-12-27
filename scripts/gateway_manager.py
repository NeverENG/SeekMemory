"""Manage local DSH discovery and per-user services / 管理单用户网关与 DSH 接入。"""
from __future__ import annotations

import os
from pathlib import Path
import plistlib
import re
import stat
import subprocess
import sys
import tempfile
import time
from typing import BinaryIO

from adapters.loopback.runtime import APP_VERSION
from scripts.dashboard_assets import verify_assets

ROOT = Path(__file__).resolve().parents[1]
# Keep the version loaded by the running kernel even if files change on disk.
GATEWAY_VERSION = APP_VERSION if (len(APP_VERSION) <= 64 and re.fullmatch(
    r"[0-9]+\.[0-9]+\.[0-9]+(?:-[0-9A-Za-z.-]+)?", APP_VERSION
)) else None
LABEL = "org.seekmemory.gateway"
DSH = ROOT / "adapters/dsh"
PROFILE_NAME = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_-]*")


def data_directory_issue(folder: Path) -> str | None:
    """Detect common path mistakes before setup, without opening or creating user files."""
    try:
        if not stat.S_ISDIR(folder.stat().st_mode):
            return "--data-dir 应指向存放 memory.db 的目录，请勿传入数据库文件。"
        for name in ("memory.db", ".gateway.lock"):
            try:
                mode = (folder / name).stat().st_mode
            except FileNotFoundError:
                continue
            if not stat.S_ISREG(mode):
                return f"--data-dir 中的 {name} 应为普通文件。请核对原数据目录，不要删除或覆盖已有内容。"
    except FileNotFoundError:
        return None  # A fresh installation creates the directory on startup.
    except OSError:
        return "无法访问 --data-dir，请检查上级目录和访问权限。"
    return None


def profile_root() -> Path:
    return Path(os.environ.get("DSH_HOME") or Path.home() / ".dsh") / "profiles"


def profiles() -> list[str]:
    base = profile_root()
    if not base.is_dir():
        return []
    return sorted(p.name for p in base.iterdir() if PROFILE_NAME.fullmatch(p.name)
                  and not p.is_symlink() and (p / "package.json").is_file())


def dsh_setup() -> str:
    """Bound idle Dashboard discovery; never read manifests or expose profile names."""
    try:
        try:
            entries = os.scandir(profile_root())
        except FileNotFoundError:
            return "none"
        candidate = None
        with entries:
            for index, entry in enumerate(entries):
                if index >= 64:
                    return "unknown"
                if not PROFILE_NAME.fullmatch(entry.name) or not entry.is_dir(follow_symlinks=False):
                    continue
                folder = Path(entry.path)
                try:
                    manifest = (folder / "package.json").lstat()
                except FileNotFoundError:
                    continue
                if not stat.S_ISREG(manifest.st_mode):
                    return "unknown"
                if candidate is not None:
                    return "multiple"
                candidate = folder
        if candidate is None:
            return "none"
        modules = candidate / "node_modules"
        link = modules / "dsh-seekmemory"
        try:
            if not stat.S_ISDIR(modules.lstat().st_mode):
                return "unknown"
            installed = link.lstat()
        except FileNotFoundError:
            return "single"
        if stat.S_ISLNK(installed.st_mode) and link.readlink() == DSH and DSH.is_dir():
            return "linked"
    except (OSError, ValueError):
        pass
    return "unknown"


def select_profile(name: str) -> str:
    found = profiles()
    if name and name in found:
        return name
    if not name and len(found) == 1:
        return found[0]
    if not found:
        raise SystemExit("未发现 DSH 配置。请先打开一次宿主，或检查 DSH_HOME。")
    raise SystemExit("请明确指定一个已有的 DSH 配置名，可选 " + "、".join(found))


def menu() -> list[str]:
    """Translate explicit menu choices into the same flags used by the CLI."""
    names = profiles()
    print("SeekMemory  ·  单用户网关")
    print("发现 DSH    " + ("、".join(names) or "暂无配置"))
    print("回车  一键启动并打开 Dashboard（仅有一个 DSH 配置时将备份并接入，请先退出宿主）")
    print("0     仅启动网关       1  终端状态")
    print("2     接入并前台启动   3  接入并启用自启")
    print("4     仅启用自启       5  关闭自启")
    print("6     卸载接入并关闭自启，保留记忆库")
    print("7     打开 Dashboard 管理界面（不修改 DSH）")
    print("8     只读接入自检（无需 Node.js）")
    choice = input("选择操作 > ").strip()
    simple = {"8": ["--doctor"], "": ["--launch"], "0": [], "7": ["--panel"], "1": ["--watch"], "4": ["--enable-autostart"], "5": ["--disable-autostart"]}
    if choice in simple:
        return simple[choice]
    if choice not in ("2", "3", "6"):
        raise SystemExit("未识别的选择，未执行操作。")
    print("请先退出宿主。接入会备份配置并链接当前源码，仅供个人使用。")
    name = select_profile(input("配置名称 > ").strip() if len(names) > 1 else "")
    print("选中 DSH    " + name)
    if choice == "6":
        return ["--uninstall", name]
    return ["--connect-dsh", name] + (["--enable-autostart"] if choice == "3" else [])


def service_file() -> Path:
    if sys.platform == "darwin":
        return Path.home() / "Library/LaunchAgents" / (LABEL + ".plist")
    if sys.platform == "linux":
        base = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
        return base / "systemd/user" / (LABEL + ".service")
    raise SystemExit("自动启动仅支持 macOS 和 Linux 用户服务。")


def definition(folder: Path) -> bytes:
    args = [sys.executable, "-IBS", str(ROOT / "scripts/start_gateway.py"), "--data-dir", str(folder)]
    if sys.platform == "darwin":
        return plistlib.dumps(dict(Label=LABEL, ProgramArguments=args, RunAtLoad=True))

    def quote(value: str) -> str:
        if any(ord(c) < 32 for c in value):
            raise SystemExit("服务路径不能包含控制字符。")
        return '"' + (value.replace('\\', '\\\\').replace('"', '\\"')
                      .replace('%', '%%').replace('$', '$$')) + '"'

    return ("[Unit]\nDescription=SeekMemory local gateway\n[Service]\nExecStart="
            + " ".join(map(quote, args)) + "\n[Install]\nWantedBy=default.target\n").encode()


def service(folder: Path, enable: bool) -> None:
    unit = service_file()
    data = definition(folder)
    if unit.is_symlink() or (unit.exists() and unit.read_bytes() != data):
        raise SystemExit("已有其他启动配置，请核对源码目录、解释器与 --data-dir，未覆盖。")
    if not unit.exists() and not enable:
        return
    created = enable and not unit.exists()
    if created:
        unit.parent.mkdir(parents=True, exist_ok=True)
        with unit.open("xb") as fh:
            fh.write(data)
    try:
        if sys.platform == "darwin":
            domain = f"gui/{os.getuid()}"
            loaded = subprocess.run(["launchctl", "print", domain + "/" + LABEL],
                                    capture_output=True).returncode == 0
            if loaded != enable:
                subprocess.run(["launchctl", "bootstrap" if enable else "bootout", domain, str(unit)], check=True)
        else:
            ctl = ["systemctl", "--user"]
            subprocess.run([*ctl, "daemon-reload"], check=True)
            subprocess.run([*ctl, "enable" if enable else "disable", "--now", unit.name], check=True)
        if not enable:
            unit.unlink()
    except (OSError, subprocess.CalledProcessError):
        if created and sys.platform == "darwin":
            unit.unlink(missing_ok=True)
        raise SystemExit("用户服务操作失败。请检查登录会话与服务管理器，再重试或用 --disable-autostart 清理。") from None
    print("已启用用户自启，请用 --status 检查连接。" if enable else "已关闭用户自启。")


def node_for_dsh() -> bool:
    """Check the optional runtime before launching DSH tools / 启动 DSH 工具前检查可选运行环境。"""
    try:
        version = subprocess.run(["node", "--version"], capture_output=True, timeout=2, check=True)
        match = re.fullmatch(rb"v(\d{1,3})\.(\d{1,3})\.\d{1,4}", version.stdout.strip())
        return bool(match and tuple(map(int, match.groups())) >= (22, 16))
    except (OSError, subprocess.SubprocessError):
        return False


def adapter(folder: Path, name: str, action: str = "connect") -> None:
    if not node_for_dsh():
        raise SystemExit("操作 DSH 配置需要可用的 Node.js 22.16+。请检查 node --version，确认版本和执行权限后重试。")
    try:
        subprocess.run(["node", str(DSH / "tools/connect-local.mjs"), name,
                        str(folder / "runtime.json"), action], check=True)
    except OSError:
        raise SystemExit("无法启动 Node.js，请检查 node --version 和执行权限。") from None
    except subprocess.CalledProcessError:
        raise SystemExit(1) from None


def service_state(folder: Path) -> str:
    unit = service_file()
    if not unit.exists():
        return "○ 未配置"
    if unit.is_symlink() or unit.read_bytes() != definition(folder):
        return "△ 其他配置"
    cmd = (["launchctl", "print", f"gui/{os.getuid()}/{LABEL}"] if sys.platform == "darwin"
           else ["systemctl", "--user", "is-enabled", unit.name])
    try:
        state = subprocess.run(cmd, capture_output=True, timeout=3)
    except (OSError, subprocess.TimeoutExpired):
        return "△ 无法确认"
    return "● 已启用" if state.returncode == 0 else "△ 已写入，未确认启用"


def status(folder: Path, watch: bool) -> int:
    while True:
        if watch and sys.stdout.isatty():
            print("\033[2J\033[H", end="")
        print("SeekMemory  ·  本机连接    " + time.strftime("%H:%M:%S"))
        if sys.platform in ("linux", "darwin"):
            print("用户自启    " + service_state(folder))
        found = profiles()
        if not found:
            print("DSH         未发现配置")
        for name in found:
            link = profile_root() / name / "node_modules/dsh-seekmemory"
            print(f"DSH  {name}    " + ("● 已接入源码" if link.is_symlink() and link.resolve() == DSH
                                       else "△ 其他安装" if link.exists() else "○ 未接入"))
        print("─" * 42, flush=True)
        result = None
        if node_for_dsh():
            try:
                result = subprocess.run(["node", str(DSH / "scripts/doctor.mjs"), "--data-dir", str(folder)])
            except OSError:
                pass
        if result is None:
            from scripts.gateway_doctor import gateway_status
            code = gateway_status(folder)
        else:
            # A real DSH diagnostic failure must remain visible / 保留实际适配器诊断的失败状态。
            code = result.returncode
        if not watch:
            return code
        print("\n每 3 秒刷新    Ctrl+C 退出", flush=True)
        time.sleep(3)


def lock(handle: BinaryIO, *, wait: bool = False) -> None:
    """Serialize builds or claim exclusive ownership of a gateway."""
    if os.name == "nt":
        import msvcrt
        msvcrt.locking(handle.fileno(), msvcrt.LK_LOCK if wait else msvcrt.LK_NBLCK, 1)
    else:
        import fcntl
        fcntl.flock(handle, fcntl.LOCK_EX if wait else fcntl.LOCK_EX | fcntl.LOCK_NB)


def _complete(view: Path) -> bool:
    """Require loadable Vite entry assets, including both license notices."""
    try:
        html = (view / "index.html").read_text(encoding="utf-8")
        refs = re.findall(r'(?:src|href)="([^"]+)"', html)
        if not all(any(ref.endswith(ext) for ref in refs) for ext in (".js", ".css")):
            return False
        if not all(re.fullmatch(r"\./assets/[\w.-]+", ref) for ref in refs):
            return False
        verify_assets(view, html, refs)
        for name in [*refs, "LICENSES.md", "ASSET-LICENSES.txt"]:
            path = view / name
            if not path.is_file() or not path.stat().st_size:
                return False
        return True
    except (OSError, ValueError):
        return False


def _build_needed(folder: Path, view: Path) -> tuple[bool, bool]:
    complete = _complete(view)
    if not (folder / "package.json").is_file():
        if not complete:
            raise SystemExit("Dashboard 资源不完整，请重新安装完整版本。")
        return False, False
    index = view / "index.html"
    built = index.stat().st_mtime_ns if index.is_file() else 0
    vite = folder / "node_modules/.bin/vite"
    installed = built or (vite.stat().st_mtime_ns if vite.is_file() else 0)
    dependencies = ("package.json", "pnpm-lock.yaml", "pnpm-workspace.yaml")
    changed = any(p.is_file() and p.stat().st_mtime_ns > installed
                  for p in (folder / name for name in dependencies))
    inputs = [folder / "index.html", folder / "vite.config.ts", *folder.glob("tsconfig*.json")]
    for tree in (folder / "src", folder / "public"):
        inputs.extend((tree, *tree.rglob("*")))
    stale = not complete or changed or any(p.exists() and p.stat().st_mtime_ns > built for p in inputs)
    return stale, changed or not vite.is_file()


def _publish_dashboard(folder: Path, view: Path) -> None:
    view.parent.mkdir(exist_ok=True)
    # Vite empties its output directory. Never build over a live UI.
    with tempfile.TemporaryDirectory(dir=view.parent) as temp:
        stage = Path(temp)
        subprocess.run(["pnpm", "build", "--outDir", str(stage)], check=True, cwd=folder)
        if not _complete(stage):
            raise SystemExit("Dashboard 构建产物不完整，请检查构建日志。")
        (view / "assets").mkdir(parents=True, exist_ok=True)
        for path in (stage / "assets").iterdir():
            path.replace(view / "assets" / path.name)
        for name in ("LICENSES.md", "ASSET-LICENSES.txt", "index.html"):
            (stage / name).replace(view / name)


def ensure_dashboard() -> None:
    """Refresh before touching DSH or memory. Keep lazy chunks for open tabs."""
    folder = ROOT / "dashboard"
    view = ROOT / "pages/memory"
    try:
        if not _build_needed(folder, view)[0]:
            return
        guard = ROOT / ".tmp/dashboard-build.lock"
        guard.parent.mkdir(exist_ok=True)
        with guard.open("a+b") as handle:
            lock(handle, wait=True)
            stale, install = _build_needed(folder, view)
            if not stale:
                return
            print("Dashboard 缺少资源或有更新，正在构建，请稍候…", flush=True)
            if install:
                subprocess.run(["pnpm", "install", "--frozen-lockfile"], check=True, cwd=folder)
            _publish_dashboard(folder, view)
    except (OSError, subprocess.CalledProcessError):
        raise SystemExit("构建失败。请检查写入权限、Node.js 和 pnpm，在 dashboard 目录运行 pnpm install --frozen-lockfile 与 pnpm build。") from None
