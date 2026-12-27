"""Compare operator-visible release decisions. Older launchers use their default --doctor."""
from __future__ import annotations

import argparse
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Thread

from .delivery import ROOT, plugin_files
from scripts.release_layout import RUNTIME_PACKAGES


def _fixture(repo: Path, program: Path) -> Path:
    for folder in RUNTIME_PACKAGES | {"scripts"}:
        for source in (repo / folder).rglob("*.py"):
            target = program / source.relative_to(repo)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)
    for name, text in plugin_files().items():
        if name.startswith("pages/") or name == "metadata.yaml":
            path = program / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
    for name in ("LICENSES.md", "ASSET-LICENSES.txt"):
        (program / "pages/memory" / name).write_bytes(b"fixture")
    return program / "scripts/start_gateway.py"


def evaluate(repo: Path, home: Path) -> tuple[bool, dict[str, bool]]:
    """All probes see the same local HTTP fixtures and identical synthetic Dashboard assets."""
    program = home / "program"
    script = _fixture(repo, program)
    env = {**os.environ, "HOME": str(home), "USERPROFILE": str(home), "DSH_HOME": str(home), "PATH": ""}
    command = [sys.executable, "-IBS", "-X", "utf8", str(script)]
    usage = subprocess.run([*command, "--help"], cwd=home, env=env, capture_output=True, check=True, timeout=10)
    strict = b"--strict" in usage.stdout and b"--json" in usage.stdout
    command.extend(["--doctor", "--data-dir", str(home)])
    if strict:
        command.extend(["--strict", "--json"])
    responses = {}

    class Server(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.end_headers()
            self.wfile.write(json.dumps(responses[self.path]).encode())

        def log_message(self, *args):
            pass

    version = "1.0.0-rc.10"
    results = {}
    with HTTPServer(("127.0.0.1", 0), Server) as server:
        thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        thread.start()
        try:
            (home / "runtime.json").write_text(json.dumps({
                "port": server.server_port, "host_contract": 1, "token": "private-fixture",
            }))
            for case, accepted, change in (
                ("ready", True, {}),
                ("gate_on", True, {"runtime_gate_enabled": True}),
                ("pending", True, {}),
                ("starting", False, {"ready": False}),
                ("host_mismatch", False, {"host_contract": 9}),
                ("runtime_mismatch", False, {"runtime_contract": 9}),
                ("missing_runtime_protocol", False, {"runtime_contract": None}),
                ("unreported_gate", False, {"runtime_gate_enabled": None}),
                ("old_process", False, {"app_version": "0.9.1", "version": "0.9.1"}),
                ("missing_version", False, {"app_version": None}),
                ("inconsistent_version", False, {"version": "0.8.1"}),
                ("no_platform_monitor", False, {"capabilities": []}),
                ("bad_capabilities", False, {"capabilities": "platforms"}),
                ("ledger_invalid", False, {}),
                ("saturated", False, {}),
                ("queue_invalid", False, {}),
                ("damaged_lazy_chunk", False, {}),
            ):
                responses["/healthz"] = {
                    "ok": True, "ready": True, "started_at": 1, "host_contract": 1, "runtime_contract": 1,
                    "runtime_gate_enabled": False, "app_version": version, "version": version,
                    "capabilities": ["platforms"], **change,
                }
                responses["/status"] = {"ledger_valid": case != "ledger_invalid",
                                         "progress": {"pending": 2 if case == "pending" else 0}}
                depth = {"saturated": 8, "queue_invalid": 9}.get(case, 0)
                responses["/platforms"] = {"gateway": {"ready": True, "queue": {"depth": depth, "max": 8}},
                                          "platforms": []}
                if case == "damaged_lazy_chunk":
                    (program / "pages/memory/assets/lazy.js").write_bytes(b"corrupt")
                result = subprocess.run(command, env=env, cwd=home, capture_output=True, timeout=10)
                passed = result.returncode == (0 if accepted else 1) and not result.stderr
                if strict:
                    report = json.loads(result.stdout)
                    passed = passed and report["ok"] is accepted and report["strict"] is True
                results[case] = passed and b"private-fixture" not in result.stdout
        finally:
            server.shutdown()
            thread.join()
    return strict, results


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=ROOT)
    args = parser.parse_args()
    with TemporaryDirectory() as folder:
        strict, results = evaluate(args.repo.resolve(strict=True), Path(folder))
    print("mode:", "strict" if strict else "legacy default")
    print(f"release decisions: {sum(results.values())}/{len(results)}")
    print("failed:", ", ".join(k for k, ok in results.items() if not ok) or "none")
    if strict and not all(results.values()):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
