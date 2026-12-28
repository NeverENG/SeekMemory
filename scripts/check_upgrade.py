"""离线核对 SeekMemory 安装包与已安装程序。只读，不解压、不执行包内代码。"""
from __future__ import annotations

import argparse
from collections.abc import Callable
from dataclasses import dataclass
import hashlib
from io import BytesIO
import json
from pathlib import Path
import re
import stat
import sys
from zipfile import BadZipFile, ZipFile
import zlib

if __package__:
    from .dashboard_assets import asset_manifest
else:
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from dashboard_assets import asset_manifest

_GATEWAY = "SeekMemory-Gateway/"
_FILES = {
    "astrbot_plugin_seekmemory.zip": ("", "SHA256SUMS"),
    "seekmemory-gateway.zip": (_GATEWAY, "seekmemory-gateway.zip.sha256"),
}
_MB = 1024 * 1024


class Blocked(Exception):
    """Only messages defined here may be printed, never file contents or paths."""


def _read(path: Path, limit: int) -> bytes:
    if path.is_symlink() or not path.is_file() or path.stat().st_size > limit:
        raise Blocked("缺少必要文件或文件异常。请核对原目录和可信校验文件。")
    with path.open("rb") as stream:
        data = stream.read(limit + 1)
    if not data or len(data) > limit:
        raise Blocked("文件为空或过大，无法安全检查。")
    return data


def _version(value: str) -> tuple:
    # Numeric pre-release segments precede text segments and the final release.
    number = r"(0|[1-9][0-9]*)"
    match = re.fullmatch(r"\.".join([number] * 3) + r"(?:-([0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*))?", value)
    if not match or len(value) > 64:
        raise Blocked("版本格式不受支持，请核对发行说明。")
    parts = (match[4] or "").split(".")
    if any(x.isdigit() and x.startswith("0") and len(x) > 1 for x in parts):
        raise Blocked("预发布版本格式不受支持。")
    return (*map(int, match.groups()[:3]), not match[4],
            tuple((0, int(x)) if x.isdigit() else (1, x) for x in parts))


@dataclass(frozen=True)
class Release:
    version: str
    minimum: str
    config: dict
    schema: bytes
    migrations: bytes


def _release(read: Callable[[str], bytes]) -> Release:
    metadata = read("metadata.yaml").decode("utf-8")

    def field(key: str) -> str:
        matches = re.findall(rf"^{key}:[ \t]*(.*)$", metadata, re.MULTILINE)
        if len(matches) != 1:
            raise Blocked("元数据缺失或重复，请检查包版本。")
        return matches[0].strip().strip("'\"")

    if field("name") != "astrbot_plugin_seekmemory":
        raise Blocked("无法确认 SeekMemory 包身份。")
    version, host = field("version"), field("astrbot_version")
    _version(version)
    if not host.startswith(">="):
        raise Blocked("无法识别 AstrBot 版本要求。")
    _version(host[2:])
    settings = json.loads(read("_conf_schema.json"))
    if not isinstance(settings, dict) or not settings or not all(
        isinstance(item, dict) and isinstance(item.get("type"), str) for item in settings.values()
    ):
        raise Blocked("配置定义不完整。")
    return Release(version, host[2:], settings, read("store/schema.sql").replace(b"\r\n", b"\n"),
                   read("store/migrations.py").replace(b"\r\n", b"\n"))


def _inspect(bundle: ZipFile, prefix: str) -> Release:
    entries = bundle.infolist()
    if len(entries) > 4096 or sum(e.file_size for e in entries) > 128 * _MB:
        raise Blocked("安装包超出预检范围。")
    seen = set()
    names = set(bundle.namelist())
    for entry in entries:
        name = entry.filename
        if (not name.startswith(prefix) or name.casefold() in seen or entry.orig_filename != name
                or any(part in {"", ".", ".."} for part in name.split("/"))
                or "\\" in name or ":" in name or stat.S_ISLNK(entry.external_attr >> 16)
                or entry.file_size > 16 * _MB):
            raise Blocked("安装包目录不符合发布格式，或有重复、异常条目。")
        seen.add(name.casefold())

    def read(name: str) -> bytes:
        if name == "store/migrations.py" and prefix + name not in names:
            return b""
        if prefix + name not in names or not (content := bundle.read(prefix + name)):
            raise Blocked("安装包缺少必要文件。请重新获取完整 ZIP。")
        return content

    if prefix:
        for name in ("scripts/start_gateway.py", "scripts/gateway_doctor.py", "start-gateway.command",
                     "adapters/loopback/server.py", "adapters/dsh/src/index.js"):
            read(name)
    else:
        read("main.py")
        read("adapters/astrbot/plugin.py")
    release = _release(read)
    html = read("pages/memory/index.html").decode("utf-8")
    refs = re.findall(r'(?:src|href)="([^"#]+)"', html)
    if not all(any(ref.startswith("./assets/") and ref.endswith(ext) for ref in refs)
               for ext in (".js", ".css")):
        raise Blocked("Dashboard 入口缺少生产脚本或样式。")
    try:
        assets = asset_manifest(html, refs)
    except ValueError:
        raise Blocked("Dashboard 资源清单无效。") from None
    if not assets or any(hashlib.sha256(read("pages/memory/" + name)).hexdigest() != digest
                         for name, digest in assets.items()):
        raise Blocked("Dashboard 资源清单缺失或文件损坏。请核对发行包。")
    if bundle.testzip() is not None:
        raise Blocked("ZIP 内容校验失败。")
    return release


@dataclass(frozen=True)
class Package:
    """Keep the exact bytes covered by the checksum through staging."""
    release: Release
    prefix: str
    data: bytes


def verified_package(archive: Path) -> Package:
    if archive.name not in _FILES:
        raise Blocked("请保留原始发布文件名 astrbot_plugin_seekmemory.zip 或 seekmemory-gateway.zip。")
    prefix, sidecar = _FILES[archive.name]
    if not archive.with_name(sidecar).is_file():
        raise Blocked(f"缺少 {sidecar}，请从可信发布方获取并放在 ZIP 旁。")
    text = _read(archive.with_name(sidecar), 65536).decode("utf-8")
    hashes = re.findall(r"^([a-fA-F0-9]{64}) [ *]" + re.escape(archive.name) + r"\r?$", text, re.MULTILINE)
    if len(hashes) != 1:
        raise Blocked("未找到唯一匹配的 SHA256 校验记录。")
    data = _read(archive, 64 * _MB)
    if hashlib.sha256(data).hexdigest() != hashes[0].lower():
        raise Blocked("SHA256 不匹配，请停止安装并重新获取。")
    with ZipFile(BytesIO(data)) as bundle:
        return Package(_inspect(bundle, prefix), prefix, data)


def check(archive: Path, installed: Path | None, astrbot_version: str | None) -> int:
    """Compare only program files. Never read runtime.json, user settings or a database."""
    return assess(verified_package(archive), installed, astrbot_version)


def installed_release(root: Path) -> Release:
    """Inspect only the release definition files in a resolved program root."""
    def read(name: str) -> bytes:
        path = root / name
        if path.resolve() != path:
            raise Blocked("原程序文件路径异常。")
        if name == "store/migrations.py" and not path.exists():
            return b""
        return _read(path, 2 * _MB)

    return _release(read)


def migration_review(old: Release, new: Release, confirmed: bool) -> bool:
    """Compare migration source without executing either release or touching user data."""
    if old.migrations == new.migrations:
        return False
    print("迁移脚本变化。请核对审计索引与回退方案，跨会话运行编号重号后不能直接重建旧全局唯一索引。")
    print("程序回退不会恢复数据库。停机备份并验证恢复后，离线切换时追加 --confirm-migration。")
    return not confirmed


def assess(package: Package, installed: Path | None, astrbot_version: str | None, *,
           confirm_migration: bool = False) -> int:
    """Share the same compatibility decision between preview and offline replacement."""
    candidate = package.release
    gateway = bool(package.prefix)
    kind = "Gateway" if gateway else "AstrBot 插件"
    print(f"{kind} {candidate.version} · SHA256 与 Dashboard 资源检查通过。")
    review = False
    if gateway:
        if astrbot_version is not None:
            raise Blocked("Gateway 不使用 AstrBot，请移除 --astrbot-version。")
        print("DSH 接入另需 Node.js 22.16+。解压后可用 --doctor 检查运行环境和旧进程。")
    else:
        print(f"需要 AstrBot >= {candidate.minimum}。管理页另需宿主提供 astrbot.api.web。")
        if astrbot_version is None:
            print("未核对宿主版本。可追加 --astrbot-version。")
        elif _version(astrbot_version) < _version(candidate.minimum):
            raise Blocked("AstrBot 版本过低，请先核对宿主升级方案。")
        elif astrbot_version == "4.24.1":
            print("该宿主发行包缺少管理页接口，请核实管理页需求。")
            review = True
    if installed is not None:
        root = installed.resolve(strict=True)
        if (root / "main.py").is_file() == gateway or (root / "scripts/start_gateway.py").is_file() != gateway:
            raise Blocked("原目录与目标类型不一致。请选择已解压的同类程序目录，不要指定数据目录。")

        old = installed_release(root)
        print(f"原程序 {old.version} → {candidate.version}。")
        if _version(candidate.version) < _version(old.version):
            raise Blocked("检测到降级。不要直接用旧程序打开当前记忆库，请核对备份和回退方案。")
        if candidate.version == old.version:
            print("版本号相同，不能据此确认构建相同。")
        if old.migrations and not candidate.migrations:
            raise Blocked("安装包缺少迁移脚本，请核对发行包。")
        if migration_review(old, candidate, confirm_migration):
            review = True
        if old.schema != candidate.schema:
            print("建表文件变化，请先核对迁移与回退说明。")
            review = True
        removed = old.config.keys() - candidate.config.keys()
        changed = sum(any(old.config[k].get(f) != candidate.config[k].get(f) for f in ("type", "default"))
                      for k in old.config.keys() & candidate.config.keys())
        if removed or changed:
            print(f"配置定义移除 {len(removed)} 项，类型或默认值变化 {changed} 项。请核对发行说明。")
            review = True
        print("切换前请停止旧宿主，保留原包并备份完整数据目录。")
    else:
        print("仅检查目标包。升级时请追加 --installed 原程序目录。")
    print("仅核对程序文件，未验证已有数据，未修改安装。")
    print("需要人工核对。" if review else "所选预检通过。")
    return 3 if review else 0


def main() -> int:
    """Run the offline package check without importing the candidate."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path, help="发布 ZIP，旁边需有可信 SHA256SUMS 或 .zip.sha256")
    parser.add_argument("--installed", type=Path, help="已安装的同类程序根目录（非数据目录）")
    parser.add_argument("--astrbot-version", help="宿主版本，例如 4.30.5")
    args = parser.parse_args()
    if sys.version_info < (3, 10):
        print("需要 Python 3.10 或更新版本。")
        return 1
    try:
        return check(args.archive, args.installed, args.astrbot_version)
    except Blocked as exc:
        print(f"预检未通过  {exc}")
    except (OSError, BadZipFile, EOFError, ValueError, RuntimeError, RecursionError, OverflowError, zlib.error):
        print("预检未通过  请核对目录、文件权限与 ZIP 格式。")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
