# SeekMemory Gateway

## 中文

第一次使用请先校验安装包，打开管理页后再决定是否接入个人 DSH。只想在 QQ 官方机器人、Telegram 或微信上使用时，请在 AstrBot 安装同一版本的 `astrbot_plugin_seekmemory.zip`，平台登录由 AstrBot 负责。

解压前，将 `seekmemory-gateway.zip` 和可信构建方提供的 `seekmemory-gateway.zip.sha256` 放在同一目录。在该目录执行对应命令（本地打包后先执行 `cd dist`）。

- macOS 运行 `shasum -a 256 -c seekmemory-gateway.zip.sha256`。
- Linux 运行 `sha256sum -c seekmemory-gateway.zip.sha256`。
- Windows PowerShell 运行 `Get-FileHash .\seekmemory-gateway.zip -Algorithm SHA256`，将 Hash 与校验文件第一列逐位比对，忽略大小写。

校验只能确认文件与预期内容一致，不能证明发布者身份。来源不明、缺少可信校验值或校验失败时，请停止安装并重新获取。校验通过后完整解压，进入 `SeekMemory-Gateway` 目录。

请长期保留解压目录。需要 Python 3.10 以上版本，接入 DeepSeek Harness（DSH）还需 Node.js 22.16 以上版本。管理界面已预构建，无需 Git 或 pnpm。以下命令适用于 macOS 和 Linux。Windows 请将 `/bin/sh start-gateway.command` 替换为 `python scripts/start_gateway.py`。

若提示 Dashboard 资源不完整，请核对 ZIP 校验和并重新完整解压。无需清空记忆库。

### 首次启动与接入

1. macOS 双击 `start-gateway.command`，选 7 打开管理界面。也可在解压目录运行 `/bin/sh start-gateway.command --panel`。此操作保留宿主配置。
2. 仅供个人使用。需要接入时，先打开一次 DSH 创建配置，随后退出宿主。运行 `/bin/sh start-gateway.command --launch`，只有一个配置时将备份并接入。多个配置时先用 `/bin/sh start-gateway.command --status` 核对名称与接入状态，再在网关详情「如何接入 DSH 配置」中输入目标配置名，复制并运行接入命令。重启宿主并发送消息，查看管理页顶部的捕获计数。自动抽取默认关闭。
3. 前台运行时保留终端，按 Ctrl+C 停止。默认记忆库在 `~/.seekmemory/kernel`，请勿同时用其他进程写入。使用自定义目录时，每次都附上相同的 `--data-dir` 参数。
4. 删除或移动程序目录前，退出宿主并停止前台网关。在原目录运行 `/bin/sh start-gateway.command --uninstall 配置名`，恢复适配器配置并关闭用户自启。记忆和备份会保留。若提示配置已变化，请先核对备份，勿直接删除目录。

### Windows 打开和验收

在完整解压的目录中双击 `start-gateway.cmd` 打开管理页。启动器使用现有的 Python 3.10 或更新版本，默认执行 `--panel`，不会自动修改 DSH 配置。若找不到解释器，请先安装 Python 并确认终端能运行 `python --version`。保留网关窗口，在此目录另开 PowerShell 运行：

```powershell
.\start-gateway.cmd --version
.\start-gateway.cmd --doctor --strict
```

macOS 和 Linux 可运行 `/bin/sh start-gateway.command --doctor --strict`。新包严格检查会额外核对 Dashboard 资源清单、运行版本、运行时协议、门控报告、平台统计和队列可用空间。门控关闭或没有平台活动仍可通过。追加 `--json` 输出机器可读报告。跨版本升级请使用新版本的可信工具，旧版工具可能不认识新的 Windows 入口。

### 可选步骤 · 开启自动记忆

在 Dashboard 顶栏打开网关连接详情，选择「自动记忆 → 宿主抽取设置」。只填写 DSH 已配置的服务商和模型 ID。退出 DSH 并备份当前 profile 的 `cordis.patch.yml`，将生成的三项合并到 `dsh-seekmemory` 的 `config` 下，保留原有路径和主体。重启 DSH 后重新计数，发送一条测试偏好，到记忆库核对。启用后可能产生模型费用。自动卸载前恢复本次修改前的文件。

### 离线检查安装包和升级差异

从可信源码或已有的可信 Gateway 目录运行以下命令。请使用 Python 3.10 以上版本。将官方原名的 ZIP 与可信校验文件放在一起，插件用 `SHA256SUMS`，Gateway 用 `seekmemory-gateway.zip.sha256`。不要先运行待验证包里的脚本。

```bash
python scripts/check_upgrade.py dist/astrbot_plugin_seekmemory.zip --astrbot-version 4.30.5
python scripts/check_upgrade.py dist/seekmemory-gateway.zip --installed /path/to/SeekMemory-Gateway
```

请替换为实际路径和 AstrBot 版本。两类包都可使用 `--installed` 指向已安装的同类程序根目录，首次安装省略。未提供 `--astrbot-version` 时只显示最低版本要求，无法核对实际宿主。预检不联网、不解压或执行 ZIP 中的代码，不打开用户配置或数据库，也不会安装或升级。

- 退出码 0 表示所选文件检查通过。校验和不能证明来源可信，程序文件一致也不能保证旧数据兼容。
- 退出码 1 表示校验或文件检查失败、目标类型不匹配、宿主过旧或检测到降级。先停止安装并核对提示。
- 退出码 3 表示需人工核对，例如建表文件变化、配置定义移除或默认值变化，或已知宿主版本缺少管理页接口。切换前请先阅读迁移与回退说明，停机、保留原包并备份整个数据目录。

### 离线升级和回退

先停止 AstrBot 或 Gateway、DSH 和相关自动重启服务，备份完整数据目录，核对发行说明。请在目标目录外保留一份带升级工具的可信源码或可信 Gateway 目录，切换到该目录执行命令。请勿在目标目录中操作，也不要直接运行待验证包内的代码。

1. 将 ZIP 和可信校验文件放在同一目录，按实际路径选择下方一条命令预览。插件必须填写宿主的实际版本。`--installed` 指向原程序根目录，数据、用户配置和源码须与程序分开存放。
2. 确认已停机、备份并核对兼容性后，在所选命令末尾追加 `--confirm-stopped` 再执行。工具无法判断其他主机是否仍在写入。预检失败或需人工核对时不会切换。确认后会在同级目录暂存和复核目标程序，将原程序整体保存在同级隐藏目录 `.程序目录名.seekmemory-upgrades`，再将新版放入原路径。
3. 手动重启并验证。Gateway 可用 `--doctor` 核对运行版本和接入状态，插件可从管理页进行收发验收。工具不启停进程、不修改宿主配置、不迁移或恢复用户数据。

```bash
python scripts/offline_upgrade.py dist/seekmemory-gateway.zip --installed /path/to/SeekMemory-Gateway
python scripts/offline_upgrade.py dist/astrbot_plugin_seekmemory.zip --installed /path/to/astrbot_plugin_seekmemory --astrbot-version 4.30.5
```

切换失败时工具会尝试恢复原程序。若进程中断、原程序目录缺失或要回退，请保留隐藏备份目录，保持停机，用下面的命令预览最近的程序备份。确认旧版仍兼容当前数据后，追加 `--confirm-stopped` 执行。插件替换为自己的原路径即可。当前程序或备份内容已变化时会停止，避免覆盖。若旧版不再兼容当前数据，请勿启动，先按发行说明处理数据备份。

```bash
python scripts/offline_upgrade.py --rollback --installed /path/to/SeekMemory-Gateway
```

### 一条命令检查接入

如果网关在线但打不开管理页，运行 `--doctor`。有 `.dashboard.json` 时，自检会核对文件并向本机管理端口发出不带凭据的只读请求。此检查不登录，也不验证浏览器。如果提示文件无效或管理页无响应，先等待启动完成再试。仍失败时请确认原网关所在目录，正常停止该实例，再用原 `--data-dir` 和 `--panel` 启动。不要删除记忆库或复制发现文件。仅运行内核时可以没有管理页发现文件。

自检分别显示当前目录版本与运行中进程报告的版本、运行时门控状态。版本不一致时，核对启动目录和自启服务。门控关闭本身不算失败。若队列已满、宿主曾上报错误，或 DSH 尚未捕获或召回，自检会提示排查方向。累计计数不能确认当前一轮是否成功。

在解压目录或仓库根目录运行 `/bin/sh start-gateway.command --doctor`，Windows 用 `python scripts/start_gateway.py --doctor`。也可从启动菜单选 8。使用自定义目录时附上原来的 `--data-dir`。检查只使用本机网关，不会启动网关、写入测试消息、接入 DSH 或调用模型。

- 先检查 Python、Dashboard 资源、可选 Node.js 和 DSH 链接。首次使用没有 `runtime.json` 时，先用 `--panel` 启动网关，并在另一个终端重试。只有明确要修改 DSH 配置时才使用 `--launch`。
- 网关可达后检查协议、鉴权、账本、积压和平台活动。退出码 0 表示网关基础检查通过，允许暂无活动、缺少可选组件或旧版没有平台统计。退出码 1 表示网关检查或最近业务请求失败。修复后由原宿主重试，再次运行自检。
- 每行只统计本次启动以来按客户端声明归类的请求。捕获计数不证明抽取已提交、平台账号已绑定或仍在线。使用 AstrBot 时，请在 AstrBot 配置 QQ 官方机器人、Telegram 或微信适配器并启用 SeekMemory，在已配置的主人私聊中发送“查看平台状态”。独立 Gateway 不负责登录这些平台，也不会自动汇总独立 AstrBot 进程的活动。

首次使用默认目录时，省略 `--data-dir`。若脚本从变量读取目录，请先检查变量是否为空。空值或全空白会停止启动，不会改用当前目录。无法展开用户主目录时，请使用原数据目录的绝对路径。

`--data-dir` 填写存放 `memory.db` 的目录。例如数据库位于 `data/memory.db` 时，使用 `--data-dir data`。提示 `memory.db` 或 `.gateway.lock` 类型错误时，请先核对原数据目录，勿删除或覆盖已有内容。使用相同目录执行 `--doctor` 可只读复查。

默认浏览器无法打开或一直等待时，保留网关终端。在同一目录另开终端，运行 `/bin/sh start-gateway.command --status` 查看状态，或改用 `--watch` 持续查看。若 Node.js 缺失、低于 22.16 或版本检查失败，这两个命令会改用 Python 只读检查网关，跳过 DSH 适配器诊断。要接入 DSH，请先用 `node --version` 确认版本与执行权限。恢复本机浏览器后，用 `--panel` 重新打开。Windows 请使用 `python scripts/start_gateway.py` 加相同参数。自定义目录请始终附上原来的 `--data-dir`。

升级前，用 `/bin/sh start-gateway.command --version` 核对解压目录版本（Windows 用 `python scripts/start_gateway.py --version`）。网关详情显示当前进程启动时的版本，旧网关可能显示未知。打开新目录的管理页可能复用旧进程。相同版本号的构建请用各自的 ZIP 校验和区分。停机后保留旧包，并备份整个数据目录。回退前核对数据兼容性，不要直接用旧程序打开升级后的记忆库。

## English

Verify the package and open the Dashboard before deciding whether to connect a personal DSH profile. For QQ Official Bot, Telegram or WeChat, install `astrbot_plugin_seekmemory.zip` from the same release in AstrBot. AstrBot handles platform sign-in.

Before extracting, put `seekmemory-gateway.zip` and a trusted builder’s `seekmemory-gateway.zip.sha256` in the same directory. Run the appropriate command there (use `cd dist` first after a local build).

- macOS: `shasum -a 256 -c seekmemory-gateway.zip.sha256`
- Linux: `sha256sum -c seekmemory-gateway.zip.sha256`
- Windows PowerShell: `Get-FileHash .\seekmemory-gateway.zip -Algorithm SHA256`. Compare the Hash value with the first field in the checksum file, ignoring case.

A checksum verifies file integrity only. If the source is unknown, the trusted checksum is missing or verification fails, stop and obtain a fresh copy from a trusted source. After verification, extract the entire bundle and enter `SeekMemory-Gateway`.

Keep this folder in a stable location. Use Python 3.10+ and, for DeepSeek Harness (DSH), Node.js 22.16+. The Dashboard is prebuilt. Git and pnpm are unnecessary. The commands below are for macOS and Linux. On Windows replace `/bin/sh start-gateway.command` with `python scripts/start_gateway.py`.

If the launcher reports incomplete Dashboard assets, verify the ZIP checksum and extract the complete bundle again. Keep your memory directory intact.

### Start and connect

1. On macOS double-click `start-gateway.command` and choose 7, or run `/bin/sh start-gateway.command --panel` from this folder. This preserves host configuration.
2. For single-user DSH integration, start DSH once to create a profile and then quit it. Run `/bin/sh start-gateway.command --launch`. A unique profile is backed up and connected automatically. For multiple profiles, run `/bin/sh start-gateway.command --status` first. Replace PROFILE in `/bin/sh start-gateway.command --launch --connect-dsh PROFILE` with the exact name of a disconnected profile. Restart DSH, send a message and check captures in the top bar. Automatic extraction defaults to off.
3. Keep the terminal open. Press Ctrl+C to stop. Only one process should write to the default data directory `~/.seekmemory/kernel`. For a custom directory always pass the same `--data-dir`.
4. Before moving or deleting this folder, quit DSH and stop the foreground gateway. From the original folder run `/bin/sh start-gateway.command --uninstall PROFILE` to restore the adapter configuration and disable autostart. Memory and backups remain. If the profile changed, review backups before removing anything.

### Start and verify on Windows

Double-click `start-gateway.cmd` in the fully extracted folder. It uses an existing Python 3.10+ installation and runs `--panel` by default, leaving DSH configuration unchanged. If no interpreter is found, install Python and confirm that `python --version` works in the terminal. Leave the gateway running and open another PowerShell window in the same folder.

```powershell
.\start-gateway.cmd --version
.\start-gateway.cmd --doctor --strict
```

On macOS and Linux, run `/bin/sh start-gateway.command --doctor --strict`. Strict mode additionally checks the Dashboard asset index, running version, runtime protocol, gate reporting, platform monitoring and available queue capacity. A disabled gate or an idle gateway can pass. Add `--json` for machine-readable output. Use a trusted copy of the new upgrade tool when crossing versions. Older tools may reject the new Windows entry point.

### Optional automatic extraction

In Dashboard gateway details, generate the automatic extraction snippet with the provider and model IDs configured in DSH. Quit DSH and back up the active profile’s `cordis.patch.yml`. Merge the three fields into the existing `dsh-seekmemory` config, preserving the path and subject. Restart DSH, reset counters, send a test preference and verify it in the memory library. Model fees may apply. Restore the previous file before automatic uninstall.

### Check packages and upgrades offline

Run the following commands with Python 3.10+ from a trusted source checkout or an existing trusted Gateway folder. Keep the original ZIP filename and place its trusted checksum alongside it. Use `SHA256SUMS` for the plugin or `seekmemory-gateway.zip.sha256` for Gateway. Do not run scripts from the candidate ZIP before verification.

```bash
python scripts/check_upgrade.py dist/astrbot_plugin_seekmemory.zip --astrbot-version 4.30.5
python scripts/check_upgrade.py dist/seekmemory-gateway.zip --installed /path/to/SeekMemory-Gateway
```

Substitute the actual paths and AstrBot version. Either package accepts `--installed` pointing to an existing program folder of the same kind. Omit it for first installation. Without `--astrbot-version`, the check only displays the minimum host requirement. It makes no network requests, never extracts or runs ZIP contents, leaves user settings and databases unopened and makes no installation changes.

- Exit 0 means the selected file checks passed. A checksum alone cannot establish provenance. Matching program files cannot guarantee compatibility with existing data.
- Exit 1 indicates an integrity or package failure, mismatched product, unsupported host version or downgrade. Stop and resolve the reported issue first.
- Exit 3 requires manual review. Examples include changed schema files, removed settings, changed setting types or defaults and known missing management APIs. Review migration and rollback notes, stop the host, retain the old package and back up the entire data directory before switching.

### Offline upgrade and rollback

Stop AstrBot or Gateway, DSH and any automatic restart services. Back up the entire data directory and review the release notes. Keep a trusted source checkout or trusted Gateway copy containing the upgrade tool outside the target. Run the commands from that separate folder. Never run code from an unverified download.

1. Place the ZIP and trusted checksum together. Select one preview command below and substitute your paths. For the plugin, supply the actual AstrBot version. Point `--installed` at the installed program root. Keep source checkouts, user settings and databases separate.
2. After confirming shutdown, backup and compatibility, append `--confirm-stopped` to the selected command and run it again. The tool cannot tell whether another host is still writing. Failed checks or changes requiring review block replacement. The tool stages and verifies the new program alongside the original, moves the original into the hidden sibling folder `.<program-folder>.seekmemory-upgrades` and puts the new version at the original path.
3. Restart and verify manually. For Gateway, use `--doctor` to check the running version and connection. For the plugin, verify the owner chat in the dashboard. The tool leaves services, host settings and user data alone.

```bash
python scripts/offline_upgrade.py dist/seekmemory-gateway.zip --installed /path/to/SeekMemory-Gateway
python scripts/offline_upgrade.py dist/astrbot_plugin_seekmemory.zip --installed /path/to/astrbot_plugin_seekmemory --astrbot-version 4.30.5
```

The tool attempts to restore the original program if activation fails. After an interruption, a missing target or a decision to roll back, keep the hidden backup folder intact and services stopped. Preview the latest available backup below. For the plugin, substitute the original plugin folder. Append `--confirm-stopped` only after confirming that the old program can still use your current data. Unexpected changes to either program block the switch. Rollback restores program files only. If the previous version cannot use your data, follow the release’s recovery instructions before restarting.

```bash
python scripts/offline_upgrade.py --rollback --installed /path/to/SeekMemory-Gateway
```

### Check setup with one command

If the gateway is online but its Dashboard does not open, run `--doctor`. When `.dashboard.json` exists, the doctor checks it and sends a read-only request without credentials to the local Dashboard port. It does not sign in or verify the browser. If the file is invalid or the Dashboard does not respond, wait for startup to finish and retry. If the problem persists, verify the original instance and directory, stop that instance normally, then start with the original `--data-dir` and `--panel`. Keep the memory database intact and do not copy discovery files. A kernel-only instance may omit the Dashboard file.

The doctor shows the local build separately from the running process version and runtime gate state. Check the launch folder and autostart service if versions differ. A disabled gate alone is valid. The doctor suggests recovery steps for full queues, historical host errors and missing DSH capture or recall activity. Cumulative counts cannot verify the current turn.

From the extracted directory or checkout, run `/bin/sh start-gateway.command --doctor` or use `python scripts/start_gateway.py --doctor` on Windows. Menu option 8 runs the same check. Keep the original `--data-dir` for custom locations. The check does not start a server, write test messages, connect DSH or call a model.

- Check Python, Dashboard assets, optional Node.js and DSH links. If the first check finds no `runtime.json`, use `--panel` to start the gateway and retry from another terminal. Use `--launch` only when you intend to change DSH configuration.
- The check verifies the running gateway protocol, authentication, ledger, pending messages and platform activity. Exit code 0 permits idle gateways, missing optional tools and older versions without platform counters. Exit code 1 means a gateway check or a platform’s latest business request failed. Fix the issue, retry in the host and run the check again.
- Rows cover requests since startup grouped by client-declared labels. Captures cannot establish successful extraction, account binding or online status. For AstrBot, configure QQ Official Bot, Telegram or WeChat in AstrBot, enable SeekMemory and send `查看平台状态` in the configured owner's private chat. Standalone Gateway does not sign in to those platforms or automatically collect activity from a separate AstrBot process.

Omit `--data-dir` to use the default on first launch. If a script supplies the path, check that the variable is set. Empty or whitespace-only values stop startup without selecting the working directory. If home expansion fails, use the absolute path to the original data directory.

Pass the directory containing `memory.db` to `--data-dir`. For example, use `--data-dir data` for `data/memory.db`. If the launcher reports an unexpected file type for `memory.db` or `.gateway.lock`, check the original directory without deleting or replacing anything. Run `--doctor` with the same directory for a read-only check.

If the default browser fails to open or keeps waiting, leave the gateway terminal open. In another terminal in the same folder, run `/bin/sh start-gateway.command --status` or use `--watch` for live checks. If Node.js is missing, older than 22.16 or fails its version check, both commands use Python for read-only Gateway checks and skip DSH adapter diagnostics. Before connecting DSH, run `node --version` to confirm that a supported version can run. Once the local browser is available, reopen with `--panel`. On Windows, use `python scripts/start_gateway.py` with the same flags. Always include the original `--data-dir` for a custom directory.

Before upgrading, run `/bin/sh start-gateway.command --version` (Windows: `python scripts/start_gateway.py --version`) to check the extracted folder. Gateway details show the version loaded at process startup, which may be unknown for older gateways. Opening the Dashboard from a new folder may reuse the old process. Compare ZIP checksums to distinguish builds sharing a version. After shutdown, keep the old package and back up the entire data directory. Check data compatibility before rollback. Avoid opening upgraded data directly with an older program.
