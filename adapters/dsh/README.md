# dsh-seekmemory

把 [SeekMemory](https://github.com/NeverENG/SeekMemory) 的记忆内核接到 DeepSeek Harness（DSH）的宿主适配器。

内核留在 Python 侧、以本机 loopback 契约对外；这个包只做协议桥：**捕获 → 召回 → 人格**，内核不可达时整体 fail-open（对话不受影响）。

## 从源码接入个人 DSH

在同一台机器上准备 Python 3.10+ 和 Node.js 22.16+，启动一次 DSH 创建配置后退出宿主。在 SeekMemory 仓库根目录执行以下命令。使用其他配置时将 `desktop` 换成实际名称，例如 `web`。

```bash
python scripts/start_gateway.py --connect-dsh desktop
```

- 工具在 `$DSH_HOME/profiles`（默认 `~/.dsh/profiles`）查找已有配置，将原始清单和已有补丁备份到 `seekmemory-backups`，链接当前源码，并写入发现文件的绝对路径。请保留源码目录。自定义补丁或冲突安装需手动合并。
- 所有会话共用 `loopback:default`，请勿用于多人宿主。工具不配置模型或自动开启抽取。保留网关窗口，重启宿主，发一条消息，再在仓库根目录运行 `node adapters/dsh/scripts/doctor.mjs` 检查连接及活动。
- 以后运行 `python scripts/start_gateway.py` 即可。默认数据目录为 `~/.seekmemory/kernel`。若首次指定 `--data-dir`，之后启动也要使用同一目录。请勿分享含令牌的 `runtime.json`。
- 自动卸载遇到手工修改会停止。需要手动恢复时先退出宿主，核对安装后是否有其他修改。从打印的备份目录恢复 `package.json` 和原有 `cordis.patch.yml`，原先没有补丁时移除工具生成的补丁。仅移除配置下的 `node_modules/dsh-seekmemory` 链接，保留源码和记忆库。

### 用户自启与连接面板

macOS 双击仓库根目录的 `start-gateway.command` 打开菜单。命令行也可以在仓库根目录运行以下操作。首次启用前先停止前台网关。

| 操作 | 命令 |
| --- | --- |
| 自动选择唯一的 DSH 配置并启用自启 | `python scripts/start_gateway.py --connect-dsh --enable-autostart` |
| 只安装并启动网关服务 | `python scripts/start_gateway.py --enable-autostart` |
| 查看自启、已发现的配置、鉴权、队列和本次启动以来的 DSH 活动 | `python scripts/start_gateway.py --status` |
| 构建缺失页面、接入唯一 DSH 并打开 Dashboard | `python scripts/start_gateway.py --launch` |
| 打开 Dashboard 管理界面，保持现有 DSH 配置 | `python scripts/start_gateway.py --panel` |
| 每 3 秒刷新终端面板，按 Ctrl+C 退出查看 | `python scripts/start_gateway.py --watch` |
| 停止服务并关闭自启 | `python scripts/start_gateway.py --disable-autostart` |
| 退出宿主后恢复指定配置，移除链接并关闭网关自启 | `python scripts/start_gateway.py --uninstall desktop` |

从源码运行时，`--launch` 和 `--panel` 会检查 Dashboard 入口资源和源码修改时间。缺少资源或源码较新时需要 Node.js 和 pnpm。启动器在临时目录构建，通过检查后再替换入口，并为已打开的页面保留旧资源。构建失败会在接入 DSH 前停止。如果更新时保留了文件时间，或要清理旧资源，请先关闭管理页面，再运行 `pnpm --dir dashboard build`。只有一个 DSH 配置时，`--launch` 尝试自动接入。没有配置、存在多个配置或自定义补丁冲突时，仍可打开 Dashboard。多个配置可用 `--launch --connect-dsh web` 显式选择。接入后请重启宿主。

菜单 7 和 `--panel` 现在打开具有管理权限的原 Dashboard。顶部的网关状态按钮可展开诊断详情，每 3 秒刷新。点击“重新检查”可立即读取状态。网关在线时，请在宿主发一条消息验证 DSH 接入。最近请求成功只表示该次请求通过，失败次数按本次启动累计，待抽取数量覆盖整个网关。关闭标签页不停止网关。登录票据一次有效，45 秒后过期。刷新、断开或链接失效时，页面会提示如何重新打开。默认目录可选菜单 7，自定义目录请用 `--panel` 并带上原来的 `--data-dir` 参数。无需手填令牌。请勿分享打开链接、`.dashboard.json` 或 `runtime.json`。仅查看终端状态请用 `--status`。

有多个配置时请在 `--connect-dsh` 或 `--uninstall` 后写明名称。已接入源码表示发现插件链接，实际活动以业务请求计数为准。卸载保留数据库和备份，关闭自启会影响共用此服务的其他配置。前台网关需单独按 Ctrl+C 停止。

macOS 使用当前用户的 LaunchAgent，Linux 使用 systemd 用户服务。默认在用户登录后启动，Linux 已启用 linger 时可随用户管理器在开机时启动。工具不会更改 linger。请保持解释器、源码路径和数据目录不变，移动前先关闭自启。服务只运行 Python 网关，DSH 宿主和模型由用户单独启动与配置。

### 自动抽取多久生效

自动抽取默认关闭。启用 `extractEnabled` 并指定宿主的 `llmProvider` 和 `llmModel` 后，适配器启动约 5 秒后首次检查，空闲时每 60 秒检查。成功捕获助手最终回复后，会把较远的空闲检查提前到约 2 秒后。连续回复合并为一次检查，正在执行的任务不会并发，失败退避照常生效。检查时间不包含模型生成和写入耗时。

提前检查可能使多轮对话拆成更多次模型请求，费用取决于宿主模型。需要核对实际写入时，请在管理页查看记忆库。抽取提交成功也可能写入零条。

## 归属（ownership）

本适配器**随本仓库维护**，位于 `adapters/dsh/`，与 `adapters/` 下的 AstrBot 适配器并列，是同一个内核的第二个宿主；不是仓库之外的第三方包。

- 只依赖 `app/ports.py` 的端口语义，不 import 内核内部实现；
- 不改动任何内核 Python 代码，全部 diff 落在 `adapters/dsh/`；
- 若维护者决定迁到独立仓库，这个目录可以整体删除，内核与 AstrBot 路径不受影响。

契约讨论见 issue [#107](https://github.com/NeverENG/SeekMemory/issues/107)；两个适配器的分工见 [`adapters/README.md`](../README.md)。

---

## 当前状态

| 项 | 状态 |
|---|---|
| M3 适配器骨架 | ✅ 完成（mock 内核 + 真机加载） |
| M4 注入打通 | ✅ 2026-10-27 在隔离实例（独立 `DSH_HOME` + headless/web）真机验证：加载、apply、3 个钩子、卸载回收全部走通 |
| M5 抽取归宿主 | ✅ 已实现，**默认关闭**：`extractEnabled: false`，且必须显式配 `llmProvider` / `llmModel` 才会拉活 |
| 契约文档 / conformance 层 | #107 已通过 #113 合入，见中英文模块文档及 `--layer conformance` |
| 运行时协议桥 | 已实现客户端、模拟服务，以及对真实 `scripts/serve.py` 的 AgentRuntime／记忆链路集成测试 |

说明：M4 的"真机"指真实 DSH 宿主进程；`test/loopback-contract.mjs` 启动正式 `scripts/serve.py`，验证 RuntimeBridge 接入真实 Python AgentRuntime 与 Source 保存，不再依赖独立的测试专用 HTTP 服务。

---

## 目录

```
src/index.js          入口：name / inject / apply（绝不抛）
src/safe-mode.js      启动跳闸：boot.json（启动阶段）+ crash.json（运行期未捕获异常）
src/host-dsh.js       唯一的 DSH 特定文件：4 个扩展点都在这里（G12）
src/kernel-client.js  记忆及运行时契约客户端，复用本机认证连接与固定降级原因
src/runtime-bridge.js 运行时 JSON 映射、能力识别与卸载取消，不含策略或模型循环
src/extract-bridge.js M5 拉取式抽取：/extract/plan → 宿主 LLM → /extract/commit
src/config.js         默认值与归一化（刻意不依赖 schemastery）
src/message.js        createUserMessage 动态导入 + 手工兜底

mock/kernel.mjs       M0 mock 内核：契约的可执行样例，含故障注入开关
scripts/check-manifest.mjs   G13/G4 静态检查（无值导入、无 nullable、闸门写法）
scripts/build-check.mjs      打包白名单自检（files / 入口 / dsh.bundle.patch）
scripts/doctor.mjs           只读检查本机 Gateway 与 DSH 活动
scripts/postinstall-check.mjs 跨平台安装后自检（node 版；.cmd 是 Windows 包装）
scripts/smoke-contract.mjs   契约冒烟（11 项）
scripts/check-kernel-contract.mjs  内核端点契约符合性（15 项，对任意 serve.py 都能跑）
scripts/local-e2e.mjs        本地端到端：真宿主 + 任意内核，一条命令出结论（需手动跑）
test/client-failopen.mjs     fail-open 八种降级（11 项）
test/hooks-fake-host.mjs     假宿主验 apply/注入/卸载（19 项）
test/persona-isolation.mjs   双主体画像隔离：A 的画像不得出现在 B 的上下文（6 项）
test/safe-mode.mjs           跳闸/强杀豁免/自愈/开关键（42 项）
test/extract-bridge.mjs      抽取桥（18 项：block-end 权威 / 中止 / 抛错 / 无 llm 服务）
test/postinstall-check.mjs   自检脚本用例（dump 判定 + 子进程路径）
test/install-profile.mjs     安装器 junction 四场景（全新 / 重复 / 换目录 / 实体目录）
test/package-distribution.mjs  从 npm tarball 安装并验证包内工具与许可
```

## 一条命令检查连接

进入仓库的 `adapters/dsh` 或已安装的 `node_modules/dsh-seekmemory` 目录，运行以下命令。

```bash
npm run doctor
```

诊断默认读取用户主目录下的 `.seekmemory/kernel/runtime.json`。这与下方安装示例一致，不会替插件修改 `runtimePath`。自定义目录时，请指定与实际插件一致的文件或目录。

```bash
# macOS / Linux
node scripts/doctor.mjs --runtime "$HOME/.seekmemory/kernel/runtime.json"
```

```powershell
# Windows PowerShell
node scripts/doctor.mjs --data-dir "$HOME\.seekmemory\kernel"
```

命令只读取本机的 `/healthz`、`/status` 和 `/platforms`。输出包含连接与鉴权结果、内核待抽取量、队列、最近一次 DSH 业务请求的 UTC 时间及状态，以及本次 Gateway 启动后的捕获、召回、交付、抽取提交和错误次数。统计重启后重置。最近一次请求成功不能证明 DSH 仍在线，召回请求次数也不代表命中次数。旧 Gateway 缺少平台接口时仍报告基础检查结果。

- 暂无活动时，先在 DSH 发送一条消息，再检查。仍为空时请检查插件是否加载，及其 `runtimePath` 是否指向同一个实例。
- 鉴权失败时请核对 Gateway 重新生成的 `runtime.json`。遇到 HTTP 403 请核对 `subjectKey` 与 `owner_umo`。不要公开文件或令牌。
- 待抽取量持续增长时，请检查是否已配置宿主抽取。默认不开启模型抽取。
- 退出码 0 表示检查通过或旧版兼容降级，1 表示需排查，2 表示参数有误。

适配器固定连接 `127.0.0.1`，不跟随重定向，不经宿主的全局 HTTP 代理。所有请求携带 `X-SeekMemory-Platform: dsh` 作为平台统计标签，仍需原有认证。诊断不显示令牌、会话标识或消息内容，不发送测试消息，也不计入业务请求。

## 开发验证（仅仓库检出）

```bash
# 1. 静态检查（G13/G4）
node scripts/check-manifest.mjs

# 2. 单元测试（不需要内核）
node test/client-failopen.mjs
node test/hooks-fake-host.mjs
node test/persona-isolation.mjs
node test/safe-mode.mjs
node test/extract-bridge.mjs
node test/postinstall-check.mjs
node test/install-profile.mjs
node test/loopback-contract.mjs

# 3. 打包白名单自检
node scripts/build-check.mjs

# 4. 契约冒烟：先起 mock，再打
node mock/kernel.mjs --data-dir .tmp/mock          # 另开一个终端
node scripts/smoke-contract.mjs --runtime .tmp/mock/runtime.json
node scripts/check-kernel-contract.mjs --runtime .tmp/mock/runtime.json
```

`npm run lint` = 第 1 步；`npm run test` = 第 2 步；`npm run build` = 第 3 步；第 4 步的两个脚本分别对应 `npm run smoke` 与 `npm run contract:kernel`。

`check-kernel-contract.mjs` 验的是**内核是否符合契约**（/healthz、/capture、/recall、/persona、/status、/extract/plan、/extract/commit 七端点 + 错 token 401 + 未知路径 404），所以对端可以是 mock，也可以是真正的 `scripts/serve.py`。真内核的 `/extract/plan` 已返回可执行的 ChatRequest，`/extract/commit` 可写回已派发的任务；契约检查会验证真实提交。但没有执行模型抽取的冒烟脚本仍标记召回场景 `INCOMPLETE`、退出码 2，**不代表完整端到端通过**；只有抽取后的召回正向对照与隐私/预算断言实际通过才会显示 `ALL PASS`。服务实现位于 `adapters/loopback/`，`scripts/serve.py` 是兼容启动命令。

`local-e2e.mjs` 更进一步：它起一个**隔离的 DSH 宿主**（`--home` 拒绝指向 `~/.dsh`），把 `runtimePath` 写进 profile 的 patch 层（原文件备份为 `cordis.patch.yml.bak-local-e2e`），跑一轮 agent loop 后读插件日志，断言 apply / 已连接 / 无 not_configured / 钩子注册与回收，再顺带跑上面两个契约脚本，最后出「通 / 不通」的结论。

```bash
node scripts/local-e2e.mjs --home <隔离 DSH_HOME> --runtime <runtime.json> --dsh-exe "<DSH 可执行体>"
```

它**只能手动运行**，不进 CI——需要真实 Electron 宿主；进 CI 的兜底仍是 `check-kernel-contract.mjs` 与 `smoke-contract.mjs`。
CI 由仓库的 `.github/workflows/node-adapter.yml` 承担：单个 `node-adapter` job，按顺序跑语法与 manifest 检查、全部测试套件、`npm pack --dry-run` 与 mock 内核冒烟。

mock 的故障注入开关（验 fail-open 用）：

| 环境变量 | 效果 |
|---|---|
| `MOCK_DELAY_MS=5000` | `/recall` 变慢 → 触发 timeout |
| `MOCK_FAIL=500` | `/recall` 直接 500 |
| `MOCK_EMPTY=1` | `/recall` 返回空块 |
| `MOCK_BAD_CONTRACT=9` | `/healthz` 报别的契约版本 → contract_mismatch |
| `MOCK_PLAN=1` | `/extract/plan` 给一个假任务而不是 204 |

## 安装到某个 DSH profile

npm 包只包含 DSH 适配器，不包含 Python 内核或 DSH 宿主。先单独启动仓库中的内核（Python 3.10+），并在 DSH 插件配置中指定它生成的 `runtime.json`（`runtimePath`，或通过 `dataDir` 推导）：

```bash
python scripts/serve.py --data-dir "$HOME/.seekmemory/kernel"
```

在仓库根目录运行上述命令；内核未启动或配置路径错误时，适配器会 fail-open，但不会提供记忆功能。`runtime.json` 含本机服务令牌，不应公开。安装 npm 包时请选独立的暂存目录，不要在 DSH profile 里运行 `npm install`：

```bash
STAGING="$HOME/.seekmemory/dsh-package"
mkdir -p "$STAGING"

# 发布到 npm 后
npm install --prefix "$STAGING" dsh-seekmemory@0.0.1

# 发布前从仓库的 adapters/dsh 目录验证打出的包，可代替上一条
npm pack --pack-destination "$STAGING"
npm install --prefix "$STAGING" "$STAGING/dsh-seekmemory-0.0.1.tgz"
```

以上为 POSIX shell 示例；Windows 请替换为本机绝对路径。确认 DSH 已建立目标 profile，并让 `DSH_HOME` 指向该宿主的数据目录。进入 `$STAGING/node_modules/dsh-seekmemory` 后运行包内工具；必须显式给出包目录（不内置默认路径）：

```bash
cd "$STAGING/node_modules/dsh-seekmemory"
node tools/install-profile.mjs --profile web --plugin "$PWD"
```

它做三件事：`dependencies` 加 `link:`、`dsh.profile.bundles` 加条目、`node_modules` 建 junction；改之前把 `package.json` 备份到系统临时目录，并生成 `rollback-<profile>.cmd`。

在目标 profile 的 `cordis.patch.yml` 中合并插件配置（保留已有内容，路径改为内核实际生成的文件）：

```yaml
- id: dsh-seekmemory
  config:
    runtimePath: '/absolute/path/to/runtime.json'
    subjectMode: fixed
    subjectKey: 'loopback:default'
```

这里的 `subjectKey` 要与内核 `owner_umo` 一致；示例是默认值。重启 DSH 后再检查实际宿主是否组装了插件：

- 备份与回滚脚本默认落在系统临时目录，可用 `--backup-dir` / `--rollback-dir` 指定；
- ⚠️ 不要对目标 profile 跑 `pnpm install`——会把 junction 冲掉，重跑本工具即可；
- 装完自检（跨平台，推荐）：

  ```bash
  node scripts/postinstall-check.mjs --dsh-exe "/path/to/DeepSeek Harness" --profile <profile> --home <isolated-dsh-home>
  # 只校验已有的 dump（不需要 DSH 安装）：
  node scripts/postinstall-check.mjs --dump <dump.yml>
  ```

  已有 dump 文件时也可以运行 `npm run check:installed -- --dump <dump.yml>`；这个 npm 命令在各平台均使用 Node 自检脚本。

  Windows 上也可以用包装脚本：先 `set DSH_EXE_OVERRIDE=C:\path\to\DeepSeek Harness.exe`，再跑 `scripts\postinstall-check.cmd <profile> <home>`（两者行为一致，`--dump` 分支已由 `test/postinstall-check.mjs` 覆盖）。

## 启动跳闸与恢复（崩了也能起来）

两个独立状态文件，都在 `stateDir`（默认与日志同目录）：

| 文件 | 什么时候写 | 什么时候清 | 作用 |
|---|---|---|---|
| `boot.json` | apply 开始写 `pending:true`；**apply 走完立刻**写 `pending:false` | 每次启动覆盖 | 只覆盖**启动阶段**（几十毫秒） |
| `crash.json` | 运行期出现未捕获异常时同步写（含 message / stack / pid / 时间） | 跳闸判定后删除 | 运行期崩溃信号，不依赖退出码、不依赖 exit 事件 |

判定要点（完整逻辑见 `src/safe-mode.js`）：

- **强杀不跳闸**：任务管理器结束、关窗口、断电都不留 `pending`（apply 早就清了），不会误判。
- **单次遗留不跳闸**：只有"启动阶段连续 3 次没走完"才判崩溃；首次安装就没走完则立即跳闸。
- **运行期崩过一次就跳闸**：下次启动进安全模式，一个钩子都不注册，宿主照常可用。
- **安全模式可自愈**：连续 3 次启动后自动重试一次（`safeModeAutoRetry`，0 = 关闭）。

恢复：

```powershell
# 立即解除（下次启动生效）
$env:SEEKMEMORY_FORCE = '1'

# 或者直接删状态文件
Remove-Item "$env:DSH_HOME\seekmemory-logs\boot.json","$env:DSH_HOME\seekmemory-logs\crash.json" -Force

# 彻底禁用（一个钩子都不注册）
$env:SEEKMEMORY_DISABLE = '1'
```

## 配置

| 键 | 默认 | 说明 |
|---|---|---|
| `enabled` | `true` | 总开关，关掉不注册任何钩子 |
| `runtimePath` / `dataDir` | 空 | `runtime.json` 路径；`dataDir` 用来推导它 |
| `hostContract` | `1` | 期望契约版本，不符即拒绝注入并报 `contract_mismatch` |
| `recallTimeoutMs` | `800` | 召回预算，超时当本轮没记忆 |
| `captureTimeoutMs` | `300` | 捕获预算，失败只记日志 |
| `budgetChars` | `600` | 每轮注入字符上限 |
| `k` | `8` | 每轮最多几条 |
| `subjectKey` / `subjectMode` | 空 / `auto` | 主体键；`auto` 取会话元数据，取不到退固定键并**告警一次** |

| `injectRecall` / `injectPersona` | `true` | 可只捕获不注入（与别的记忆插件共存的过渡期用） |
| `extractEnabled` | `false` | 抽取循环开关；开之前必须先配下面两项 |
| `llmProvider` / `llmModel` | 空 | 抽取用的宿主侧模型；留空则跳过并记原因，**绝不猜宿主默认模型** |
| `safeModeAfterFailures` | `1` | 启动阶段连续几次没走完就跳闸（1–10） |
| `safeModeAutoRetry` | `3` | 安全模式里连续几次启动后自动重试一次（0 = 永不） |

若多个平台同时连接同一个 `scripts/serve.py` 数据目录，请把每个宿主的主体键配置为内核 `owner_umo`（默认 `loopback:default`）；DSH 建议 `subjectMode=fixed` 并显式设置相同的 `subjectKey`。不同主体键会被真内核以 403 拒绝（不可仅依赖 DSH `auto` 推断）。当前共享的是**一个主体的记忆与 Persona**，不是不同用户共用一个库；历史混存库须先审计/拆分。真内核契约检查可加 `--subject <owner_umo>`。

## 已知偏离与待办（诚实清单）

1. **用 ESM JS，不是 TypeScript。** 文件边界已按 G12 隔离，工具链就绪后可按文件逐个迁 TS，不影响结构。
2. **值导入了宿主符号 `createUserMessage`——但走的是动态 `import()`。** 静态值导入是 G13 明令禁止的（符号被删会让整棵插件树崩），所以改成在 `apply()` 内 `await import()`，失败就走手工兜底形状并打日志。兜底路径已在 `test/hooks-fake-host.mjs` 覆盖，尚未在真实宿主上命中过。
3. **没有导出 schemastery 的 `Config`。** 同上：静态依赖宿主包有加载期风险，先手工校验。
4. **主体键的 `auto` 模式没有真实样本。** 代码会依次试 `session.subjectKey / umo / ownerUmo / meta.*`，全都没有就退 `local:single:default` 并告警——真实 DSH 会话里到底有没有这些字段，**必须实测**。真机结论（无稳定主体键 → 退固定键）已写进 issue #107 的评论。
5. **插件不 spawn Python。** 内核由用户或 MCP 拉起，适配器只连 loopback；因此"内核没起"是常态，按 fail-open 处理。
6. **模块导入期失败不跳闸（设计取舍）。** 如果 `src/*.js` 本身导入失败（文件缺失、语法错），`apply` 根本不会执行，写不下任何标记——宿主只会打一条 `warning: 1 entry did not activate` 然后正常启动，插件静默缺席。这类失败本质是"代码坏了"，安全模式也没有修复对象，因此不做运行时兜底。**发布前必须跑真机 import 冒烟**：

   ```bash
   node --input-type=module -e "import('file:///<path-to-this-package>/src/index.js').then(()=>console.log('ok'))"
   ```

   再加一次 `--dump-config` 确认 bundle 真被纳入。
7. **CI 覆盖 Node 侧与真实 Python loopback 联调。** 仓库的 `.github/workflows/node-adapter.yml` 在检测到 `adapters/dsh/` 时跑完整检查（语法与 manifest、全部测试套件、打包白名单、mock contract 与真实 Python `AgentRuntime` 的 loopback 测试）；Python 侧主 CI 不受影响。

## 许可

MIT。内核侧遵循上游的 MIT / Apache-2.0 双许可。

平台适配器接入契约见 [`PLATFORM-CONTRACT.md`](PLATFORM-CONTRACT.md)：平台插件实现 `PlatformAdapter`，通过 `host-bridge` 调用 Runtime；HostBridge 不注册全局 hook。
