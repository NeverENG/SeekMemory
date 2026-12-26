"""Manage local DSH discovery and per-user services / 管理单用户网关与 DSH 接入。"""
from __future__ import annotations

import os
from pathlib import Path
import plistlib
import re
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
LABEL = "org.seekmemory.gateway"
DSH = ROOT / "adapters/dsh"


def profile_root() -> Path:
    return Path(os.environ.get("DSH_HOME") or Path.home() / ".dsh") / "profiles"


def profiles() -> list[str]:
    base = profile_root()
    if not base.is_dir():
        return []
    return sorted(p.name for p in base.iterdir() if re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]*", p.name)
                  and not p.is_symlink() and (p / "package.json").is_file())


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
    print("回车  前台启动         1  终端状态")
    print("2     接入并前台启动   3  接入并启用自启")
    print("4     仅启用自启       5  关闭自启")
    print("6     卸载接入并关闭自启，保留记忆库")
    print("7     打开图形面板（只读）")
    choice = input("选择操作 > ").strip()
    simple = {"": [], "7": ["--panel"], "1": ["--watch"], "4": ["--enable-autostart"], "5": ["--disable-autostart"]}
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


def adapter(folder: Path, name: str, action: str = "connect") -> None:
    try:
        subprocess.run(["node", str(DSH / "tools/connect-local.mjs"), name,
                        str(folder / "runtime.json"), action], check=True)
    except FileNotFoundError:
        raise SystemExit("连接 DSH 需要 Node.js 22.16+。") from None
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
        try:
            result = subprocess.run(["node", str(DSH / "scripts/doctor.mjs"), "--data-dir", str(folder)])
        except FileNotFoundError:
            print("诊断需要 Node.js 22.16+。")
            return 1
        if not watch:
            return result.returncode
        print("\n每 3 秒刷新    Ctrl+C 退出", flush=True)
        time.sleep(3)


def panel(folder: Path) -> int:
    """Start a separate local viewer without taking the gateway lock."""
    import webbrowser

    try:
        child = subprocess.Popen(["node", str(DSH / "tools/panel.mjs"), str(folder / "runtime.json")],
                                 stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    except FileNotFoundError:
        raise SystemExit("图形面板需要 Node.js 22.16+。") from None
    with child:
        try:
            url = child.stdout.readline().strip()
            if not re.fullmatch(r"http://127[.]0[.]0[.]1:[0-9]+/[a-f0-9]{48}/", url):
                raise SystemExit("无法打开图形面板。请检查 Node.js 版本。")
            print("图形面板已启动，按 Ctrl+C 关闭面板，网关将继续运行。", flush=True)
            if not webbrowser.open(url):
                print("请在本机浏览器打开", url, flush=True)
            return child.wait()
        except KeyboardInterrupt:
            return 0
        finally:
            if child.poll() is None:
                child.terminate()
