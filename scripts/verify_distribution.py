"""在临时目录验收同一可信检出的两个安装包。不会发布、打开浏览器或接入宿主。"""
from __future__ import annotations

import argparse
from contextlib import redirect_stdout
from http.client import HTTPConnection, HTTPException
from io import BytesIO, StringIO
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
from zipfile import BadZipFile, ZipFile
import zlib

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.check_upgrade import Blocked, Package, assess, installed_release, verified_package
from scripts.offline_upgrade import stage_package
from scripts.package_gateway import package_gateway
from scripts.package_plugin import package_plugin
from scripts.release_layout import GATEWAY_FILES, GATEWAY_NAMES

# The host rows exercise package policy, not an installation of AstrBot.
HOSTS = {"4.24.0": 1, "4.24.1": 3, "4.28.1": 0, "4.30.5": 0}


def _shared_payload(plugin: Package, gateway: Package) -> bool:
    """The two archives must ship identical shared code, seeds and Dashboard chunks."""
    with ZipFile(BytesIO(plugin.data)) as left, ZipFile(BytesIO(gateway.data)) as right:
        shared = set(left.namelist()) - {"main.py"}
        right_names = {name.removeprefix(gateway.prefix) for name in right.namelist()}
        return (shared == right_names - GATEWAY_FILES
                and left.read("main.py").replace(b"\r\n", b"\n")
                == (ROOT / "main.py").read_bytes().replace(b"\r\n", b"\n")
                and all(left.read(name) == right.read(gateway.prefix + name) for name in shared))


def _sources_match(gateway: Path) -> bool:
    """CI may transfer ZIPs between OSes. Run only scripts from the matching checkout."""
    original = {target: name for name, target in GATEWAY_NAMES.items()}
    for path in gateway.rglob("*"):
        if path.suffix not in {".py", ".sh", ".command", ".cmd"} or not path.is_file():
            continue
        name = path.relative_to(gateway).as_posix()
        source = ROOT / original.get(name, name)
        if (not source.is_file() or source.is_symlink()
                or path.read_bytes().replace(b"\r\n", b"\n") != source.read_bytes().replace(b"\r\n", b"\n")):
            return False
    return True


def _native(gateway: Path, env: dict[str, str], *flags: str) -> subprocess.CompletedProcess:
    command = (["cmd.exe", "/d", "/c", "start-gateway.cmd"] if os.name == "nt"
               else ["/bin/sh", "start-gateway.command"])
    return subprocess.run([*command, *flags], cwd=gateway, env=env, timeout=20,
                          capture_output=True, encoding="utf-8")


def _live(gateway: Path, rows: dict[str, bool], version: str) -> None:
    home = gateway.parent
    env = {**os.environ, "HOME": str(home), "USERPROFILE": str(home), "DSH_HOME": str(home / "dsh")}
    env["PATH"] = str(Path(sys.executable).parent) + os.pathsep + os.environ.get("PATH", "")
    native = _native(gateway, env, "--version")
    rows["native_launcher"] = native.returncode == 0 and native.stdout.strip().endswith(" " + version)
    if not rows["native_launcher"]:
        return
    data = home / "test data"
    runtime, ui = data / "runtime.json", data / ".dashboard.json"
    probe = ["--data-dir", "../test data", "--doctor", "--strict", "--json"]
    offline = _native(gateway, env, *probe)
    rows["missing_runtime"] = (offline.returncode == 1 and json.loads(offline.stdout)["ok"] is False
                               and not data.exists())
    command = [sys.executable, "-IBS", "-X", "utf8", "scripts/start_gateway.py", "--data-dir", str(data)]
    child = subprocess.Popen(command, cwd=gateway, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        deadline = time.monotonic() + 15
        while not runtime.is_file() or not ui.is_file():
            if child.poll() is not None or time.monotonic() >= deadline:
                rows["gateway_started"] = False
                return
            time.sleep(0.05)
        rows["gateway_started"] = True
        endpoint = json.loads(ui.read_bytes())
        client = HTTPConnection("127.0.0.1", endpoint["port"], timeout=5)
        try:
            client.request("GET", "/")
            response = client.getresponse()
            rows["dashboard_http"] = (response.status == 200 and
                                      response.read() == (gateway / "pages/memory/index.html").read_bytes())
        finally:
            client.close()
        check = _native(gateway, env, *probe)
        report = json.loads(check.stdout)
        rows["strict_doctor"] = (check.returncode == 0 and report["ok"] is True and report["strict"] is True
                                 and report["running_version"] == version and report["runtime_gate_enabled"] is False
                                 and all(report["checks"].get(key) is True for key in
                                         ("dashboard", "authentication", "ledger", "version", "runtime", "platforms")))
        output = json.dumps(report, ensure_ascii=False) + check.stderr
        rows["redacted"] = all(value not in output for value in
                               (json.loads(runtime.read_bytes())["token"], endpoint["token"], home.name))
        rows["no_profile_changes"] = not (home / "dsh").exists()
    finally:
        if child.poll() is None:
            child.terminate()
        try:
            child.wait(timeout=10)
        except subprocess.TimeoutExpired:
            child.kill()
            child.wait(timeout=5)
            raise
    # Windows terminate() does not dispatch SIGTERM to Python.
    if os.name == "posix":
        rows["discovery_cleanup"] = not runtime.exists() and not ui.exists()


def _matrix(folder: Path, dist: Path | None, rows: dict[str, bool]) -> None:
    if dist is None:
        dist = folder / "dist"
        package_plugin(ROOT, dist)
        package_gateway(ROOT, dist)
    plugin = verified_package(dist / "astrbot_plugin_seekmemory.zip")
    gateway = verified_package(dist / "seekmemory-gateway.zip")
    rows["same_release"] = plugin.release == gateway.release == installed_release(ROOT)
    if not rows["same_release"]:
        return
    rows["shared_payload"] = _shared_payload(plugin, gateway)
    if not rows["shared_payload"]:
        return
    stage_package(plugin)
    rows["plugin_layout"] = True
    with redirect_stdout(StringIO()):
        for host, expected in HOSTS.items():
            try:
                code = assess(plugin, None, host)
            except Blocked:
                code = 1
            rows[f"astrbot_policy_{host}_exit_{expected}"] = code == expected
    root = folder / "验收 测试" / "SeekMemory-Gateway"
    stage_package(gateway, root)
    rows["gateway_layout"] = True
    rows["matching_sources"] = _sources_match(root)
    if rows["matching_sources"]:
        _live(root, rows, gateway.release.version)


def main() -> int:
    """Build locally by default or check the same trusted CI artifact across runners."""
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--dist", type=Path, help="同一检出构建的可信产物目录（两个 ZIP 和校验文件）")
    parser.add_argument("--json", action="store_true", help="输出机器可读验收结果")
    args = parser.parse_args()
    rows = {}
    try:
        with TemporaryDirectory() as tmp:
            _matrix(Path(tmp).resolve(), args.dist, rows)
    except (Blocked, OSError, KeyError, ValueError, RuntimeError, TypeError, HTTPException, BadZipFile,
            subprocess.SubprocessError, EOFError, OverflowError, zlib.error):
        rows["execution"] = False
    ok = bool(rows) and all(rows.values())
    report = {"ok": ok, "platform": sys.platform, "python": platform.python_version(), "checks": rows}
    if args.json:
        print(json.dumps(report))
    else:
        print(f"SeekMemory · {sys.platform} · Python {platform.python_version()}")
        for name, passed in rows.items():
            print("通过" if passed else "失败", name)
        print("仅验证安装包、宿主版本规则和本机网关。未登录平台或调用模型。")
        if not ok:
            print("请检查生产 Dashboard 构建、安装包来源、当前检出版本和本机启动环境。")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
