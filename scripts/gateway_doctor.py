"""Read-only Python launcher checks. Never print credentials, response text or IDs."""

from __future__ import annotations

from datetime import datetime, timezone
from http.client import HTTPConnection, HTTPException
import json
from pathlib import Path
import re
import stat
import subprocess
import sys

from adapters.loopback.runtime import HOST_CONTRACT
from scripts import gateway_manager as manager

_COMMAND = "python scripts/start_gateway.py" if sys.platform == "win32" else "/bin/sh start-gateway.command"
_PLATFORMS = {
    "dsh": "DSH", "astrbot": "AstrBot", "qq": "QQ", "qq_official": "QQ 官方机器人",
    "onebot": "OneBot", "telegram": "Telegram", "wechat": "微信", "wecom": "企业微信",
    "discord": "Discord", "feishu": "飞书", "dingtalk": "钉钉", "slack": "Slack", "webchat": "网页会话",
}


class _CheckFailed(Exception):
    """Only static, actionable advice may be shown to the operator."""


def _installation() -> None:
    print(f"本目录  SeekMemory {manager.GATEWAY_VERSION or '版本未知'} · Python {sys.version.split()[0]}")
    if manager._complete(manager.ROOT / "pages/memory"):
        print("Dashboard  预构建资源检查通过。")
    elif (manager.ROOT / "dashboard/package.json").is_file():
        print(f"Dashboard  源码资源待构建，安装 pnpm 后执行 {_COMMAND} --panel。")
    else:
        print("Dashboard  资源不完整，请校验安装包后重新完整解压，保留数据目录。")
    try:
        version = subprocess.run(["node", "--version"], capture_output=True, timeout=2, check=True)
        match = re.fullmatch(rb"v(\d{1,3})\.(\d{1,3})\.\d{1,4}", version.stdout.strip())
        node = bool(match and tuple(map(int, match.groups())) >= (22, 16))
    except (OSError, subprocess.SubprocessError):
        node = False
    print("DSH  " + ("Node.js 版本符合要求。" if node else "接入 DSH 需另备 Node.js 22.16+，本次检查可继续。"))
    print("DSH  " + {
        "none": "未发现配置。需要接入时请先打开一次 DSH，退出后再运行自检。",
        "single": f"发现单个未链接配置。确认备份并退出 DSH 后执行 {_COMMAND} --launch。",
        "multiple": f"发现多个配置。用 {_COMMAND} --status 核对，再用 --launch --connect-dsh 配置名。",
        "linked": "已发现指向本目录的适配器链接。重启 DSH 后发送消息，再检查捕获计数。",
        "unknown": "无法确认接入方式。请检查 DSH_HOME 与现有适配器，避免覆盖自定义安装。",
    }[manager.dsh_setup()])


def _get(port: int, path: str, token: str = "") -> dict:
    conn = HTTPConnection("127.0.0.1", port, timeout=2)
    try:
        conn.request("GET", path, headers={"Authorization": "Bearer " + token} if token else {})
        response = conn.getresponse()
        if response.status in (401, 403):
            raise _CheckFailed("鉴权失败。请核对宿主与网关是否使用同一份最新 runtime.json，勿复制令牌。")
        if response.status == 503:
            raise _CheckFailed("网关尚未就绪，请稍后重试。")
        if response.status != 200:
            raise _CheckFailed("本机端口返回异常。请核对网关进程和版本，确认没有其他服务占用端口。")
        data = response.read(1_048_577)
        if len(data) > 1_048_576:
            raise ValueError
        result = json.loads(data)
        if not isinstance(result, dict):
            raise ValueError
        return result
    finally:
        conn.close()


def _count(value: object) -> int:
    if type(value) is not int or not 0 <= value <= 2**53 - 1:
        raise ValueError
    return value


def _activity(report: dict) -> bool:
    gateway, rows = report["gateway"], report["platforms"]
    if gateway["ready"] is not True or not isinstance(rows, list):
        raise ValueError
    queue = gateway["queue"]
    depth, limit = _count(queue["depth"]), _count(queue["max"])
    print(f"请求队列  {depth}/{limit}")
    if limit and depth >= limit:
        print("请求队列已满。请降低并发，稍后重试。")
    if not rows:
        print("本次启动后暂无业务活动。请在已接入的宿主发送测试消息，再执行 --doctor。")
    ok = True
    for row in rows:
        label = _PLATFORMS.get(row["platform"], "其他来源")
        code = _count(row["last_status"])
        timestamp = row["last_seen_at"]
        if type(timestamp) not in (int, float) or not 0 <= timestamp < 253402300799 or not 100 <= code < 600:
            raise ValueError
        at = datetime.fromtimestamp(timestamp, timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
        print(f"{label}  请求 {_count(row['requests'])} · 失败 {_count(row['errors'])} · "
              f"捕获 {_count(row['captures'])} · 召回 {_count(row['recalls'])} · "
              f"交付记录 {_count(row['deliveries'])} · 宿主报错 {_count(row['host_errors'])} · "
              f"抽取提交 {_count(row['extractions'])} · 最近 {at} HTTP {code}")
        if row["host_errors"]:
            print("本次启动后宿主曾上报错误，HTTP 成功仅代表网关接受请求。请核对宿主日志和模型配置。")
        if label == "DSH" and 200 <= code < 300:
            if not row["captures"]:
                print("尚未观察到 DSH 捕获。请在宿主发送消息，核对适配器加载和网关目录。")
            elif not row["recalls"]:
                print("DSH 已捕获但尚无召回请求。请在宿主继续对话，检查适配器接入。")
        if not 200 <= code < 300:
            ok = False
            print({403: "请核对宿主 subjectKey 与网关 owner_umo 是否一致。",
                   429: "网关队列已满，请降低请求频率后重试。",
                   503: "请检查网关负载，等待队列回落后再试。"}.get(code, "最近请求失败，请核对宿主版本和请求参数。"))
    return ok


def _gateway(folder: Path) -> bool:
    path = folder / "runtime.json"
    try:
        meta = path.lstat()
    except FileNotFoundError:
        raise _CheckFailed(f"未发现 runtime.json。请确认 --data-dir，或先执行 {_COMMAND} --panel。") from None
    if not stat.S_ISREG(meta.st_mode) or meta.st_size > 8192:
        raise _CheckFailed("runtime.json 不是正常发现文件。请核对 --data-dir 并重启网关。")
    try:
        info = json.loads(path.read_bytes())
        port, token = info["port"], info["token"]
        if (type(port) is not int or not 1 <= port <= 65535 or not isinstance(token, str)
                or not re.fullmatch(r"[!-~]{1,4096}", token)):
            raise ValueError
    except (KeyError, TypeError, ValueError):
        raise _CheckFailed("runtime.json 格式无效。请重启网关生成新文件，勿手动编辑。") from None
    health = _get(port, "/healthz")
    if health.get("ok") is not True or health.get("ready") is not True:
        raise _CheckFailed("网关尚未就绪或端口不匹配。请检查启动窗口并稍后重试。")
    if any(type(item.get("host_contract")) is not int or item["host_contract"] != HOST_CONTRACT
           for item in (info, health)):
        raise _CheckFailed("发现文件或运行中网关的协议不兼容，请核对安装版本。")
    started = health.get("started_at")
    if type(started) not in (int, float) or not 0 < started <= meta.st_mtime + 2:
        raise _CheckFailed("发现文件早于当前服务。请检查目录和进程，重启网关。")
    print("网关  本机可达，协议匹配。")
    version = health.get("app_version")
    if not isinstance(version, str) or len(version) > 64 or not re.fullmatch(
        r"[0-9]+\.[0-9]+\.[0-9]+(?:-[0-9A-Za-z.-]+)?", version
    ):
        version = "未知"
    gate = health.get("runtime_gate_enabled")
    state = "未知"
    if isinstance(gate, bool):
        state = "开启" if gate else "关闭"
    print(f"运行中  SeekMemory {version} · 运行时门控 {state}")
    if manager.GATEWAY_VERSION and version != manager.GATEWAY_VERSION:
        print("运行版本与当前目录版本不一致或无法确认。请核对启动目录和自启服务，停机备份后再切换版本。")
    runtime = health.get("runtime_contract")
    if runtime is not None and (type(runtime) is not int or runtime != 1):
        raise _CheckFailed("运行时协议不兼容。请核对 DSH 适配器和网关版本。")
    status = _get(port, "/status", token)
    pending = _count(status["progress"]["pending"])
    print(f"鉴权  已通过 · 待抽取 {pending} 条。捕获后还需抽取提交才能形成可召回记忆。")
    if pending:
        print("若持续积压，请核对 DSH 的 extractEnabled、llmProvider 和 llmModel。调用模型可能产生费用。")
    if status.get("ledger_valid") is not True:
        raise _CheckFailed("无法确认账本校验通过，请保留备份并检查数据目录。")
    if "platforms" not in health.get("capabilities", []):
        print("旧版网关未声明平台监控能力，请升级后查看活动。")
        return True
    return _activity(_get(port, "/platforms", token))


def diagnose(folder: Path) -> int:
    """Inspect installation and process probes without creating a directory or capturing a test turn."""
    _installation()
    print("独立 Gateway  以下仅为本次启动以来的请求记录，平台标签不能证明账号已绑定或在线。")
    print("QQ 官方机器人、Telegram、微信  使用 AstrBot 时请在 AstrBot 配置对应平台并启用 SeekMemory。"
          "独立网关不会代为登录。请在已配置的主人私聊发送“查看平台状态”。")
    print("使用自定义目录时，所有命令都要追加原来的 --data-dir 参数。")
    try:
        return 0 if _gateway(folder) else 1
    except _CheckFailed as exc:
        print(f"检查未通过  {exc}")
    except ConnectionRefusedError:
        print("检查未通过  发现文件指向的端口未监听。请核对网关是否已退出及 --data-dir，不要手动改写 runtime.json。")
    except TimeoutError:
        print("检查未通过  本机请求超时。请核对网关是否已退出、启动窗口和系统负载。")
    except (OSError, KeyError, ValueError, HTTPException, TypeError, RecursionError, OverflowError):
        print("检查未通过  无法读取网关状态。请检查服务是否运行、目录权限和安装包版本。")
    return 1
