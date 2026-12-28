# SeekMemory

**让 AI 接着上个月的话题聊，也让你看得见、改得了它记住的事。**

SeekMemory 给 AstrBot 和个人 DeepSeek Harness（DSH）提供长期记忆。你可以在私聊里纠正一条记忆、让它别再提某件事，也可以打开管理页，查清一条印象从哪来、改过几次。

<div align="center">
  <a href="https://github.com/NeverENG/SeekMemory/releases/latest">
    <img src="https://img.shields.io/github/v/release/NeverENG/SeekMemory?label=version" alt="Latest release">
  </a>
  <img src="https://img.shields.io/badge/Python-3.10%2B-blue">
  <img src="https://img.shields.io/badge/license-MIT%20or%20Apache--2.0-lightgrey">
</div>

[下载 AstrBot 插件](https://github.com/NeverENG/SeekMemory/releases/latest/download/astrbot_plugin_seekmemory.zip) · [下载独立 Gateway](https://github.com/NeverENG/SeekMemory/releases/latest/download/seekmemory-gateway.zip) · [安装与绑定](#quick-start) · [更新日志](CHANGELOG.md) · [English docs](docs/en/index.md)

## 上个月聊到哪了？

> **上个月 · 你**　我开始写鹭岛手记了。<br>
> **几天后 · 你**　我把鹭岛手记的初稿写好了。<br>
> **这个月 · 你**　我的鹭岛手记已经提交了。<br>
> **今天 · 你**　上个月的鹭岛手记，聊到哪了？<br>
> **回复示例**　上个月你说初稿写好了。

问的是上个月，答案就该停在初稿。想聊最新进展，可以换成「继续聊上个月的鹭岛手记吧」。在 AstrBot 的同一私聊里，SeekMemory 会按你说的时间和项目名核对进度，再把能确认的线索交给模型。求职、搬家、朋友间的矛盾也可以这样接着聊。

这是能力示例，实际措辞由模型生成。跨月回顾需要开启原话召回（默认开启）。项目名或进度说得含糊时可能漏掉，重要信息可以回到记忆来源核对。

## 在 AstrBot 私聊里试试

| 你想做什么 | 可以直接发 | 会发生什么 |
| --- | --- | --- |
| 改掉记错的名字 | `我不叫林海，我叫林溪` | 能唯一确定原记录时，追加更正版本。再问「我叫什么？」核对结果。 |
| 撤销误改 | `撤销上次姓名更正` | 恢复更正前的姓名。符合条件的关联记忆会一起撤销。 |
| 找到一条记忆的出处 | `查看我的记忆` → `查看记忆来源 编号` | 从清单复制编号，核对本人原话。用 `查看记忆历史 编号` 看历次修改。 |
| 看看偏好怎么变了 | `记忆变迁` | 查看跨日变化和不同说法。新说法不会自动覆盖旧记录。 |
| 排查矛盾和重复 | `记忆体检` | 列出疑似冲突、重复或证据不足的记录。检查本身只读，去重前由你确认。 |
| 看最近聊得怎么样 | `陪伴状态` | 查看近 7 天的活跃天数、输入量和相处状态。关系证据不足时不估分。 |

**不想再被提起？** 只想结束话题，可以说「这件事翻篇了」。要让一条事实退出召回，先发 `查看我的记忆`，再发 `确认遗忘 编号`。原文和历史版本仍会保留。想恢复时，发 `查看已遗忘记忆`，用返回的新编号发送 `确认恢复 新编号`。

**改一条，哪些会跟着改？** 本人更正姓名、职业或籍贯时，同一私聊中最多 8 条派生事实可以一起修订。证据不完整或关联路径不唯一时，整组都不改。偏好和关系也可以明确给出新旧值，例如「我喜欢喝的不是咖啡，是红茶」「小林不是我的同事，是我的同学」。

### 让它先停一下，或者过几天再来问

下面两项默认关闭，在 AstrBot 插件配置里按需开启。

| 功能 | 需要开启 | 怎么用 |
| --- | --- | --- |
| 打断回复 | `runtime_gate_enabled` | 普通私聊流式输出时发「暂停回复」，想聊时发「继续回答」。新消息也可以打断后续输出。已经发到平台的内容会保留。 |
| 主动关心 | `runtime_gate_enabled` 和 `proactive_enabled` | 先说「明天问问我面试怎么样」，再说「30分钟后提醒我喝水」。发「取消面试提醒」只取消面试，喝水提醒保留。 |

每个私聊最多保留 10 种提醒，同一主题重新约定会更新时间，重启后仍保留。「明天」按 24 小时计算，最长可约 7 天。实际送达受空闲时间、静默时段、冷却和平台配额影响。微信公众号只支持被动回复。

## 打开管理页，看看它记住了什么

以下截图来自项目自带的[管理页预览](dashboard/README.md)，使用虚构数据。点击图片可查看大图。

| [![记忆星图，按类型筛选并展开记忆](docs/assets/readme-map.png)](docs/assets/readme-map.png) | [![咖啡偏好的记忆详情，含版本历史和关联入口](docs/assets/readme-fact.png)](docs/assets/readme-fact.png) |
| --- | --- |
| **记忆星图** · 拖动、缩放或按类型筛选。点开一颗星，查看具体内容和关联。 | **记忆库** · 搜索「咖啡」，查看偏好、可见范围和历史版本。 |
| [![管理首页展示最近运行轨迹](docs/assets/readme-home.png)](docs/assets/readme-home.png) | [![人格工作室展示当前人格与版本](docs/assets/readme-persona.png)](docs/assets/readme-persona.png) |
| **运行轨迹** · 跟着一次对话看召回、工具调用和发送结果，排查漏答。 | **人格工作室** · 调整说话风格，对照历史版本，查看变化。 |

想查「明明记住了，为什么没答出来」？打开 **系统 → 召回诊断**，填入原问题、会话标识和发送者 ID，预览哪些记忆能被选中，再到 **系统 → 运行轨迹** 核对那次请求。进入模型上下文的记忆，模型也可能没有用到。[查看诊断步骤](docs/zh/guides/webui.md#召回诊断)

## Quick Start

| 你的使用场景 | 选择哪个入口 |
| --- | --- |
| 已有 AstrBot，想在 QQ 官 Bot、Telegram 或微信私聊使用 | [安装插件并绑定主人](#安装-astrbot-插件)，无需单独启动 Gateway |
| 个人电脑上使用 DeepSeek Harness | [独立 Gateway](#独立-gateway)，需要 Python 3.10+ |
| 想先看看能不能跨重启记住一句话 | [运行本地体验](#先在本机试一次)，无需模型密钥 |

**从 v0.7.0 升级前**，请先停服，备份整个数据目录并保留旧程序。v0.8.0 会自动调整审计索引。不同会话复用运行编号后，旧索引无法直接重建。只回退程序不会恢复数据库。[升级预检与回退](docs/zh/guides/webui.md#离线升级和回退)

### 安装 AstrBot 插件

从 [Latest Release](https://github.com/NeverENG/SeekMemory/releases/latest) 下载 `astrbot_plugin_seekmemory.zip` 和 `SHA256SUMS`，校验后通过 AstrBot 的 ZIP 安装入口导入。包内已包含管理页。先在 AstrBot 中接好消息平台和对话模型。

1. 用本人账号私聊机器人发送 **绑定主人** 或 `/sm_bind`。首次发送 **记忆帮助** 也会提示绑定。
2. 管理员在 SeekMemory 管理页打开 **系统 → 运行与任务**，5 分钟内输入本人私聊收到的 8 位绑定码并确认。请勿使用他人转发的码。重启插件后需重新领码。
3. 保存后，在同一私聊发送 **收发验收** 或 `/sm_check`。在 5 分钟内按回执回复“确认收到”加空格和 6 位数字。这个回执码只在私聊中使用，与管理页的 8 位绑定码分开。
4. 回到 **系统 → 运行与任务**，刷新验收。向导检查引擎、账本、日志和主人会话的模型配置。模型配置检查不会产生模型调用。确认收到后，可发送 **陪伴状态** 或 **记忆帮助** 查看可用能力。

已有主人不会被覆盖。主人可发 `平台状态` 查看本次运行的收发概况。不同平台或账号不会自动合并身份。[平台与命令表](docs/zh/architecture/modules/adapters.md#qq-官方机器人telegram-与微信私聊) · [首次接入向导](docs/zh/guides/webui.md#首次接入向导)

### 独立 Gateway

从 [Latest Release](https://github.com/NeverENG/SeekMemory/releases/latest) 下载 `seekmemory-gateway.zip` 和 `seekmemory-gateway.zip.sha256`，校验后完整解压，进入 `SeekMemory-Gateway` 目录。想先看管理页，Windows 双击 `start-gateway.cmd`，macOS 或 Linux 执行 `/bin/sh start-gateway.command --panel`。这一步不会修改 DSH 配置。

接入个人 DSH 还需要 Node.js 22.16+。先启动一次宿主创建配置并退出，再运行对应命令。启动器会备份并接入唯一的 DSH 配置。

```bash
# macOS / Linux
/bin/sh start-gateway.command --launch

# Windows
python scripts/start_gateway.py --launch
```

保留运行窗口，重新打开宿主，在管理页点「网关在线」查看活动。记忆默认保存在 `~/.seekmemory/kernel/memory.db`。同一配置下的会话共用一个记忆主体，仅供单用户使用。多配置选择、连接检查和恢复请看[网关启动指南](scripts/gateway-quickstart.md)和 [DSH 接入说明](adapters/dsh/README.md)。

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
