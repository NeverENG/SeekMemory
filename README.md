# SeekMemory

![SeekMemory 多平台接入愿景](docs/assets/readme-future-vision-v2.png)

**为 AI 助手提供可追溯、可纠错的长期记忆。** 支持 AstrBot 插件和个人 DeepSeek Harness（DSH）网关两种接入方式。上图展示多平台愿景，当前不同平台的账号不会自动合并。

[![最新版本](https://img.shields.io/github/v/release/NeverENG/SeekMemory?label=version)](https://github.com/NeverENG/SeekMemory/releases/latest)
![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-blue)
![MIT 或 Apache 2.0](https://img.shields.io/badge/license-MIT%20or%20Apache--2.0-lightgrey)

[下载 AstrBot 插件](https://github.com/NeverENG/SeekMemory/releases/latest/download/astrbot_plugin_seekmemory.zip) · [下载独立 Gateway](https://github.com/NeverENG/SeekMemory/releases/latest/download/seekmemory-gateway.zip) · [安装与绑定](#接入方式) · [管理界面](#管理与诊断) · [更新日志](CHANGELOG.md) · [English](docs/en/index.md)

## 核心功能

- **[长期记忆](#长期记忆与召回)** 从对话中提取事实、偏好和人物关系，保留原话。回复前按当前话题检索，按权限筛选可用内容。
- **[记忆纠错](#记忆管理)** 核对来源和历史版本，联动修订相关事实，支持整组撤销、遗忘和恢复。
- **[跨月续聊](#对话控制与主动关心)** 区分指定时间段的项目进度与后续变化，减少把本月进展记到上个月的情况。
- **[回复控制与提醒](#对话控制与主动关心)** 支持流式中断、暂停、继续和多事项提醒。两项功能默认关闭，可按需开启。
- **[人格与关系](#人格与关系)** 定期整理记忆，记录人格变化，根据有依据的互动调整回复语气。
- **[可视化管理](#管理与诊断)** 在记忆星图中查看关联，检查重复与冲突，查看哪些记忆进入了模型请求。

<a id="quick-start"></a>

## 接入方式

| 入口 | 功能与要求 |
| --- | --- |
| [AstrBot 插件](#安装-astrbot-插件) | 通过 AstrBot 已配置的 QQ 官 Bot、Telegram 或微信适配器接收消息，使用宿主模型和内置管理页。无需单独启动 Gateway。 |
| [独立 Gateway](#独立-gateway) | 在本机运行记忆服务和管理页，可连接个人 DeepSeek Harness。需要 Python 3.10+。 |
| [本地验证](#本地验证) | 使用临时数据库验证写入、重开与召回，无需连接模型或宿主。 |

**从 v0.7.0 升级前**，请停服，备份整个数据目录并保留旧程序。v0.8.0 会自动调整审计索引。不同会话复用运行编号后，旧索引无法直接重建。只回退程序不会恢复数据库。[升级预检与回退](docs/zh/guides/webui.md#离线升级和回退)

### 安装 AstrBot 插件

从 [Latest Release](https://github.com/NeverENG/SeekMemory/releases/latest) 下载 `astrbot_plugin_seekmemory.zip` 和 `SHA256SUMS`，校验后通过 AstrBot 的 ZIP 安装入口导入。包内已包含管理页。先在 AstrBot 中接好消息平台和对话模型。

1. 用本人账号私聊机器人发送 **绑定主人** 或 `/sm_bind`。首次发送 **记忆帮助** 也会提示绑定。
2. 管理员在 SeekMemory 管理页打开 **系统 → 运行与任务**，5 分钟内输入本人私聊收到的 8 位绑定码并确认。请勿使用他人转发的码。重启插件后需重新领码。
3. 保存后，在同一私聊发送 **收发验收** 或 `/sm_check`。在 5 分钟内按回执回复“确认收到”加空格和 6 位数字。这个回执码只在私聊中使用，与管理页的 8 位绑定码分开。
4. 回到 **系统 → 运行与任务**，刷新验收。向导检查引擎、账本、日志和主人会话的模型配置。模型配置检查不会产生模型调用。确认收到后，可发送 **陪伴状态** 或 **记忆帮助** 查看可用能力。

已有主人不会被覆盖。主人可发 `平台状态` 查看本次运行的收发概况。[平台与命令表](docs/zh/architecture/modules/adapters.md#qq-官方机器人telegram-与微信私聊) · [首次接入向导](docs/zh/guides/webui.md#首次接入向导)

### 独立 Gateway

从 [Latest Release](https://github.com/NeverENG/SeekMemory/releases/latest) 下载 `seekmemory-gateway.zip` 和 `seekmemory-gateway.zip.sha256`，校验后完整解压，进入 `SeekMemory-Gateway` 目录。打开管理页时，Windows 双击 `start-gateway.cmd`，macOS 或 Linux 执行 `/bin/sh start-gateway.command --panel`。这一步不会修改 DSH 配置。

接入个人 DSH 还需要 Node.js 22.16+。先启动一次宿主创建配置并退出，再运行对应命令。启动器会备份并接入唯一的 DSH 配置。

```bash
# macOS / Linux
/bin/sh start-gateway.command --launch

# Windows
python scripts/start_gateway.py --launch
```

保留运行窗口，重新打开宿主，在管理页点「网关在线」查看活动。记忆默认保存在 `~/.seekmemory/kernel/memory.db`。同一配置下的会话共用一个记忆主体，仅供单用户使用。多配置选择、连接检查和恢复请看[网关启动指南](scripts/gateway-quickstart.md)和 [DSH 接入说明](adapters/dsh/README.md)。

### 本地验证

在源码根目录使用 Python 3.10+ 运行。默认模式演示写入、重开、召回和未命中，交互模式允许手动指定事实和查询。两种模式均使用临时库，正常退出后自动清理。

```bash
python scripts/try_memory.py
python scripts/try_memory.py --interactive
```

## 管理与诊断


[管理页预览](dashboard/README.md)使用虚构数据。点击截图查看原图。

| [![记忆星图，按类型筛选并展开记忆](docs/assets/readme-map.png)](docs/assets/readme-map.png) | [![咖啡偏好的记忆详情，含版本历史和关联入口](docs/assets/readme-fact.png)](docs/assets/readme-fact.png) |
| --- | --- |
| **记忆星图** · 拖动、缩放或按类型筛选。点开一颗星，查看具体内容和关联。 | **记忆库** · 按内容搜索记忆，查看可见范围和历史版本。 |
| [![管理首页展示最近运行轨迹](docs/assets/readme-home.png)](docs/assets/readme-home.png) | [![人格工作室展示当前人格与版本](docs/assets/readme-persona.png)](docs/assets/readme-persona.png) |
| **运行轨迹** · 查看单次请求的召回、工具调用和发送结果。 | **人格工作室** · 调整说话风格，对照历史版本，查看变化。 |

**召回诊断** 根据查询文本、会话标识和说话人 ID，预览候选记忆、披露结果和预计提供给模型的文本。诊断只读，不调用模型。运行轨迹记录实际请求，记忆进入上下文后，模型仍可能没有采用。[诊断操作说明](docs/zh/guides/webui.md#召回诊断)

## 长期记忆与召回

**记忆内核（Memory Kernel）** 负责保存原始记录、维护记忆版本，并为每次回复挑选可用的信息。

![记忆内核与召回流程](docs/assets/v3-memory-algorithm-premium.png)

| 术语 | 功能 |
| --- | --- |
| 原始记录（Source） | 保存消息原文、说话人、会话和时间。记录只追加，纠错时保留原话，便于核对。 |
| 派生记忆（Artifact） | 从原始记录中提取事实、场景或印象，记录它描述的是谁、依据哪些消息。修改时创建新版本。 |
| 召回（Recall） | 从当前会话有权访问的记忆中查找相关内容。BM25 按关键词匹配，图关联检索补充与候选记忆有联系的记录。 |
| 记忆强度 | 根据重要性、时间和使用情况调整记忆在检索中的优先级。强度降低时，历史记录仍可保留。 |
| 证据筛选与披露（Disclosure） | 先排除相关依据不足的候选，再根据对话对象、可见范围和敏感度决定哪些内容可以提供给模型。 |
| 上下文预算（Context Budget） | 限制每次提供给模型的记忆条数和文本长度，控制历史信息占用的空间。 |

## 记忆管理

AstrBot 主人可在本人私聊中使用 `记忆帮助` 查看指令。管理操作只处理当前私聊中有权限、能核对归属的记忆。

| 功能 | 处理范围与结果 |
| --- | --- |
| 来源与版本 | `查看我的记忆` 列出可管理的事实。使用记录编号查看原文、修订历史及当前有效版本。 |
| 纠错与撤销 | 支持更正姓名、职业、籍贯，以及明确给出新旧值的偏好、人物关系和生活事件。撤销会追加一个恢复版本。 |
| 关联修订 | 更正姓名、职业或籍贯时，最多 8 条依赖该事实的多层派生记忆可一起修订或撤销。证据不全、关联路径不唯一或存在循环时，整组保持原状。 |
| 遗忘与恢复 | 确认遗忘后，该事实退出召回，原文和历史版本保留。本人可从已遗忘清单中恢复经此流程遗忘的事实。 |
| 记忆体检 | 检查重复、冲突与证据不足的记录。体检只读，用户核对来源并确认后才执行去重。 |
| 记忆变迁 | 按时间展示偏好变化、跨日差异和过期记录，供用户核对前后说法。 |

## 对话控制与主动关心

**对话运行时（AgentRuntime）** 按会话管理待处理消息、回复和定时任务，决定何时等待、发送或停止后续输出。

![对话运行时与中断机制概念图](docs/assets/v3-runtime-interruption-premium.png)

*图中包含规划中的调度流程。下表列出当前 AstrBot 私聊支持的功能与启用条件。*

| 功能 | 作用 | 启用条件与限制 |
| --- | --- | --- |
| 跨天与跨月续聊 | 根据同一私聊的原话衔接计划和项目进度。点名回顾上周或上个月时，按指定时间段核对进展。 | 需要记忆和召回权限。原话召回默认开启。题材、时间或进度表述含糊时可能漏识别。 |
| 流式中断 | 新消息、暂停或取消可停止普通私聊回复的后续输出。支持 `暂停回复` 和 `继续回答`。 | 开启 `runtime_gate_enabled`，默认关闭。已交给平台的部分会保留。 |
| 主动关心 | 管理多个主题的提醒，支持单项取消、全部取消和重启恢复。同一主题重新约定会更新到期时间。 | 同时开启 `runtime_gate_enabled` 和 `proactive_enabled`。每个私聊最多 10 种主题，最远 7 天。 |
| 送达确认 | 核对平台回执与实际发送的正文，避免把中断的整段回复记成已送达。 | 取决于适配器的回执能力。缺少可核对回执时优先使用普通发送。 |

主动发送受空闲时长、静默时段、冷却时间及平台配额限制，无法保证准点送达。微信公众号仅支持被动回复。

## 人格与关系

![Dream 与人格版本链](docs/assets/v3-dream-persona-architecture-premium.png)

- **后台记忆整理（Dream）** 定期处理待提取的对话，对记忆进行分类、强化、合并和修订。处理进度会保存，任务中断后可继续。
- **人格版本链（Persona）** 保存初始人格和后续修订。持续出现且有独立证据支持的行为可形成自我印象，参与人格更新。管理页可对照各版内容及依据。
- **人物印象** 汇总记忆中对不同人物的描述，可查看相应的来源与可信度。
- **关系状态** 根据经核实的互动评估熟悉、信任、亲切、紧张等维度。证据不足时不估分。私聊中的 `陪伴状态` 同时展示近 7 天的活跃天数和输入量。
- **关系驱动表达** 在 `relationship_mode` 为 `observe` 或 `enforce`，且当前私聊有可靠关系证据和有效人格时，为模型提供当轮语气建议。关系状态不改变记忆访问权限。

<details>
<summary>历版设计图 · 多平台愿景、记忆内核、对话运行时、人格版本链</summary>

以下 4 张图保留早期设计思路。当前功能和接入范围以上文为准。

![早期多平台愿景](docs/assets/readme-future-vision.jpg)

![早期记忆内核设计](docs/assets/readme-memory-architecture.jpg)

![早期对话运行时设计](docs/assets/readme-agent-runtime.jpg)

![早期人格版本链设计](docs/assets/readme-persona-chain.jpg)

</details>

<details>
<summary>开发与验证</summary>

### 运行测试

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

</details>

## 文档

- [中文文档](docs/zh/index.md) / [English documentation](docs/en/index.md)
- [架构总览](docs/zh/architecture/overview.md)
- [Runtime 模块](docs/zh/architecture/modules/runtime.md)
- [Recall 模块](docs/zh/architecture/modules/recall.md)
- [开发环境与验证](docs/zh/guides/development.md)
- [贡献指南](CONTRIBUTING.md)

## License

MIT 或 Apache-2.0。
