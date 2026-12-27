"""Offline launcher diagnosis and package checks using isolated HTTP and ZIP fixtures."""
from __future__ import annotations

import argparse
import base64
import hashlib
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Thread
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]


def _run(script: Path, folder: Path, code: int, expected: str, *args) -> bool:
    env = {**os.environ, "PATH": "", "HOME": str(folder), "USERPROFILE": str(folder),
           "DSH_HOME": str(folder), "PYTHONUTF8": "1"}
    result = subprocess.run([sys.executable, "-IBS", "-X", "utf8", script, *args], cwd=folder, env=env,
                            text=True, capture_output=True, encoding="utf-8", timeout=12)
    return (result.returncode == code and expected in result.stdout and not result.stderr
            and "private-fixture" not in result.stdout)


def doctor(repo: Path, folder: Path) -> dict[str, bool]:
    """Check observed operator instructions, not implementation details."""
    response = {}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.end_headers()
            self.wfile.write(json.dumps(response[self.path]).encode())

        def log_message(self, *args):
            pass

    result = {}
    with HTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        thread.start()
        file = folder / "runtime.json"
        file.write_text(json.dumps({"host_contract": 1, "token": "private-fixture", "port": server.server_port}))
        health = {"ready": True, "ok": True, "started_at": 1, "host_contract": 1,
                  "runtime_contract": 1, "runtime_gate_enabled": False, "app_version": "0.0.1",
                  "capabilities": ["platforms"]}
        row = {"platform": "dsh", "requests": 3, "captures": 1, "recalls": 1, "deliveries": 0,
               "host_errors": 0, "extractions": 0, "last_seen_at": 1, "errors": 0, "last_status": 200}
        try:
            for name, code, expected, changes, activity in (
                ("wrong_contract", 1, "协议不兼容", {"host_contract": 9}, {}),
                ("loading", 1, "尚未就绪", {"ready": False}, {}),
                ("unavailable", 1, "检查网关负载", {}, {"last_status": 503}),
                ("mismatched_owner", 1, "subjectKey", {}, {"last_status": 403}),
                ("runtime_mismatch", 1, "运行时协议不兼容", {"runtime_contract": 5}, {}),
                ("running_version", 0, "运行中  SeekMemory 0.0.1", {}, {}),
                ("gate_on", 0, "运行时门控 开启", {"runtime_gate_enabled": True}, {}),
                ("gate_off", 0, "运行时门控 关闭", {}, {}),
                ("unknown", 0, "SeekMemory 未知", {"app_version": "private-fixture"}, {}),
                ("no_capture", 0, "尚未观察到 DSH 捕获", {}, {"captures": 0}),
                ("no_recall", 0, "尚无召回请求", {}, {"recalls": 0}),
                ("host_error", 0, "宿主曾上报错误", {}, {"host_errors": 1}),
                ("queue_full", 0, "请降低并发", {}, {}),
                ("ledger", 1, "保留备份", {}, {}),
            ):
                response["/healthz"] = {**health, **changes}
                response["/status"] = {"ledger_valid": name != "ledger", "progress": {"pending": 0}}
                queue = {"depth": 8 if name == "queue_full" else 0, "max": 8}
                response["/platforms"] = {"gateway": {"ready": True, "queue": queue},
                                          "platforms": [{**row, **activity}]}
                result[name] = _run(repo / "scripts/start_gateway.py", folder, code, expected,
                                    "--data-dir", folder, "--doctor")
        finally:
            server.shutdown()
            thread.join()
    return result


def plugin_files() -> dict[str, str]:
    """Minimal published layout with an indexed lazy chunk and code that must never run."""
    metadata = 'name: astrbot_plugin_seekmemory\nversion: 1.0.0-rc.10\nastrbot_version: ">=4.24.1"\n'
    settings = '{"a":{"type":"int","default":1}}'
    entries = {"metadata.yaml": metadata, "_conf_schema.json": settings, "store/schema.sql": "legacy",
               "main.py": "raise RuntimeError()", "adapters/astrbot/plugin.py": "raise RuntimeError()"}
    refs = ["assets/app.css", "assets/app.js", "assets/lazy.js"]
    digest = hashlib.sha256(b"asset").hexdigest()
    index = base64.b64encode("\n".join(name + " " + digest for name in refs).encode()).decode()
    entries["pages/memory/index.html"] = (f'<body data-seekmemory-assets="v1:{index}">'
                                          '<link href="./assets/app.css"><script src="./assets/app.js">')
    entries.update({"pages/memory/" + name: "asset" for name in refs})
    return entries


def preflight(repo: Path, folder: Path) -> dict[str, bool] | None:
    """A missing CLI is reported separately rather than treated as failed package validation."""
    script = repo / "scripts/check_upgrade.py"
    if not script.is_file():
        return None
    installed = folder / "private-fixture"
    (installed / "store").mkdir(parents=True)
    archive = folder / "astrbot_plugin_seekmemory.zip"
    entries = plugin_files()
    metadata, settings = entries["metadata.yaml"], entries["_conf_schema.json"]
    for name in ("main.py", "metadata.yaml", "_conf_schema.json", "store/schema.sql"):
        (installed / name).write_text(entries[name])
    result = {}
    for name, code, advice, patch in (
        ("upgrade_rc", 0, "预检通过", {"metadata.yaml": metadata.replace("rc.10", "rc.11")}),
        ("downgrade_rc", 1, "降级", {"metadata.yaml": metadata.replace("rc.10", "rc.9")}),
        ("release", 0, "预检通过", {"metadata.yaml": metadata.replace("-rc.10", "")}),
        ("schema", 3, "建表文件变化", {"store/schema.sql": "changed"}),
        ("default", 3, "默认值变化", {"_conf_schema.json": settings.replace("1", "2")}),
        ("broken_chunk", 1, "文件损坏", {"pages/memory/assets/lazy.js": "damaged"}),
        ("invalid_entry", 1, "目录不符合", {"../private-fixture": "data"}),
        ("checksum", 1, "SHA256 不匹配", {}),
        ("host_too_old", 1, "版本过低", {}),
        ("web_api_missing", 3, "缺少管理页接口", {}),
    ):
        with ZipFile(archive, "w") as bundle:
            for path, text in {**entries, **patch}.items():
                bundle.writestr(path, text)
        actual = hashlib.sha256(archive.read_bytes()).hexdigest()
        checksum = "0" * 64 if name == "checksum" else actual
        (folder / "SHA256SUMS").write_text(f"{checksum}  {archive.name}\n")
        version = {"web_api_missing": "4.24.1", "host_too_old": "4.23.0"}.get(name, "4.30.5")
        result[name] = _run(script, folder, code, advice, archive, "--installed", installed,
                            "--astrbot-version", version)
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=ROOT)
    repo = parser.parse_args().repo.resolve(strict=True)
    if not (repo / "scripts/start_gateway.py").is_file():
        parser.error("missing gateway launcher")
    with TemporaryDirectory() as tmp:
        for probe in (doctor, preflight):
            results = probe(repo, Path(tmp))
            if results is None:
                print(f"{probe.__name__}: unsupported")
                continue
            print(f"{probe.__name__}: {sum(results.values())}/{len(results)}")
            print("failed:", ", ".join(k for k, v in results.items() if not v) or "none")


if __name__ == "__main__":
    main()
