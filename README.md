# SeekMemory

**以 AgentRuntime 为中心的长期运行 Agent 基础设施。**

> AgentRuntime 协调输入、任务准入、中断与动作；Memory Kernel 为持续互动提供有证据的上下文。

<div align="center">
  <a href="https://github.com/NeverENG/SeekMemory/releases/latest">
    <img src="https://img.shields.io/github/v/release/NeverENG/SeekMemory?label=version" alt="Latest release">
  </a>
  <img src="https://img.shields.io/badge/Python-3.10%2B-blue">
  <img src="https://img.shields.io/badge/license-MIT%20or%20Apache--2.0-lightgrey">
</div>

<p align="center">
  <a href="docs/zh/architecture/modules/runtime.md">Runtime 契约</a> /
  <a href="docs/zh/architecture/overview.md">架构总览</a> /
  <a href="docs/zh/index.md">文档</a> /
  <a href="docs/en/index.md">English</a>
  <br>
  <a href="#quick-start">快速开始</a> /
  <a href="#verification">验证</a> /
  <a href="https://github.com/NeverENG/SeekMemory/issues">Issues</a>
</p>

<p align="center">
  <img src="docs/assets/readme-future-vision-v2.png" alt="SeekMemory 多平台未来愿景" width="100%">
</p>

<p align="center">
  <sub>多平台入口不是多套上下文，而是同一颗记忆大脑的不同入口。</sub>
</p>

---

## 工程定位

SeekMemory 不只是记忆检索器。它把宿主事件映射为运行时输入，由 AgentRuntime 协调会话状态、回复时机、任务准入和动作；记忆、模型与平台发送通过独立能力端口接入。目标是让对话、主动任务和未来的 Dream / 浏览工作负载遵守同一套生命周期规则，而不是各自处理抢占、重试和副作用。

- **统一输入与决策边界**：Adapter 提供 `RuntimeInput`；Runtime 按会话状态和策略决定观察、回复或等待。
- **运行生命周期**：同 lane 的旧回复可在未发送前失效；前台任务的让位请求与实际安全点分开处理。
- **可组合调度**：AgentRuntime 持有进程内前台准入器，纯策略选择优先级；后台 Worker 可显式接入。
- **受控动作**：Runtime 发起的动作经 `ActionExecutor` 和 `ActionPort`，已开始的外部调用依真实结果处理。
- **持续上下文**：Memory Kernel 提供带 Source 证据的 Artifact、披露后的有界召回与人格版本链。

**当前边界**：进程内前台调度和 Worker 接入已实现，但 Worker 默认不接入；生产宿主的普通回复、Dream 和浏览任务尚未共用这一前台。这里的“统一调度”是演进方向，不是已覆盖所有宿主工作负载的承诺。

## 系统边界

```text
Platform / Host
  -> PlatformAdapter
       toRuntimeInput(session, event)
       executeAction(ActionRequest)
  -> HostBridge
       acceptUser / context / records
  -> RuntimeInput
  -> AgentRuntime
       SessionState
       AttentionPolicy
       RunControl / RunPolicy (同 lane 的 run 有效性)
       ForegroundScheduler / SchedulingPolicy (前台准入)
       Worker / Scheduler (到期任务与派发)
       ActionExecutor
  -> MemoryContextPort / ModelGateway / ActionPort
  -> Platform / Host
```

| 层 | 职责 | 不负责 |
|---|---|---|
| `adapters/*` | 平台事件转换、宿主能力注入 | attention、proactive、memory 策略 |
| `AgentRuntime` | session 状态、run 有效性、前台准入与 Runtime 发起的动作 | 宿主模型循环、平台 SDK、SQLite |
| `Memory Kernel` | Source / Artifact / 版本 / 召回 / 披露 | 平台发送、模型对话循环 |
| `ActionExecutor` | attempt -> terminal、动作审计 | 平台 API 实现 |
| `ActionPort` | 平台发送、回复、转发等能力 | 记忆与决策 |

`session_id` 是运行 lane，`speaker_id` 是事件参与者，`subject_key` 是跨 session 的共享记忆主体。三者不能混用。

---

## AgentRuntime：类操作系统的调度语义

<img src="docs/assets/v3-runtime-interruption-premium.png" alt="AgentRuntime V3 平台与运行时概念图" width="100%">

*V3 早期概念图，含尚未接入的宿主中断流程；具体状态迁移和已实现范围以下文为准。*

“类操作系统”指**由一个所有者决定谁可以推进工作，以及何时安全地交还执行权**，不表示能抢占任意 Python 协程、宿主模型调用或平台 API。Runtime 不保存模型调用栈，也不替 Dream、浏览或对话实现各自的业务算法。

| 概念 | 在这里的含义 |
|---|---|
| Agent 工作负载 | 长期存在的对话、后台或未来的 Dream / 浏览执行者；各自负责业务逻辑 |
| Task | 一次可登记的工作；Runtime 持有任务身份、优先级和准入状态，工作负载负责自己的进度 |
| Lane | 同一宿主会话内回复失效的范围，不等于跨会话共享的记忆主体 `subject_key` |
| 前台准入 | 一次只授予一个参与者推进前台决策的权利；外部 I/O 不会因此自动暂停或取消 |

### 请求中断，不等于已经中断

```text
READY --取得前台--> RUNNING
RUNNING --更高优先级任务就绪--> YIELD_REQUESTED（旧任务仍占前台）
YIELD_REQUESTED --工作负载确认安全点并交还前台--> SUSPENDED
SUSPENDED --核验进度与外部状态后恢复--> READY
RUNNING / YIELD_REQUESTED --真实工作结束--> 释放前台
```

`YIELD` 是协作让位请求，只有工作负载到达安全点、处理必要进度后才算交还前台。等待模型或平台回执本身不是安全点；已经开始的外部动作不能因收到中断就标为取消或盲目重发。

这与同会话的回复失效是**两条不同的轴**：`SUPERSEDE` 只阻止同 lane 尚未开始的旧回复动作，不证明旧任务已挂起；`WAIT` 表示此刻不回复，新输入仍可触发重评估；`STOP` 才表示结束任务，不能拿它替代临时让位。跨 lane、跨宿主的共享记忆不会自动造成互相取消。

### 为什么需要这些区分

- **新消息不被旧计划覆盖**：同 lane 输入更新后，旧的未发送回复可以失效，避免晚到的输出冒充最新回答。
- **高优先级工作有机会推进**：交互任务可以请求后台让位；同级按先后准入，连续交互也会给等待的后台任务机会。请求不会强行撤销在途调用。
- **副作用可核对**：发送或工具动作一旦开始，必须根据真实回执判断结果；结果未知就保留未知，避免重复发送或伪造撤回。
- **恢复有明确边界**：后台工作负载只保存必要进度并在恢复前核验环境，不序列化模型思维过程或调用栈。

### 当前落地与下一步

| 能力 | 状态 |
|---|---|
| 会话注意力、到期派发与运行时动作 | 已有 Runtime 路径；普通宿主模型 / 工具循环仍由宿主管理 |
| 同 lane 的 RunControl / RunPolicy | 进程内可选接入；不代表宿主调用已经被强制中止 |
| 交互 / 后台前台准入与协作让位 | AgentRuntime 已提供进程内接口；让位需工作负载显式确认安全点 |
| 延迟与主动 Worker 参与前台 | 支持显式接入，但生产组装未启用；同时启用 `RunControl` 时仅能在模型完成、发送开始前协作让位，不支持在途 I/O 抢占；否则整次派发持有前台 |
| 普通宿主回复、Dream、浏览共用调度及 I/O 安全让位 | 尚未接入，不承诺跨重启恢复或外部动作恰好一次 |

具体契约与测试边界见 [Runtime 模块](docs/zh/architecture/modules/runtime.md)、[运行控制 #154](https://github.com/NeverENG/SeekMemory/issues/154) 和 [协作调度 #186](https://github.com/NeverENG/SeekMemory/issues/186)。

---

## 记忆内核：Source → Artifact → Recall

<img src="docs/assets/v3-memory-algorithm-premium.png" width="100%">

*Source 是不可变证据，Artifact 是可修订解释；召回由强度、相关性、证据闸门、披露和预算共同决定。*

### 写入

```text
Source
  -> Perceive / Extract
  -> Artifact
  -> DB.commit（版本、证据、账本同一事务）
  -> Cache（派生读模型）
```

- Source 只追加，不覆盖；
- Artifact 每次修订保留稳定 ID 和 revision；
- `subject_id`、`said_by`、`lineage.sources` 分别表示“关于谁”、“由谁产生”、“由哪些证据支持”；
- 写入失败保留待处理行，不把不完整输入静默标记为成功。

### 读取

```text
Scope / Visible Pool
  -> Graph activation + BM25
  -> Recall score
  -> Evidence Gate
  -> Disclosure
  -> ContextBudget
  -> Prompt
```

召回不是单纯的 top-k：相关性证据决定“能不能进来”，强度、新鲜度、最近使用和 activation 参与排序，主体、scope 和敏感度决定“能说多少”，最终由 ContextBudget 截断为有界上下文。

### 算法因子

| 因子 | 当前实现 |
|---|---|
| 留存率 | `R(t) = exp(-t / S)` |
| 稳定度 | `S = 30 × salience × (1 + 0.5×hits) × shape × emotion` |
| shape | `point 1.0 · span 1.2 · pattern 3.0 · rule 999` |
| 强化 | `recall +0.1 · spoken +0.3 · confirmed +0.2` |
| 命中冷却 | 30 分钟 |
| 排序分 | `3.0×literal + 2.0×tag + 1.5×emotion + 1.0×weight + 0.5×freshness + 1.5×activation − 2.0×recent` |
| 新鲜度 | `exp(-age_days / 14)` |
| 探索 | `0.1`，按输入文本稳定采样 |
| 证据闸门 | `max(0.5, top_evidence × 0.3)` |
| 披露 | `context_affinity × subject_fit × scope_prior × (1−sensitivity) × topic` |

---

## Dream 与人格链

<img src="docs/assets/v3-dream-persona-architecture-premium.png" width="100%">

*Dream 在离线周期中分类、强化、合并、遗忘和修订，再把稳定行为沉淀进同一人格链。*

```text
DreamCycle (03:30, idempotent, resumable)
  -> Flush / Extract (triage)
  -> Memory Classification (Fact / Scene / Impression / Persona)
  -> Strength / Merge / Forget / Revise
  -> Self Impression (≥3 independent evidence, confidence ≥ 0.9)
  -> Persona Evolution (Top 3 behaviors + seed evolution)
  -> Active Persona / revision chain
  -> Dream ledger
```

Dream 有明确预算：`batches ≤ 12`、`calls ≤ 12`、`tokens ≤ 60k`。中途失败保留待处理行，下一次从断点继续；同一天重跑幂等。

人格链不是固定 prompt，而是一条带证据的版本链：

```text
Seed Persona
  -> Self Impression
  -> Behavior candidates
  -> Dream evolution
  -> Active Persona
  -> History / rollback
```

---

## 平台接入契约

平台插件只做两件事：把平台事件映射成 `RuntimeInput`，把 `ActionRequest` 执行成平台 API。

```js
createPlatformAdapter({
  platform: 'qq',
  capabilities: { private: true, mention: true, replyTo: true },
  toRuntimeInput(session, event) { ... },
  executeAction(request) { ... },
})

const bridge = createHostBridge({ kernel, adapter, logger })
```

`DshSession` / `DshEvent` 由 DSH 或平台插件拥有，SeekMemory 不冻结其内部形状。

| 宿主 | 接入方式 | 状态 |
|---|---|---|
| AstrBot | `adapters/astrbot` | 生产线可验证 |
| DSH | `dsh-seekmemory/platform-contract` + `host-bridge` | 基础契约已落地，平台插件并行开发中 |
| 其他平台 | PlatformAdapter | 需要 thin adapter |

契约细节见 [`adapters/dsh/PLATFORM-CONTRACT.md`](adapters/dsh/PLATFORM-CONTRACT.md) 和 [Issue #150](https://github.com/NeverENG/SeekMemory/issues/150)。

---

## 仓库结构

```text
app/runtime/          AgentRuntime、策略、ActionExecutor、Worker
app/runtime/contracts RuntimeInput / RunDecision / ActionRequest / ports
core/                 Source / Artifact / version / disclosure / strength
perceive/             DialogueTurn、抽取、重要性
recall/               图激活、BM25、gate、assembly
maintain/             decay / merge / self impression / persona
app/dream.py          DreamCycle 编排
services/             维护、抽取、召回等用例
store/                SQLite、版本仓储、缓存
adapters/astrbot/     AstrBot 宿主适配
adapters/dsh/         DSH host bridge + platform contract
dashboard/            管理界面
webui/                宿主无关 API / journal / trace
```

实现边界：core 不依赖宿主或存储；SQL 只在 store；AstrBot/DSH 类型留在 adapters；服务层组合业务模块。

---

## Quick Start

### 先在本机试一次

有源码和 Python 3.10+ 即可，不需要 AstrBot、模型密钥或额外依赖。macOS 可双击仓库根目录的 `try-memory.command` 直接进入交互模式。也可以在仓库根目录运行以下命令。

```bash
python scripts/try_memory.py
python scripts/try_memory.py --interactive
```

第一条命令演示写入、重新打开记忆库、召回和未命中。第二条从空库开始，逐行输入以下内容即可自己试。

```text
记住 我周六去西湖骑车
重开
问 周六去哪里骑车？
退出
```

这里由你直接指定要保存的事实，看到的是实际召回片段。程序不生成聊天回复，不读取已有记忆库，正常退出后清理临时库。请用虚构内容体验。

### 启动持久网关并接入 DeepSeek Harness

从 [GitHub Releases](https://github.com/NeverENG/SeekMemory/releases) 选择版本。AstrBot 用户下载 `astrbot_plugin_seekmemory.zip`，个人 DSH 用户选择附有 `seekmemory-gateway.zip` 和同名 `.zip.sha256` 的版本。独立网关可从干净的 Git 检出[本地构建并校验](docs/zh/guides/webui.md#本地构建独立网关包)，也可向可信构建方取得 ZIP 和配套校验文件。使用源码时直接在仓库根目录启动。使用预构建包时，先按指南校验再解压，进入 `SeekMemory-Gateway` 目录，无需安装 Git 或 pnpm。参见[网关启动与恢复说明](scripts/gateway-quickstart.md)。

先打开管理页检查本地网关。macOS 双击 `start-gateway.command` 后选 7，或在 macOS 和 Linux 上运行 `/bin/sh start-gateway.command --panel`。保留终端，另开窗口运行 `/bin/sh start-gateway.command --doctor --strict` 验收。首次接入个人 DSH 前，先打开一次宿主创建配置，然后退出宿主。

Windows 用户可双击新版程序包的 `start-gateway.cmd`，默认打开管理界面，不修改 DSH 接入。若要自动接入 DSH，再显式使用下方的 `--launch`。

```bash
# macOS / Linux
/bin/sh start-gateway.command --launch

# Windows
python scripts/start_gateway.py --launch
```

启动器会在缺少页面时用 pnpm 构建 Dashboard，备份并接入唯一的 DSH 配置，启动网关并在本机浏览器自动登录管理界面。需要 Python 3.10+，DSH 接入需要 Node.js 22.16+。多个配置请先用 `--status` 核对名称，再用 `--launch --connect-dsh desktop` 接入，将 desktop 换成实际的未接入配置名，无配置也可以使用 Dashboard。重新打开宿主后，在 Dashboard 顶部点“网关在线”查看实际活动。

选 8 运行只读自检，或在项目目录执行 `python scripts/start_gateway.py --doctor`，检查安装、鉴权和平台请求活动。选 0 仅启动网关，选 7 打开管理界面且不修改 DSH。前台运行时保留窗口，按 Ctrl+C 停止。选 1 查看终端状态，选 6 恢复配置并关闭自启。记忆保存在 `~/.seekmemory/kernel/memory.db`。同一配置的会话共用一个主体，仅供单用户使用。详见 [DSH 接入与恢复](adapters/dsh/README.md)。


### 安装 AstrBot 插件

在 [版本列表](https://github.com/NeverENG/SeekMemory/releases) 选择版本，下载 `astrbot_plugin_seekmemory.zip`，通过 AstrBot 的 ZIP 安装入口导入。日常使用可选标注 Latest 的稳定版。要体验下方的主人绑定和收发验收，请确认该版本说明包含这些功能，预发布版标有 Pre-release。插件独立使用时无需启动 Gateway。

源码安装：

```bash
git clone https://github.com/NeverENG/SeekMemory.git \
  AstrBot/data/plugins/astrbot_plugin_seekmemory
```

默认仅向主人开放。在 AstrBot 中接好 QQ 官方机器人、Telegram 或微信后，首次使用按以下步骤绑定。

1. 用本人账号私聊机器人发送 **绑定主人** 或 `/sm_bind`。首次发送 **记忆帮助** 也会提示绑定。
2. 管理员在 SeekMemory 管理页打开 **系统 → 运行与任务**，5 分钟内输入本人私聊收到的 8 位绑定码并确认。请勿使用他人转发的码。重启插件后需重新领码。
3. 保存后，在同一私聊发送 **收发验收** 或 `/sm_check`。在 5 分钟内按回执回复“确认收到”加空格和 6 位数字。这个回执码只在私聊中使用，与管理页的 8 位绑定码分开。
4. 回到 **系统 → 运行与任务**，刷新验收。向导检查引擎、账本、日志和主人会话的模型配置。模型配置检查不会产生模型调用。确认收到后，可发送 **陪伴状态** 或 **记忆帮助** 查看可用能力。

已有主人不会被覆盖。旧版或不支持绑定的宿主仍可手动将插件的 `owner_umo` 设为本人私聊标识，例如 `napcat:FriendMessage:100000000`，替换为实际的平台实例和用户编号，保存并重载。需要提醒时再开启运行时与主动发言开关。微信公众号仅支持被动回复。详见[平台与命令表](docs/zh/architecture/modules/adapters.md#qq-官方机器人telegram-与微信私聊)。

绑定后，在主人私聊发送 **记忆体检** 或 `/sm_quality`，查看疑似重复、冲突和证据不足的事实。在管理页打开 **系统 → 记忆库 → 记忆体检**，点击 **核对来源** 查看可定位的版本。检查只读。要处理同组记忆，先核实原话，再选择保留项，复制预览指令到主人私聊，逐条核实后确认。发送 **治理记录** 可回看和恢复。

主人私聊发送 **记忆变迁** 或 `/sm_timeline`，可以核对偏好变化、跨日差异、近似表述和已过期记录。管理页 **系统 → 记忆库 → 记忆变迁** 在有线索时显示时间线。过期记录只列日期，不会自动把新说法当成纠错。

升级前可在可信源码目录执行 `python scripts/check_upgrade.py dist/astrbot_plugin_seekmemory.zip --astrbot-version 4.30.5`，请替换为实际包路径和宿主版本。详见[离线预检](docs/zh/guides/webui.md#离线检查安装包和升级差异)。

已安装发行包时，可以在原程序目录之外用可信工具预览离线升级。以 Gateway 为例，执行 `python scripts/offline_upgrade.py dist/seekmemory-gateway.zip --installed /path/to/SeekMemory-Gateway`。请替换为实际程序路径，并把发布方提供的校验文件放在 ZIP 旁。插件包还需传入实际的 `--astrbot-version`。

先停机、备份完整数据，再追加 `--confirm-stopped` 执行切换。工具保留旧程序，使用 `python scripts/offline_upgrade.py --rollback --installed /path/to/SeekMemory-Gateway` 预览回退。确认数据兼容后，追加相同的停机确认参数执行。该操作只切换程序，不恢复数据库。旧版无法识别批量治理的确认记录，如需恢复相关记忆，请在降级前完成。详见[离线升级和回退](docs/zh/guides/webui.md#离线升级和回退)。

### 状态与平台诊断

- 在 QQ 官 Bot、Telegram 等 AstrBot 标准私聊中发 **查看陪伴状态**，可查看本人好感度与近 7 天活跃天数、输入量。关系证据不足时不估分。主人可另发 **查看平台状态**。
- 管理页打开 **系统 → 运行与任务**。已登录管理员可通过 `GET /astrbot_plugin_seekmemory/manage/status` 的可选 `companion` 查看配置的主人关系、使用和平台汇总。
  `ownerCheck` 展示主人最近一次验收，`platformChecks` 分平台统计近 5 分钟的尝试、SDK 返回和本人确认次数。不要附加用户参数。
- 本机 Gateway 的 `GET /platforms` 使用原有 Bearer 鉴权，只提供汇总，不返回个人关系。DSH 可在 `adapters/dsh` 运行 `npm run doctor` 检查服务、鉴权和最近活动，详见 [DSH 说明](adapters/dsh/README.md)。两种宿主的计数独立，重启归零，近期请求成功不代表平台持续在线。

插件数据目录：

```text
memory.db                 # SQLite 主存储
runtime_state.json        # fallback / 导入导出
runtime_episodes.jsonl    # fallback / 观测
run_traces.jsonl          # 运行 trace
```

---

## 在 AstrBot 私聊中试用

| 能力 | 可以这样说 | 生效条件 |
| --- | --- | --- |
| 跨天续聊 | “我明天要面试”，次日“我回来了”。也可以说“继续聊上周的事” | 本人在同一私聊主动回来。常规问候看 8 至 72 小时内的跨日计划，明确回顾上周按北京时间自然周计算。仅支持面试、考试、答辩、比赛、搬家、入职、演出。 |
| 自主管理 | “查看我的记忆”“查看记忆来源 编号”“查看记忆历史 编号” | 仅管理本次私聊中可完整披露、证据属于本人的简单私有事实。每页 5 条，编号随版本更新。 |
| 记忆纠错 | “我不叫林海，我叫林溪”，随后问“我叫什么？”，也可说“撤销上次姓名更正” | 允许记忆，能唯一定位由本人在当前私聊提供的简单事实。支持姓名、职业、籍贯，以及明确给出新旧值的偏好、人物关系和生活事件。更正与撤销均追加版本，原文保留。 |
| 关系驱动表达 | “我回来了”“晚安”“按我们的关系和我聊聊” | 整句问候、邀聊、致谢、道别等可自动触发，仅当轮生效。允许召回，`relationship_mode` 为 `observe` 或 `enforce`，且有可信人格与可验证的私聊关系证据时，才向模型提供语气建议。 |
| 主动关心 | “明天问问我面试怎么样”“30分钟后提醒我喝水”“取消提醒” | 需同时开启 `runtime_gate_enabled` 和 `proactive_enabled`。支持面试、考试、复诊、带钥匙、取快递、开会、喝水、交作业、答辩、比赛。 |

**遗忘与恢复。** 从清单复制编号，发送“确认遗忘 编号”，该条事实将退出召回。原始消息和版本仍保留。发送“查看已遗忘记忆”取得新编号，再发“确认恢复 新编号”。仅支持恢复自己通过此流程遗忘的事实。

**更正和撤销。** 试试“我喜欢喝的不是咖啡，是红茶”“小林不是我的同事，是我的同学”或 `把“我搬到了南京”改成“我搬到了杭州”`。说“撤销上次偏好更正”“撤销上次关系更正”或“撤销上次事件更正”可恢复对应事实。

**多事项关心。** 每个私聊可同时保留 10 种主题，每种一项，同主题重新约定会更新到期时间。普通聊天和重启会保留排期。“取消面试提醒”只取消面试，“取消全部提醒”清空约定。“明天”按 24 小时计算，最长可约 7 天。实际发送还受空闲时间下限（默认 30 分钟）、静默时段和冷却限制，不能保证准点送达。

## Verification

```bash
python3 scripts/run_tests.py --layer unit
python3 scripts/run_tests.py --layer integration
python3 scripts/run_tests.py --layer smoke
python3 scripts/check_docs_structure.py

cd adapters/dsh && npm test
```

真实 AstrBot 宿主测试需要可用宿主环境；CI 覆盖 Python 3.10/3.11/3.12、前端契约、Node adapter、打包内容和真实 Python AgentRuntime loopback。

发布准备可先运行 `pnpm --dir dashboard build`，再执行 `python scripts/verify_distribution.py --json`。检查在临时目录中运行，不发布版本。已有可信构建时可追加 `--dist dist` 验收同一组 ZIP。运行中的 Gateway 可用 `python scripts/start_gateway.py --doctor --strict --json` 判断就绪状态。

[多模型与连续对话评测](benchmarks/dialogue_quality.md#四轮连续对话与多模型对照--continuous-sessions-and-local-model-comparison)覆盖 208 个独立场景和 32 段四轮私聊，分别报告程序决策和模型回答。

## 当前状态

已落地：

- AgentRuntime 会话状态、注意力策略、延迟派发与主动话题；
- Source / Artifact / revision / evidence / ledger；
- Graph + BM25 召回、证据闸门、披露和上下文预算；
- Dream / 人格链 / 记忆强化；
- ActionExecutor 单一动作链路；
- AstrBot 生产适配和 DSH platform contract。

继续演进：

- V3 RunControl 中断实现：[Issue #154](https://github.com/NeverENG/SeekMemory/issues/154)；
- DSH QQ / B站 / X 平台插件：[Issue #150](https://github.com/NeverENG/SeekMemory/issues/150)；
- 多实例幂等、完整工具循环和更长周期生产验证。

## 文档

- [中文文档](docs/zh/index.md) / [English documentation](docs/en/index.md)
- [架构总览](docs/zh/architecture/overview.md)
- [Runtime 模块](docs/zh/architecture/modules/runtime.md)
- [Recall 模块](docs/zh/architecture/modules/recall.md)
- [开发环境与验证](docs/zh/guides/development.md)
- [贡献指南](CONTRIBUTING.md)

## License

MIT 或 Apache-2.0。
