"""Exercise read-only checks without user files, installed Node or platform SDKs."""

from __future__ import annotations

from http.client import HTTPConnection
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
import unittest

CLI = Path(__file__).resolve().parents[1] / "scripts/start_gateway.py"


class DoctorTest(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.folder = self.home / "private-directory"
        self.runtime = self.folder / "runtime.json"
        self.env = {**os.environ, "HOME": tmp.name, "USERPROFILE": tmp.name, "DSH_HOME": tmp.name,
                    "PATH": tmp.name, "PYTHONUTF8": "1"}
        self.command = [sys.executable, "-IBS", "-X", "utf8", str(CLI), "--data-dir", str(self.folder)]

    def doctor(self, code: int, *args: str) -> str:
        result = subprocess.run([*self.command, "--doctor", *args], cwd=self.home, env=self.env,
                                text=True, encoding="utf8", capture_output=True, timeout=10)
        output = result.stdout + result.stderr
        self.assertEqual(result.returncode, code, output)
        for private in ("private-directory", "private-profile", "private-message", "private-token", "private-user"):
            self.assertNotIn(private, output)
        self.assertNotIn("Traceback", output)
        return output

    def start(self) -> dict:
        child = subprocess.Popen(self.command, cwd=self.home, env=self.env, stdout=subprocess.DEVNULL,
                                 stderr=subprocess.DEVNULL)

        def stop():
            child.terminate()
            child.wait(timeout=8)

        self.addCleanup(stop)
        deadline = time.monotonic() + 8
        while not self.runtime.exists():
            self.assertIsNone(child.poll())
            self.assertLess(time.monotonic(), deadline)
            time.sleep(0.03)
        return json.loads(self.runtime.read_bytes())

    def test_blank_data_directory_never_selects_working_directory(self):
        for value in ("", "   "):
            with self.subTest(value=value):
                self.command[-1] = value
                before = set(self.home.rglob("*"))
                result = subprocess.run([*self.command, "--connect-dsh", "missing"], cwd=self.home,
                                        env=self.env, text=True, encoding="utf8", capture_output=True, timeout=10)
                self.assertEqual(result.returncode, 1)
                self.assertIn("--data-dir", result.stderr)
                self.assertIn("默认", result.stderr)
                self.assertEqual(set(self.home.rglob("*")), before)
                report = json.loads(self.doctor(1, "--strict", "--json"))
                self.assertFalse(report["ok"])
                self.assertTrue(report["strict"])
                self.assertFalse(report["checks"]["discovery"])
                self.assertIn("空", report["messages"][-1])
                self.assertNotIn("--panel", self.doctor(1))
                self.assertEqual(set(self.home.rglob("*")), before)

    @unittest.skipIf(os.name == "nt", "Windows expands other user names without a lookup")
    def test_unknown_home_is_a_private_structured_path_error(self):
        self.command[-1] = "~private-user-seekmemory-not-installed/private-directory"
        report = json.loads(self.doctor(1, "--json"))
        self.assertFalse(report["checks"]["discovery"])
        self.assertIn("--data-dir", report["messages"][-1])
        self.assertIn("绝对路径", report["messages"][-1])
        result = subprocess.run([*self.command, "--status"], cwd=self.home, env=self.env,
                                text=True, encoding="utf8", capture_output=True, timeout=10)
        self.assertEqual(result.returncode, 1)
        self.assertIn("绝对路径", result.stderr)
        self.assertNotIn("private-", result.stderr)
        self.assertNotIn("Traceback", result.stderr)

    def test_explicit_dot_and_directory_with_spaces_keep_their_meaning(self):
        for value in (".", "my data"):
            self.command[-1] = value
            self.assertIn("未发现 runtime.json", self.doctor(1))
        self.assertFalse((self.home / "my data").exists())

    def test_directory_mistakes_stop_before_setup_and_keep_files_private(self):
        profile = self.home / "profiles/private-profile"
        profile.mkdir(parents=True)
        (profile / "package.json").write_bytes(b"{}")
        for conflict in ("file", "memory.db", ".gateway.lock"):
            with self.subTest(conflict=conflict):
                self.folder = self.home / f"private-directory-{conflict}"
                self.command[-1] = str(self.folder)
                if conflict == "file":
                    self.folder.write_bytes(b"private-message")
                else:
                    (self.folder / conflict).mkdir(parents=True)
                before = set(self.home.rglob("*"))
                report = json.loads(self.doctor(1, "--strict", "--json"))
                self.assertFalse(report["checks"]["discovery"])
                hint = report["messages"][-1]
                self.assertIn("--data-dir", hint)
                self.assertIn("memory.db" if conflict == "file" else conflict, hint)
                for mode in ([], ["--launch"]):
                    result = subprocess.run([*self.command, *mode], cwd=self.home, env=self.env,
                                            text=True, encoding="utf8", capture_output=True, timeout=10)
                    self.assertEqual(result.returncode, 1)
                    output = result.stdout + result.stderr
                    self.assertIn("--data-dir", output)
                    for marker in ("Traceback", "private-", "DSH 自动接入"):
                        self.assertNotIn(marker, output)
                self.assertEqual(set(self.home.rglob("*")), before)
                if conflict == "file":
                    self.assertEqual(self.folder.read_bytes(), b"private-message")

    def test_missing_runtime_is_read_only_and_node_is_optional(self):
        profile = self.home / "profiles/private-profile"
        profile.mkdir(parents=True)
        (profile / "package.json").write_bytes(b"{}")
        output = self.doctor(1)
        for hint in ("未发现 runtime.json", "--panel", "--launch", "Node.js", "QQ 官方机器人",
                     "Telegram", "微信", "查看平台状态"):
            self.assertIn(hint, output)
        self.assertFalse(self.folder.exists())
        self.assertFalse((profile / "node_modules").exists())
        self.doctor(2, "--connect-dsh")
        self.assertFalse(self.folder.exists())

    def test_json_diagnosis_does_not_launch_or_echo_input(self):
        report = json.loads(self.doctor(1, "--json", "--strict"))
        self.assertFalse(report["ok"])
        self.assertTrue(report["strict"])
        self.assertFalse(report["checks"]["discovery"])
        self.assertFalse(self.folder.exists())
        for flag in ("--strict", "--json"):
            result = subprocess.run([*self.command, flag], cwd=self.home, env=self.env, timeout=5,
                                    capture_output=True)
            self.assertEqual(result.returncode, 2)
            self.assertFalse(self.folder.exists())

    def test_structured_status_distinguishes_missing_optional_node_from_gateway_failure(self):
        info = self.start()
        report = json.loads(self.doctor(0, "--json"))
        self.assertTrue(report["ok"])
        self.assertFalse(report["strict"])
        self.assertEqual(report["local_version"], report["running_version"])
        self.assertIs(report["runtime_gate_enabled"], False)
        for field in ("discovery", "health", "version", "runtime", "authentication", "ledger", "platforms"):
            self.assertTrue(report["checks"][field])
        self.assertNotIn(info["token"], json.dumps(report))

    def test_status_without_node_reports_running_gateway(self):
        info = self.start()
        result = subprocess.run([*self.command, "--status"], cwd=self.home, env=self.env,
                                text=True, encoding="utf8", capture_output=True, timeout=10)
        self.assertEqual(result.returncode, 0)
        self.assertIn("Python", result.stdout)
        self.assertIn("鉴权  已通过", result.stdout)
        self.assertIn("请求队列", result.stdout)
        for marker in (info["token"], "private-directory", "Traceback"):
            self.assertNotIn(marker, result.stdout + result.stderr)

    @unittest.skipUnless(os.name == "posix", "uses a local executable fixture")
    def test_status_and_setup_share_node_compatibility_with_doctor(self):
        info = self.start()
        profile = self.home / "profiles/web"
        profile.mkdir(parents=True)
        (profile / "package.json").write_bytes(b"{}")
        node = self.home / "node"
        for version, mode in (("v22.15.9", 0o700), ("private-message", 0o700),
                              ("v22.16.0", 0o600), ("v22.16.0", 0o700), ("v24.0.0", 0o700)):
            with self.subTest(version=version, mode=mode):
                node.write_text(f'#!/bin/sh\nif [ "$1" = --version ]; then echo "{version}"; exit 0; fi\n'
                                'echo "DSH probe"\nexit 7\n')
                node.chmod(mode)
                supported = mode == 0o700 and version in ("v22.16.0", "v24.0.0")
                report = json.loads(self.doctor(0, "--json"))
                self.assertEqual(report["checks"]["node_for_dsh"], supported)
                result = subprocess.run([*self.command, "--status"], cwd=self.home, env=self.env,
                                        text=True, encoding="utf8", capture_output=True, timeout=10)
                output = result.stdout + result.stderr
                for marker in (info["token"], "private-directory", "private-message", "Traceback"):
                    self.assertNotIn(marker, output)
                if supported:
                    self.assertEqual(result.returncode, 7)
                    self.assertIn("DSH probe", output)
                    self.assertNotIn("Python", output)
                else:
                    self.assertEqual(result.returncode, 0)
                    self.assertIn("鉴权  已通过", output)
                    self.assertIn("22.16", output)
                    self.assertNotIn("DSH probe", output)

    @unittest.skipUnless(os.name == "posix", "uses a local executable fixture")
    def test_incompatible_node_stops_explicit_connection_before_profile_changes(self):
        profile = self.home / "profiles/web"
        profile.mkdir(parents=True)
        manifest = profile / "package.json"
        manifest.write_bytes(b"{}")
        node = self.home / "node"
        node.write_text('#!/bin/sh\nif [ "$1" = --version ]; then echo v20.0.0; exit 0; fi\n'
                        'echo "DSH probe"\nexit 7\n')
        node.chmod(0o700)
        result = subprocess.run([*self.command, "--connect-dsh", "web"], cwd=self.home, env=self.env,
                                text=True, encoding="utf8", capture_output=True, timeout=10)
        self.assertEqual(result.returncode, 1)
        self.assertIn("22.16", result.stderr)
        self.assertNotIn("DSH probe", result.stdout)
        self.assertEqual(list(profile.iterdir()), [manifest])
        self.assertEqual(manifest.read_bytes(), b"{}")
        self.assertFalse(self.runtime.exists())

    def test_status_without_node_reports_missing_gateway_without_starting(self):
        result = subprocess.run([*self.command, "--status"], cwd=self.home, env=self.env,
                                text=True, encoding="utf8", capture_output=True, timeout=10)
        self.assertEqual(result.returncode, 1)
        self.assertIn("未发现 runtime.json", result.stdout)
        self.assertIn("--panel", result.stdout)
        self.assertFalse(self.folder.exists())

    def test_watch_without_node_recovers_when_gateway_starts(self):
        log = self.home / "watch.log"
        with log.open("wb") as output:
            child = subprocess.Popen([*self.command, "--watch"], cwd=self.home, env=self.env,
                                     stdout=output, stderr=subprocess.STDOUT)
            try:
                def wait_for(text: str) -> None:
                    deadline = time.monotonic() + 10
                    while text.encode("utf8") not in log.read_bytes():
                        self.assertIsNone(child.poll())
                        self.assertLess(time.monotonic(), deadline)
                        time.sleep(0.05)

                wait_for("未发现 runtime.json")
                info = self.start()
                wait_for("鉴权  已通过")
                self.assertNotIn(info["token"], log.read_text(encoding="utf8"))
            finally:
                if child.poll() is None:
                    child.terminate()
                child.wait(timeout=5)

    def test_invalid_discovery_never_echoes_file_or_creates_memory(self):
        self.folder.mkdir()
        for value in ('{"private-token"', '{"token":"private-token","port":true}'):
            self.runtime.write_text(value)
            self.assertIn("格式无效", self.doctor(1))
            self.assertEqual(self.runtime.read_text(), value)
        self.assertFalse((self.folder / "memory.db").exists())

    def test_stopped_service_preserves_discovery_and_explains_recovery(self):
        self.folder.mkdir()
        with socket.socket() as held:
            held.bind(("127.0.0.1", 0))
            value = json.dumps({"port": held.getsockname()[1], "token": "private-token", "host_contract": 1})
        self.runtime.write_text(value)
        self.assertIn("网关是否已退出", self.doctor(1))
        self.assertEqual(self.runtime.read_text(), value)

    def dsh_request(self, info, path, payload, expected=200):
        conn = HTTPConnection("127.0.0.1", info["port"], timeout=3)
        try:
            conn.request("POST", path, json.dumps(payload),
                         {"Authorization": "Bearer " + info["token"], "X-SeekMemory-Platform": "dsh"})
            self.assertEqual(conn.getresponse().status, expected)
        finally:
            conn.close()

    def test_capture_only_does_not_require_repeated_messages(self):
        info = self.start()
        self.dsh_request(info, "/capture", {"text": "private-message", "msg_id": "private-user"})
        output = self.doctor(0)
        self.assertIn("只捕获", output)
        self.assertIn("injectRecall", output)
        self.assertNotIn("继续对话", output)
        self.assertNotIn(info["token"], output)

    def test_recall_then_capture_does_not_claim_same_turn_delivery(self):
        info = self.start()
        self.dsh_request(info, "/recall", {"query": "private-message"})
        output = self.doctor(0)
        self.assertIn("已有召回请求", output)
        self.assertIn("普通文字消息", output)
        self.dsh_request(info, "/capture", {"text": "private-message"})
        report = json.loads(self.doctor(0, "--json"))
        self.assertTrue(report["ok"])
        self.assertIn("重新计数", " ".join(report["messages"]))
        self.assertNotIn("验证完成", str(report))

    def test_later_success_does_not_hide_previous_request_failure(self):
        info = self.start()
        self.dsh_request(info, "/recall", {"subject_key": "private-user"}, 403)
        self.assertIn("subjectKey", self.doctor(1))
        self.dsh_request(info, "/capture", {"text": "private-message"})
        output = self.doctor(0)
        self.assertIn("此前有 HTTP 请求失败", output)
        self.assertIn("重新计数", output)
        self.assertNotIn("subjectKey", output)
        self.assertNotIn(info["token"], output)

    def test_real_gateway_auth_and_platform_counts(self):
        info = self.start()
        output = self.doctor(0)
        self.assertIn("鉴权  已通过", output)
        self.assertIn("运行时门控 关闭", output)
        self.assertNotIn("运行版本与当前目录版本不一致", output)
        self.assertIn("暂无业务活动", output)
        self.assertNotIn(info["token"], output)
        for platform in ("qq_official", "telegram", "wechat", "private-user"):
            conn = HTTPConnection("127.0.0.1", info["port"], timeout=3)
            try:
                conn.request("POST", "/capture", json.dumps({"text": "private-message", "msg_id": platform}),
                             {"Authorization": "Bearer " + info["token"], "X-SeekMemory-Platform": platform})
                self.assertEqual(conn.getresponse().status, 200)
            finally:
                conn.close()
        for _ in range(2):
            output = self.doctor(0)
            for name in ("QQ 官方机器人", "Telegram", "微信", "其他来源"):
                self.assertIn(name + "  请求 1 · 失败 0 · 捕获 1", output)
            self.assertNotIn(info["token"], output)
            self.assertIn("不能证明账号已绑定或在线", output)
        conn = HTTPConnection("127.0.0.1", info["port"], timeout=3)
        try:
            conn.request("POST", "/recall", json.dumps({"subject_key": "private-user"}),
                         {"Authorization": "Bearer " + info["token"], "X-SeekMemory-Platform": "dsh"})
            self.assertEqual(conn.getresponse().status, 403)
        finally:
            conn.close()
        self.assertIn("subjectKey", self.doctor(1))
        os.utime(self.runtime, (1_000_000_000, 1_000_000_000))
        self.assertIn("发现文件早于当前服务", self.doctor(1))
        self.runtime.write_text(json.dumps(dict(info, token="private-token")))
        self.assertIn("鉴权失败", self.doctor(1))

    def test_empty_extraction_plan_has_no_body_or_length(self):
        info = self.start()
        with socket.create_connection(("127.0.0.1", info["port"]), timeout=3) as client:
            client.sendall(("GET /extract/plan HTTP/1.0\r\nAuthorization: Bearer "
                            + info["token"] + "\r\n\r\n").encode())
            with client.makefile("rb") as rx:
                headers, body = rx.read().split(b"\r\n\r\n", 1)
        self.assertIn(b" 204 ", headers)
        self.assertNotIn(b"content-length", headers.lower())
        self.assertEqual(body, b"")

    def test_dashboard_recovery_preserves_running_kernel_and_data(self):
        self.start()
        panel = self.folder / ".dashboard.json"
        deadline = time.monotonic() + 6
        while not panel.exists():
            self.assertLess(time.monotonic(), deadline)
            time.sleep(.03)
        original, runtime = panel.read_bytes(), self.runtime.read_bytes()
        valid = json.loads(original)
        with socket.socket() as closed:
            closed.bind(("127.0.0.1", 0))
            stale = json.dumps(dict(valid, port=closed.getsockname()[1])).encode()
        for broken in (b'{"private-token"', b" " * 8193, stale,
                       json.dumps(dict(valid, port=True)).encode(), json.dumps(dict(valid, token=[])).encode()):
            panel.write_bytes(broken)
            report = json.loads(self.doctor(1, "--json"))
            self.assertFalse(report["ok"])
            self.assertTrue(report["checks"]["authentication"])
            for marker in (".dashboard.json", "--panel", "--data-dir"):
                self.assertIn(marker, str(report["messages"]))
            self.assertNotIn(valid["token"], str(report))
            self.assertEqual(panel.read_bytes(), broken)
            self.assertEqual(self.runtime.read_bytes(), runtime)
        panel.unlink()
        # A kernel-only installation need not publish a Dashboard file.
        self.doctor(0)
        panel.write_bytes(original)
        self.doctor(0)
