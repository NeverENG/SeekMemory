"""Program file boundaries shared by both packagers and offline replacement."""

RUNTIME_FILES = {
    "main.py",
    "metadata.yaml",
    "_conf_schema.json",
    "store/schema.sql",
    "LICENSE-MIT",
    "LICENSE-APACHE",
}
RUNTIME_PACKAGES = {
    "app",
    "adapters",
    "core",
    "store",
    "recall",
    "perceive",
    "maintain",
    "webui",
    "services",
}
ASSET_EXTENSIONS = {
    ".js",
    ".css",
    ".woff",
    ".woff2",
    ".ttf",
    ".svg",
    ".png",
    ".jpg",
    ".jpeg",
    ".webp",
    ".avif",
    ".ico",
}


LAUNCHER = {
    "scripts/start-gateway.cmd", "scripts/offline_upgrade.py", "scripts/release_layout.py",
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


GATEWAY_NAMES = {
    "scripts/gateway-quickstart.md": "README.md",
    "scripts/start-gateway.cmd": "start-gateway.cmd",
}
GATEWAY_FILES = (EXTRA - GATEWAY_NAMES.keys()) | set(GATEWAY_NAMES.values())
COMMON_FILES = {
    "pages/memory/index.html", "pages/memory/ASSET-LICENSES.txt", "pages/memory/LICENSES.md",
    "persona_seeds/index.json",
} | {f"{name}/__init__.py" for name in RUNTIME_PACKAGES}
