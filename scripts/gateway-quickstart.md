# SeekMemory Gateway

## 中文

将整个文件夹解压到长期保留的位置。需要 Python 3.10 以上版本，接入 DeepSeek Harness（DSH）还需 Node.js 22.16 以上版本。管理界面已预构建，无需 Git 或 pnpm。以下命令适用于 macOS 和 Linux。Windows 请将 `/bin/sh start-gateway.command` 替换为 `python scripts/start_gateway.py`。

若提示 Dashboard 资源不完整，请核对 ZIP 校验和并重新完整解压。无需清空记忆库。

默认浏览器无法打开或一直等待时，保留网关终端。在同一目录另开终端，运行 `/bin/sh start-gateway.command --status` 查看状态，或改用 `--watch` 持续查看（诊断需要 Node.js 22.16+）。恢复本机浏览器后，用 `--panel` 重新打开。Windows 请使用 `python scripts/start_gateway.py` 加相同参数。自定义目录请始终附上原来的 `--data-dir`。

1. macOS 双击 `start-gateway.command`，选 7 打开管理界面。也可在解压目录运行 `/bin/sh start-gateway.command --panel`。此操作保留宿主配置。
2. 仅供个人使用。需要接入时，先打开一次 DSH 创建配置，随后退出宿主。运行 `/bin/sh start-gateway.command --launch`，只有一个配置时将备份并接入。多个配置时先用 `/bin/sh start-gateway.command --status` 核对名称与接入状态，再在网关详情「如何接入 DSH 配置」中输入目标配置名，复制并运行接入命令。重启宿主并发送消息，查看管理页顶部的捕获计数。自动抽取默认关闭。
3. 前台运行时保留终端，按 Ctrl+C 停止。默认记忆库在 `~/.seekmemory/kernel`，请勿同时用其他进程写入。使用自定义目录时，每次都附上相同的 `--data-dir` 参数。
4. 删除、移动或升级目录前，退出宿主并停止前台网关。在原目录运行 `/bin/sh start-gateway.command --uninstall 配置名`，恢复适配器配置并关闭用户自启。记忆和备份会保留。若提示配置已变化，请先核对备份，勿直接删除目录。

升级前，用 `/bin/sh start-gateway.command --version` 核对解压目录版本（Windows 用 `python scripts/start_gateway.py --version`）。网关详情显示当前进程启动时的版本，旧网关可能显示未知。打开新目录的管理页可能复用旧进程。相同版本号的构建请用各自的 ZIP 校验和区分。停机后保留旧包，并备份整个数据目录。回退前核对数据兼容性，不要直接用旧程序打开升级后的记忆库。

## English

Extract the entire folder to a stable location. Use Python 3.10+ and, for DeepSeek Harness (DSH), Node.js 22.16+. The Dashboard is prebuilt. Git and pnpm are unnecessary. The commands below are for macOS and Linux. On Windows replace `/bin/sh start-gateway.command` with `python scripts/start_gateway.py`.

If the launcher reports incomplete Dashboard assets, verify the ZIP checksum and extract the complete bundle again. Keep your memory directory intact.

If the default browser fails to open or keeps waiting, leave the gateway terminal open. In another terminal in the same folder, run `/bin/sh start-gateway.command --status` or use `--watch` for live checks (Node.js 22.16+ required). Once the local browser is available, reopen with `--panel`. On Windows, use `python scripts/start_gateway.py` with the same flags. Always include the original `--data-dir` for a custom directory.

1. On macOS double-click `start-gateway.command` and choose 7, or run `/bin/sh start-gateway.command --panel` from this folder. This preserves host configuration.
2. For single-user DSH integration, start DSH once to create a profile and then quit it. Run `/bin/sh start-gateway.command --launch`. A unique profile is backed up and connected automatically. For several profiles append `--connect-dsh PROFILE`. Restart DSH, send a message and check captures in the top bar. Automatic extraction defaults to off.
3. Keep the terminal open. Press Ctrl+C to stop. Only one process should write to the default data directory `~/.seekmemory/kernel`. For a custom directory always pass the same `--data-dir`.
4. Before moving, deleting or upgrading this folder, quit DSH and stop the foreground gateway. From the original folder run `/bin/sh start-gateway.command --uninstall PROFILE` to restore the adapter configuration and disable autostart. Memory and backups remain. If the profile changed, review backups before removing anything.

Before upgrading, run `/bin/sh start-gateway.command --version` (Windows: `python scripts/start_gateway.py --version`) to check the extracted folder. Gateway details show the version loaded at process startup, which may be unknown for older gateways. Opening the Dashboard from a new folder may reuse the old process. Compare ZIP checksums to distinguish builds sharing a version. After shutdown, keep the old package and back up the entire data directory. Check data compatibility before rollback. Avoid opening upgraded data directly with an older program.
