"""Build a local prebuilt gateway ZIP without publishing or touching user profiles.

打包独立网关与预构建管理页，不发布、不读取宿主配置。
"""
from __future__ import annotations

import argparse
import hashlib
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

if __package__:
    from .package_plugin import package_plugin
else:
    from package_plugin import package_plugin

LAUNCHER = {
    "scripts/check_upgrade.py", "start-gateway.command", "scripts/launch-python.sh", "scripts/console_http.py",
    "scripts/start_gateway.py", "scripts/gateway_manager.py", "scripts/gateway_dashboard.py",
    "scripts/gateway-quickstart.md", "scripts/dashboard_assets.py", "scripts/gateway_doctor.py",
}
ADAPTER = {
    "package.json", "cordis.patch.yml", "dsh.plugin.json", "LICENSE-MIT",
    "README.md", "PLATFORM-CONTRACT.md", "tools/connect-local.mjs", "tools/install-profile.mjs",
    "scripts/doctor.mjs", "scripts/postinstall-check.mjs", "scripts/postinstall-check.cmd",
    "scripts/check-installed.mjs",
}
MODULES = {
    "config", "diagnostics", "extract-bridge", "host-bridge", "host-dsh", "index",
    "kernel-client", "logger", "loopback", "message", "platform-contract", "runtime-bridge", "safe-mode",
}
EXTRA = LAUNCHER | {"adapters/dsh/" + path for path in ADAPTER} | {
    f"adapters/dsh/src/{name}.js" for name in MODULES
}


def check_dashboard(base: ZipFile) -> None:
    """Reject leftovers from incremental launcher builds, including old hashed chunks."""
    remaining = {name for name in base.namelist() if name.startswith("pages/memory/assets/")}
    sources = ["pages/memory/index.html"]
    while sources:
        content = base.read(sources.pop())
        referenced = {name for name in remaining if Path(name).name.encode() in content}
        remaining -= referenced
        sources.extend(name for name in referenced if name.endswith((".js", ".css")))
    if remaining:
        raise ValueError("Dashboard 含未引用资源，请在干净检出中运行 pnpm --dir dashboard build")


def package_gateway(root: Path, output: Path, tag: str = "") -> Path:
    """Reuse the validated runtime in isolation so the plugin and its checksum remain unchanged."""
    root = root.resolve()
    tracked = set(subprocess.check_output(
        ["git", "-C", str(root), "ls-files", "-z"], text=True, encoding="utf-8"
    ).split("\0"))
    for name in sorted(EXTRA):
        path = root / name
        if name not in tracked or not path.is_file() or path.resolve() != path or not path.stat().st_size:
            raise ValueError(f"网关打包文件未跟踪、缺失、为空或包含符号链接：{name}")

    output.mkdir(parents=True, exist_ok=True)
    archive = output / "seekmemory-gateway.zip"
    with TemporaryDirectory(dir=output) as temp:
        stage = Path(temp)
        runtime = package_plugin(root, stage, tag)
        with ZipFile(runtime) as base, ZipFile(stage / archive.name, "w") as bundle:
            check_dashboard(base)
            files = set(base.namelist()) - {"main.py"}
            for name in sorted(files | EXTRA):
                target = "README.md" if name == "scripts/gateway-quickstart.md" else name
                info = ZipInfo("SeekMemory-Gateway/" + target)
                info.create_system = 3
                info.compress_type = ZIP_DEFLATED
                mode = 0o100755 if name in {"start-gateway.command", "scripts/launch-python.sh"} else 0o100644
                info.external_attr = mode << 16
                bundle.writestr(info, base.read(name) if name in files else (root / name).read_bytes())
        (stage / archive.name).replace(archive)
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    archive.with_suffix(".zip.sha256").write_text(f"{digest}  {archive.name}\n", encoding="utf-8")
    return archive


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("dist"))
    parser.add_argument("--tag", default="", help="核对 metadata.yaml 版本，例如 v1.2.3-rc.1")
    args = parser.parse_args()
    print(package_gateway(Path(__file__).resolve().parents[1], args.output, args.tag))
