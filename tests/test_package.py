"""验证安装包边界，并独立运行其中的后端。"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from http.client import HTTPConnection
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.package_gateway import EXTRA, package_gateway  # noqa: E402
from scripts.package_plugin import package_plugin  # noqa: E402
from platform_support import symlink_or_skip  # noqa: E402


class PackageTests(unittest.TestCase):
    def setUp(self) -> None:
        """创建包含真实后端文件和最小构建资源的源码目录。"""
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / "checkout"
        self.root.mkdir()
        self.output = Path(self.temp.name) / "dist"
        for name in (
            "main.py",
            "metadata.yaml",
            "_conf_schema.json",
            "LICENSE-MIT",
            "LICENSE-APACHE",
            "store/schema.sql",
        ):
            target = self.root / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / name, target)
        for directory in (
            "app",
            "adapters",
            "core",
            "store",
            "recall",
            "perceive",
            "maintain",
            "webui",
            "services",
        ):
            for source in (ROOT / directory).rglob("*.py"):
                target = self.root / source.relative_to(ROOT)
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(source, target)
        shutil.copytree(ROOT / "persona_seeds", self.root / "persona_seeds")
        self.view = self.root / "pages/memory"
        (self.view / "assets").mkdir(parents=True)
        (self.view / "index.html").write_text(
            '<link href="./assets/app.css"><script src="./assets/app.js"></script>',
            encoding="utf-8",
        )
        (self.view / "LICENSES.md").write_text("Fixture licenses", encoding="utf-8")
        (self.view / "ASSET-LICENSES.txt").write_text(
            "Fixture asset licenses", encoding="utf-8"
        )
        (self.view / "assets/app.js").write_text(
            "console.log('production')", encoding="utf-8"
        )
        (self.view / "assets/app.css").write_text(
            "body { color: black }", encoding="utf-8"
        )
        (self.root / ".gitignore").write_text("/pages/\n", encoding="utf-8")
        for name in (
            ".env",
            "core/private.db",
            "tests/fixture.py",
            "dashboard/src/demo.ts",
            "openapi.yaml",
            "requirements-dev.txt",
            "dashboard/src/contracts/generated.ts",
            "dashboard/tools/api-codegen/package.json",
            "dashboard/node_modules/.tmp/backend-contract.json",
        ):
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("not distributable", encoding="utf-8")
        subprocess.run(["git", "init", "-q", str(self.root)], check=True)
        subprocess.run(
            ["git", "-C", str(self.root), "add", "."], check=True, capture_output=True
        )
        (self.root / "core/untracked.py").write_text(
            "local_only = True", encoding="utf-8"
        )

    def _prepare_gateway(self) -> None:
        for name in EXTRA:
            target = self.root / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / name, target)
        subprocess.run(["git", "add", "scripts", "adapters/dsh", "start-gateway.command"],
                       check=True, cwd=self.root)
        (self.root / "adapters/dsh/src/local-only.js").touch()
        self.output.mkdir()

    def test_both_packages_reject_missing_deferred_page(self):
        self._prepare_gateway()
        assets = self.view / "assets"
        page = assets / "secondary.js"
        page.write_bytes(b"page")
        (assets / "app.js").write_text('import("./secondary.js")')
        entries = [f"assets/{p.name} {hashlib.sha256(p.read_bytes()).hexdigest()}"
                   for p in sorted(assets.iterdir())]
        encoded = base64.b64encode("\n".join(entries).encode()).decode()
        index = self.view / "index.html"
        index.write_text(f'<body data-seekmemory-assets="v1:{encoded}">' + index.read_text())
        package_gateway(self.root, self.output)
        page.unlink()
        for build in (package_plugin, package_gateway):
            with self.assertRaisesRegex(ValueError, "Dashboard"):
                build(self.root, self.output)

    def _published_pair(self):
        self._prepare_gateway()
        entries = [f"assets/{p.name} {hashlib.sha256(p.read_bytes()).hexdigest()}"
                   for p in sorted((self.view / "assets").iterdir())]
        encoded = base64.b64encode("\n".join(entries).encode()).decode()
        index = self.view / "index.html"
        index.write_text(f'<body data-seekmemory-assets="v1:{encoded}">' + index.read_text())
        plugin = package_plugin(self.root, self.output)
        gateway = package_gateway(self.root, self.output)
        installed = self.output / "SeekMemory-Gateway"
        old = self.output / "private-directory"
        with ZipFile(gateway) as archive:
            archive.extractall(self.output)
        with ZipFile(plugin) as archive:
            archive.extractall(old)
        return plugin, gateway, installed, old

    def test_offline_switch_and_rollback_both_packages(self):
        plugin, gateway, installed, old = self._published_pair()
        cli = installed / "scripts/offline_upgrade.py"
        for archive, program, host in ((plugin, old, ["--astrbot-version", "4.30.5"]), (gateway, installed, [])):
            marker = program / "metadata.yaml"
            original = marker.read_bytes()
            legacy = original + b"# old program\n"
            marker.write_bytes(legacy)
            args = [sys.executable, "-IBS", "-X", "utf8", str(cli), "--installed", str(program)]
            plan = subprocess.run([*args, str(archive), *host], capture_output=True, cwd=self.output, timeout=15)
            self.assertEqual(plan.returncode, 0, plan.stdout)
            self.assertEqual(marker.read_bytes(), legacy)
            upgrade = subprocess.run([*args, str(archive), *host, "--confirm-stopped"],
                                     cwd=self.output, capture_output=True, timeout=15)
            self.assertEqual(upgrade.returncode, 0, upgrade.stdout)
            self.assertEqual(marker.read_bytes(), original)
            if archive == gateway and os.name != "nt":
                self.assertTrue(os.access(program / "start-gateway.command", os.X_OK))
            rollback = subprocess.run([*args, "--rollback", "--confirm-stopped"], capture_output=True,
                                      cwd=self.output, timeout=15)
            self.assertEqual(rollback.returncode, 0, rollback.stdout)
            self.assertEqual(marker.read_bytes(), legacy)

    def test_preflight_both_archives_in_an_isolated_installation(self):
        plugin, gateway, installed, old = self._published_pair()
        script = installed / "scripts/check_upgrade.py"
        sentinel = old / "memory.db"
        sentinel.write_bytes(b"private-value")

        def check(code, label, *args):
            result = subprocess.run([sys.executable, "-IBS", "-X", "utf8", str(script), *args],
                                    cwd=self.output, text=True, encoding="utf-8", capture_output=True, timeout=10)
            self.assertEqual(result.returncode, code, result.stdout + result.stderr)
            self.assertIn(label, result.stdout)
            self.assertNotIn("private-", result.stdout + result.stderr)
            self.assertFalse(result.stderr)
            self.assertEqual(sentinel.read_bytes(), b"private-value")

        check(0, "所选预检通过", gateway, "--installed", installed)
        check(0, "所选预检通过", plugin, "--installed", old, "--astrbot-version", "4.30.5")
        check(1, "目标类型不一致", plugin, "--installed", installed)
        check(1, "版本过低", plugin, "--astrbot-version", "4.24.0")
        check(3, "缺少管理页接口", plugin, "--astrbot-version", "4.24.1")
        config = old / "_conf_schema.json"
        config.write_text('{"private-old":{"type":"int"}}')
        check(3, "配置定义移除", plugin, "--installed", old)
        (installed / "store/schema.sql").write_text("private-legacy")
        check(3, "建表文件变化", gateway, "--installed", installed)
        metadata = old / "metadata.yaml"
        metadata.write_text(metadata.read_text(encoding="utf-8") + "version: 1.0.0\n", encoding="utf-8")
        check(1, "元数据", plugin, "--installed", old)
        plugin.write_bytes(b"broken")
        check(1, "SHA256 不匹配", plugin)
        gateway.with_suffix(".zip.sha256").unlink()
        check(1, "缺少 seekmemory-gateway.zip.sha256", gateway)

    def test_distribution_gate_runs_isolated_packages_and_rejects_mismatched_archives(self):
        _plugin, gateway, _installed, _old = self._published_pair()
        args = [sys.executable, "-IBS", "-X", "utf8", str(ROOT / "scripts/verify_distribution.py"),
                "--dist", str(self.output), "--json"]

        def acceptance(expected):
            result = subprocess.run(args, cwd=self.output, capture_output=True, timeout=45)
            self.assertEqual(result.returncode, expected, result.stdout + result.stderr)
            self.assertNotIn(b"private-", result.stdout + result.stderr)
            self.assertNotIn(b"Traceback", result.stderr)
            report = json.loads(result.stdout)
            self.assertEqual(report["ok"], expected == 0)
            return report["checks"]

        with ZipFile(gateway) as bundle:
            cmd = bundle.read("SeekMemory-Gateway/start-gateway.cmd")
            self.assertIn(b"\r\n", cmd)
            self.assertNotIn(b"\r", bundle.read("SeekMemory-Gateway/start-gateway.command"))
        checks = acceptance(0)
        for name in ("native_launcher", "missing_runtime", "gateway_started", "dashboard_http",
                     "strict_doctor", "redacted", "no_profile_changes"):
            self.assertIs(checks[name], True)
        with ZipFile(gateway) as bundle:
            files = {name: bundle.read(name) for name in bundle.namelist()}
        files["SeekMemory-Gateway/store/__init__.py"] = b"raise RuntimeError()"
        with ZipFile(gateway, "w") as bundle:
            for name, data in files.items():
                bundle.writestr(name, data)
        gateway.with_suffix(".zip.sha256").write_text(
            f"{hashlib.sha256(gateway.read_bytes()).hexdigest()}  {gateway.name}\n")
        mismatch = acceptance(1)
        self.assertFalse(mismatch["shared_payload"])
        self.assertNotIn("gateway_started", mismatch)
        gateway.write_bytes(b"private-archive")
        self.assertFalse(acceptance(1)["execution"])

    def test_gateway_version_and_optional_tag(self):
        self._prepare_gateway()
        (self.root / "metadata.yaml").write_text('version: "1.2.3-rc.1"\n', encoding="utf-8")
        archive = package_gateway(self.root, self.output)
        checksum = archive.with_suffix(".zip.sha256")
        expected = archive.read_bytes(), checksum.read_bytes()
        package_gateway(self.root, self.output, tag="v1.2.3-rc.1")
        self.assertEqual((archive.read_bytes(), checksum.read_bytes()), expected)
        with self.assertRaisesRegex(ValueError, "不匹配"):
            package_gateway(self.root, self.output, tag="v1.2.3")
        self.assertEqual((archive.read_bytes(), checksum.read_bytes()), expected)
        with ZipFile(archive) as bundle:
            bundle.extractall(self.output)
        home = self.output / "empty"
        home.mkdir()
        cli = self.output / "SeekMemory-Gateway/scripts/start_gateway.py"
        result = subprocess.run([sys.executable, "-IBS", str(cli), "--version"], cwd=home,
                                env={**os.environ, "HOME": str(home), "USERPROFILE": str(home),
                                     "DSH_HOME": str(home), "PATH": ""},
                                capture_output=True, check=True, timeout=10)
        self.assertIn(b"1.2.3-rc.1", result.stdout)
        self.assertEqual(list(home.iterdir()), [])

    def test_interrupted_dashboard_discovery_recovers_after_normal_restart(self):
        self._prepare_gateway()
        with ZipFile(package_gateway(self.root, self.output)) as archive:
            archive.extractall(self.output)
        cli = self.output / "SeekMemory-Gateway/scripts/start_gateway.py"
        home = self.output / "isolated"
        home.mkdir()
        env = {**os.environ, "HOME": str(home), "USERPROFILE": str(home),
               "DSH_HOME": str(home / "dsh"), "PYTHONUTF8": "1", "PATH": ""}
        folder = home / ".seekmemory/kernel"
        discovery = folder / ".dashboard.json"
        runtime = folder / "runtime.json"
        opened = home / "browser-opened"
        wrapper = """
import pathlib, runpy, sys, webbrowser
def opened(url):
    (pathlib.Path.home() / "browser-opened").touch()
    return True
webbrowser.open = opened
sys.argv = sys.argv[1:]
runpy.run_path(sys.argv[0], run_name="__main__")
"""
        args = [sys.executable, "-IBS", "-X", "utf8", "-c", wrapper, str(cli)]
        broken = b'{"private-sentinel"'
        for interrupted in (True, False):
            child = subprocess.Popen(args, cwd=home, env=env, stdout=subprocess.DEVNULL,
                                     stderr=subprocess.DEVNULL)
            try:
                deadline = time.monotonic() + 12
                while not discovery.exists() or discovery.read_bytes() == broken:
                    self.assertIsNone(child.poll())
                    self.assertLess(time.monotonic(), deadline)
                    time.sleep(.04)
                before = runtime.read_bytes()
                if interrupted:
                    discovery.write_bytes(broken)
                flags = ["--launch", "--connect-dsh", "absent"] if interrupted else ["--panel"]
                result = subprocess.run([*args, *flags], cwd=home, env=env, timeout=10,
                                        capture_output=True, text=True, encoding="utf8")
                output = result.stdout + result.stderr
                self.assertEqual(result.returncode, int(interrupted))
                self.assertEqual(opened.exists(), not interrupted)
                self.assertTrue(before == runtime.read_bytes())
                self.assertIsNone(child.poll())
                self.assertFalse((home / "dsh").exists())
                for value in ("private-sentinel", "Traceback", "#launch=", json.loads(before)["token"]):
                    self.assertNotIn(value, output)
                if interrupted:
                    self.assertIn(".dashboard.json", output)
                    self.assertIn("--panel", output)
                    self.assertEqual(discovery.read_bytes(), broken)
            finally:
                child.terminate()
                child.wait(timeout=10)
            self.assertTrue((folder / "memory.db").is_file())

    def test_gateway_is_separate_reproducible_and_boots_without_checkout(self):
        self._prepare_gateway()
        checksum = self.output / "SHA256SUMS"
        checksum.write_text("plugin")
        archive = package_gateway(self.root, self.output)
        first = archive.read_bytes()
        self.assertEqual(first, package_gateway(self.root, self.output).read_bytes())
        self.assertEqual(checksum.read_text(), "plugin")
        self.assertEqual(archive.with_suffix(".zip.sha256").read_text(),
                         f"{hashlib.sha256(first).hexdigest()}  {archive.name}\n")
        with ZipFile(archive) as bundle:
            names = bundle.namelist()
            self.assertEqual(len(names), len(set(names)))
            self.assertTrue(all(p.startswith("SeekMemory-Gateway/") for p in names))
            self.assertFalse(any(p.endswith(("/main.py", ".db", ".env", "local-only.js"))
                                 or "/node_modules/" in p or "/test/" in p for p in names))
            self.assertEqual(bundle.getinfo("SeekMemory-Gateway/start-gateway.command").external_attr >> 16, 0o100755)
            bundle.extractall(self.output / "space here")
        gateway = self.output / "space here/SeekMemory-Gateway"
        home = self.output / "isolated"
        home.mkdir()
        code = """
import pathlib, runpy, sys, threading, webbrowser
def opened(url):
    (pathlib.Path.home() / "opened").touch()
    threading.Event().wait()
webbrowser.open = opened
sys.argv = [sys.argv[1], "--panel"]
runpy.run_path(sys.argv[0], run_name="__main__")
"""
        env = {**os.environ, "HOME": str(home), "USERPROFILE": str(home),
               "DSH_HOME": str(home), "PATH": ""}
        args = [sys.executable, "-IBS", "-c", code, str(gateway / "scripts/start_gateway.py")]
        with subprocess.Popen(args, env=env, cwd=home, stdout=subprocess.DEVNULL) as child:
            try:
                deadline = time.monotonic() + 15
                while not (home / "opened").exists():
                    self.assertIsNone(child.poll())
                    self.assertLess(time.monotonic(), deadline)
                    time.sleep(0.05)
                # A foreground browser must not block kernel startup or shutdown.
                folder = home / ".seekmemory/kernel"
                port = json.loads((folder / "runtime.json").read_text())["port"]
                conn = HTTPConnection("127.0.0.1", port, timeout=3)
                try:
                    conn.request("GET", "/healthz")
                    self.assertTrue(json.loads(conn.getresponse().read())["ok"])
                finally:
                    conn.close()
            finally:
                child.terminate()
                try:
                    child.wait(timeout=8)
                except subprocess.TimeoutExpired:
                    child.kill()
                    raise
        if os.name == "posix":
            self.assertFalse((folder / "runtime.json").exists())
            self.assertFalse((folder / ".dashboard.json").exists())
        self.assertTrue((home / ".seekmemory/kernel/memory.db").is_file())
        stale = self.view / "assets/obsolete.js"
        stale.write_text("old version")
        with self.assertRaisesRegex(ValueError, "未引用"):
            package_gateway(self.root, self.output)
        self.assertEqual(first, archive.read_bytes())
        stale.unlink()
        (self.root / "adapters/dsh/tools/connect-local.mjs").unlink()
        with self.assertRaises(ValueError):
            package_gateway(self.root, self.output)

    def test_gateway_zip_launch_capture_and_uninstall(self) -> None:
        node = shutil.which("node")
        if not node:
            self.skipTest("Gateway DSH integration requires Node.js 22.16+")
        version = subprocess.check_output([node, "-p", "process.versions.node"], text=True)
        if tuple(map(int, version.split(".")[:2])) < (22, 16):
            self.skipTest("Gateway DSH integration requires Node.js 22.16+")
        self._prepare_gateway()
        with ZipFile(package_gateway(self.root, self.output)) as bundle:
            bundle.extractall(self.output / "space here")
        gateway = self.output / "space here/SeekMemory-Gateway"
        home = self.output / "home"
        profile = home / "profiles/web"
        profile.mkdir(parents=True)
        pkg = profile / "package.json"
        patch = profile / "cordis.patch.yml"
        pkg.write_bytes(b"{}")
        patch.write_bytes(b"# original\n[]\n")
        env = {**os.environ, **dict.fromkeys(
            ("HOME", "USERPROFILE", "DSH_HOME", "XDG_CONFIG_HOME"), str(home))}
        cli = str(gateway / "scripts/start_gateway.py")
        # Pipe the single-use URL directly to the probe.
        launch = """
import contextlib, runpy, sys, webbrowser
def opened(url):
    print(url, file=sys.__stdout__, flush=True)
    return True
webbrowser.open = opened
sys.argv = sys.argv[1:]
with contextlib.redirect_stdout(sys.stderr):
    runpy.run_path(sys.argv[0], run_name="__main__")
"""
        with subprocess.Popen([sys.executable, "-IBS", "-c", launch, cli, "--launch"],
                              env=env, cwd=home, stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL) as child:
            try:
                subprocess.run([node, str(ROOT / "tests/fixtures/gateway_probe.mjs"), str(gateway)],
                               env=env, cwd=home, stdin=child.stdout, check=True, timeout=25)
            finally:
                child.terminate()
                try:
                    child.wait(timeout=8)
                except subprocess.TimeoutExpired:
                    child.kill()
                    raise
        subprocess.run([sys.executable, "-IBS", cli, "--uninstall", "web"], env=env,
                       cwd=home, check=True, timeout=10, stdout=subprocess.DEVNULL)
        self.assertEqual(pkg.read_bytes(), b"{}")
        self.assertEqual(patch.read_bytes(), b"# original\n[]\n")
        self.assertFalse(os.path.lexists(profile / "node_modules/dsh-seekmemory"))
        self.assertTrue((home / ".seekmemory/kernel/memory.db").is_file())

    def test_runtime_allowlist_and_reproducible_checksum(self) -> None:
        """排除开发及本地文件，保留运行资源。"""
        archive = package_plugin(self.root, self.output)
        first = archive.read_bytes()
        with ZipFile(archive) as bundle:
            names = set(bundle.namelist())
            self.assertTrue(
                {
                    "persona_seeds/index.json",
                    "persona_seeds/big_fish/persona.json",
                    "persona_seeds/big_fish/LICENSE",
                    "main.py",
                    "app/checkpoint.py",
                    "app/contracts.py",
                    "adapters/astrbot/hooks.py",
                    "adapters/astrbot/plugin.py",
                    "adapters/astrbot/context.py",
                    "services/access_service.py",
                    "services/ingest_service.py",
                    "store/schema.sql",
                    "pages/memory/index.html",
                }
                <= names
            )
            self.assertTrue(
                {"LICENSE-MIT", "LICENSE-APACHE", "pages/memory/LICENSES.md"} <= names
            )
            self.assertFalse(
                {
                    ".env",
                    "core/private.db",
                    "core/untracked.py",
                    "tests/fixture.py",
                    "dashboard/src/demo.ts",
                    "openapi.yaml",
                    "requirements-dev.txt",
                    "dashboard/src/contracts/generated.ts",
                    "dashboard/tools/api-codegen/package.json",
                    "dashboard/node_modules/.tmp/backend-contract.json",
                }
                & names
            )
            self.assertIsNone(bundle.testzip())
        self.assertEqual(first, package_plugin(self.root, self.output).read_bytes())
        self.assertEqual(
            (self.output / "SHA256SUMS").read_text(encoding="utf-8"),
            f"{hashlib.sha256(first).hexdigest()}  {archive.name}\n",
        )

    def test_persona_assets_reject_missing_license_symlinks_and_oversize(self):
        license_path = self.root / "persona_seeds/big_fish/LICENSE"
        original = license_path.read_bytes()
        license_path.unlink()
        with self.assertRaises(ValueError): package_plugin(self.root, self.output)
        symlink_or_skip(self, license_path, ROOT / "LICENSE-MIT")
        with self.assertRaises(ValueError): package_plugin(self.root, self.output)
        license_path.unlink()
        license_path.write_bytes(b"x" * 65537)
        with self.assertRaises(ValueError): package_plugin(self.root, self.output)
        license_path.write_bytes(original)
        (self.root / "persona_seeds/index.json").write_text('["../escape"]', encoding="utf-8")
        with self.assertRaises(ValueError): package_plugin(self.root, self.output)

    def test_packaged_artwork_is_validated_and_reproducible(self):
        from persona_pack_fixture import png
        target = self.root / "persona_seeds/big_fish/artwork.png"
        target.write_bytes(png())
        subprocess.run(["git", "-C", str(self.root), "add", str(target)], check=True)
        archive = package_plugin(self.root, self.output)
        with ZipFile(archive) as bundle:
            self.assertEqual(bundle.read("persona_seeds/big_fish/artwork.png"), png())
        for contents in [b"", b"fake png", png()[:-1], b"x" * (2 * 1024 * 1024 + 1)]:
            target.write_bytes(contents)
            with self.assertRaises(ValueError): package_plugin(self.root, self.output)
        target.unlink()
        symlink_or_skip(self, target, ROOT / "LICENSE-MIT")
        with self.assertRaises(ValueError): package_plugin(self.root, self.output)

    def test_missing_runtime_resource_fails(self) -> None:
        """SQL 表结构缺失时不生成 ZIP。"""
        (self.root / "store/schema.sql").unlink()
        with self.assertRaisesRegex(ValueError, "运行文件缺失或为空"):
            package_plugin(self.root, self.output)
        self.assertFalse(self.output.exists())

    def test_missing_or_unbuilt_frontend_fails(self) -> None:
        """要求包含生产资源、许可证声明及可解析的入口 URL。"""
        for name in (
            "index.html",
            "LICENSES.md",
            "ASSET-LICENSES.txt",
            "assets/app.js",
            "assets/app.css",
        ):
            with self.subTest(name=name):
                path = self.view / name
                contents = path.read_bytes()
                path.unlink()
                with self.assertRaises(ValueError):
                    package_plugin(self.root, self.output)
                path.write_bytes(contents)
        (self.view / "index.html").write_text(
            '<script src="/src/main.tsx"></script>', encoding="utf-8"
        )
        with self.assertRaisesRegex(ValueError, "相对路径引用已打包的生产资源"):
            package_plugin(self.root, self.output)

    def test_tag_must_match_metadata(self) -> None:
        """标签必须对应安装包中实际包含的版本。"""
        (self.root / "metadata.yaml").write_text(
            'version: "1.2.3-rc.1"\n', encoding="utf-8"
        )
        package_plugin(self.root, self.output, "v1.2.3-rc.1")
        with self.assertRaisesRegex(ValueError, "不匹配"):
            package_plugin(self.root, self.output, "v1.2.3")

    def test_missing_font_reference_fails(self) -> None:
        """入口有效时仍需检查 CSS 引用的次级资源是否缺失。"""
        (self.view / "assets/app.css").write_text(
            '@font-face { src: url("./missing.woff2") }', encoding="utf-8"
        )
        with self.assertRaisesRegex(ValueError, "CSS 引用了未打包"):
            package_plugin(self.root, self.output)

    def test_source_maps_and_mock_bundles_fail(self) -> None:
        """防止开发数据和源码映射进入发布资源。"""
        source_map = self.view / "assets/app.js.map"
        source_map.write_text("{}", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "构建资源类型不受支持"):
            package_plugin(self.root, self.output)
        source_map.unlink()
        (self.view / "assets/app.js").write_text(
            'const id = "mock_memory_001"', encoding="utf-8"
        )
        with self.assertRaisesRegex(ValueError, "开发代码"):
            package_plugin(self.root, self.output)

    def test_backend_runs_from_extracted_archive(self) -> None:
        """脱离源码目录，对解压文件执行冒烟测试。"""
        archive = package_plugin(self.root, self.output)
        installed = Path(self.temp.name) / "installed"
        with ZipFile(archive) as bundle:
            bundle.extractall(installed)
        # 测试框架位于分发 ZIP 之外。
        (installed / "tests").mkdir()
        shutil.copyfile(ROOT / "tests/test_smoke.py", installed / "tests/test_smoke.py")
        result = subprocess.run(
            [
                sys.executable,
                "-X",
                "utf8",
                "-I",
                str(installed / "tests/test_smoke.py"),
            ],
            cwd=installed,
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

        probe = installed / "tests" / "test_seekmemory_context_import.py"
        probe.write_text(
            "import sys\n"
            "from pathlib import Path\n"
            "sys.path.insert(0, str(Path(__file__).resolve().parents[1]))\n"
            "from adapters.astrbot.context import SeekMemoryContextAdapter\n"
            "from app.runtime import MemoryContext, MemoryContextRequest\n"
            "context = SeekMemoryContextAdapter(lambda event: MemoryContext(\n"
            "    text='block', info={'final_ids': ('a1',)}\n"
            ")).build_context(MemoryContextRequest('s1', 'hello'))\n"
            "assert context.text == 'block'\n"
            "assert context.info['final_ids'] == ('a1',)\n",
            encoding="utf-8",
        )
        result = subprocess.run(
            [sys.executable, "-I", str(probe)],
            cwd=installed,
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
