# 开发环境与验证

本页提供仓库当前的本地开发入口。协作、分支、worktree 和交付约定见 [CONTRIBUTING.md](../../../CONTRIBUTING.md) 与 [.agents/skills/seekmemory-dev/SKILL.md](../../../.agents/skills/seekmemory-dev/SKILL.md)。

## 环境

- 后端：Python 3.10 或更新版本。
- 管理界面：Node.js 26 与 pnpm 10。
- 根目录 requirements-dev.txt 只用于开发和契约验证，不是插件运行依赖。

在仓库根目录安装契约测试依赖：

    python3 -m pip install -r requirements-dev.txt

## 文档站点

文档站点使用 Material for MkDocs，并通过独立的 requirements-docs.txt 管理依赖。本地构建使用 Python 3.10 或更新版本；CI 使用 Python 3.12。

在仓库根目录安装文档依赖：

    python3 -m pip install -r requirements-docs.txt

启动本地预览（默认地址为 http://127.0.0.1:8000）：

    mkdocs serve

执行严格构建：

    python3 scripts/check_docs_structure.py
    mkdocs build --strict

结构检查验证导航、双语页面集合及相对 Markdown 文件链接；严格构建检查站点能否按当前配置生成。两者不自动验证文档描述是否符合代码。若缺少 `material` 主题，先安装上述文档依赖，不能把依赖缺失当作文档已经通过构建。

## 后端验证层

脚本依据 tests/layers.py 把平铺的 unittest 文件分层，显式 `_unit.py`、`_integration.py` 等后缀优先于旧名称规则。每个文件在独立进程中通过 unittest 发现执行，包含 `__main__` 之后的测试定义，宿主替身不会在文件间传播；全部文件执行后，任一失败均使脚本返回失败。旧文件仍可能跨模块，层名不保证所有依赖完全隔离。按改动选择适当范围：

    python3 scripts/run_tests.py --layer unit
    python3 scripts/run_tests.py --layer contract
    python3 scripts/run_tests.py --layer conformance
    python3 scripts/run_tests.py --layer integration
    python3 scripts/run_tests.py --layer host
    python3 scripts/run_tests.py --layer smoke
    python3 scripts/run_tests.py --layer all

也可在一个进程中发现全部文件；宿主替身可能影响同进程中的可选宿主测试，宿主验收应使用上面的独立进程入口：

    python3 -m unittest discover -s tests -p 'test_*.py' -q

按能力选择 core 检查时，参见 [core 验证入口与证据范围](../architecture/modules/core.md#core-verification)：其中列出现有测试及定向命令，并区分纯规则和完整流程。接口导出检查不等于所有导出操作的完整行为覆盖。

测试不会自动证明真实模型的抽取质量，也不会在没有 AstrBot 的环境里证明宿主行为。跑分与测试的测量范围不同；固定记忆回归会以同一评测器和冻结基线检查逐题退化，失败返回非零；历史综合分不作验收，BM25 另有冻结验收。字数也不等同于 token 或费用；具体定义和限制见 [benchmarks/README.md](../../../benchmarks/README.md)。

这一大规模原话评测还能用 `--vector` 对比同一时间线和可见范围内的 BM25 与本机 Qwen 向量检索；NumPy 只需安装到开发环境，Ollama 和模型权重不进入插件运行时。报告把计分题通过率和送入上下文的无效片段占比分开统计。

独立的「像人」评测通过 `python -m benchmarks.human_likeness timing --output-dir .tmp/human-likeness/timing-01` 重放固定场景的接话决策；回复盲评需先导出固定场景，再输入同模型、同人格和同采样条件下两次运行的实际回复。接话、表达自然度、场合与前文衔接分别报告，不作为发布门槛。完整命令、盲评方法和边界见 [Benchmark 使用说明](../../../benchmarks/README.md#human-likeness)。

`human-export` 另导出六道私聊和六道群聊给真人和 AI 独立作答，`human-prepare` 负责盲配，`human-score` 将回复质量和能否辨认真人分开汇总；真人撰写者不参与评审自己的答案。

## 发布前验收

在可信源码检出中运行。检查器默认在临时目录构建两个 ZIP 并实启本机网关。它不会上传安装包、创建发布或修改已有服务。

```bash
pnpm --dir dashboard install --frozen-lockfile
pnpm --dir dashboard build
python scripts/verify_distribution.py --json
python -m benchmarks.release_readiness
```

如果已有同一检出构建的可信 ZIP，将两个 ZIP、`SHA256SUMS` 和 `seekmemory-gateway.zip.sha256` 放入 `dist`，运行 `python scripts/verify_distribution.py --dist dist --json`。工具会执行解压后的启动器，请勿对不可信文件使用。去掉 `--json` 可阅读逐项结果。退出码 0 表示本次检查通过，1 表示未通过。JSON 的 `checks` 只列实际执行到的步骤。校验失败时不会继续启动。

| 验收环境 | 核对范围 |
|---|---|
| Ubuntu、macOS、Windows，分别使用 Python 3.10 和 3.14 | 同一对 ZIP 的校验和、版本、公共文件、启动脚本和 Dashboard。使用带空格和中文的临时目录，执行本机入口，启动网关，验证页面内容、鉴权、账本、严格诊断，以及独立的临时升级回退场景 |
| AstrBot 版本规则 | 4.24.0 应被拒绝，4.24.1 需人工核对管理接口，4.28.1 与 4.30.5 应通过元数据预检。这里只检查版本判定 |
| Ubuntu，Python 3.12，AstrBot 4.30.5 | 安装宿主依赖，核对打包页面及宿主 API 可用后执行 `python scripts/run_tests.py --layer host`。使用本地传输测试，未登录真实平台 |

独立工作流 `distribution-acceptance.yml` 在拉取请求、主分支推送或手动触发时执行，保留一天的候选包供同一工作流使用。只有对应运行器通过，才有该系统的实测结果。Windows 强制结束进程的行为不同，不以此验证 POSIX 的发现文件清理。

Gateway 在 Windows 可双击解压目录中的 `start-gateway.cmd`，默认打开管理页并保留 DSH 配置。另开 PowerShell 运行 `.\start-gateway.cmd --doctor --strict --json`。macOS 和 Linux 使用 `/bin/sh start-gateway.command --doctor --strict --json`。自定义数据目录需附上同一 `--data-dir`。严格模式额外要求资源清单、版本、门控报告、运行时协议、平台监控和队列余量正常。门控关闭、尚无业务活动或缺少可选的 Node.js 不会单独阻止通过。报告中的 `ok` 表示本轮判定，未检查的字段可能省略。对照旧版可用 `python -m benchmarks.release_readiness --repo 旧版源码目录`，不支持严格模式时按旧版默认自检的退出码评分。这些场景评估发布前判定，不能证明消息送达或模型回答质量。

## 离线脚本与产物

运行 `python -m benchmarks.offline_upgrade` 对照安装包预检及两种发布包的升级和回退流程，追加 `--repo 旧版源码目录` 可复测旧版。没有升级命令的版本单独标记。测试使用临时目录和合成程序，不验证生产数据兼容性。

用 `python -m benchmarks.delivery` 运行固定的回环 HTTP 诊断和离线 ZIP 预检场景。可追加 `--repo 旧版源码目录` 对照旧版，缺失的预检命令单独标记。结果表示操作提示与退出码符合预期，不代表真实安装成功率。

从可信源码执行 `python scripts/snapshot_db.py --source /path/to/memory.db --destination /new/backup/memory.db`。快照包含已提交的 WAL 内容，发布前对独立文件执行完整性校验。目标需位于支持硬链接的独占目录，使用新文件名，已有目标或残留 `-wal`、`-shm`、`-journal` 时拒绝发布。保留原文件及日志，换用空目录重试。恢复演练时请在独立目录用相同版本验证已知记录。数据库快照不包含其他数据文件，升级前仍需停机备份整个数据目录。

人格初始化、待处理迁移和关系回滚脚本在自身作用域关闭存储。运行服务创建者负责关闭监听端口，保存启动信息失败也会清理。

`benchmarks/run.py`、规模及消融的常规输出位于新的忽略运行目录，不覆盖历史报告。发布打包只是本地产物构建，不代表发布或部署授权。

## 管理界面

    cd dashboard
    pnpm install --frozen-lockfile
    pnpm dev

本地预览默认监听 127.0.0.1:5176。Mock 数据只在浏览器内存中，刷新后清空，不连接真实数据库。

    pnpm check
    pnpm build

check 包含类型生成检查、TypeScript、lint、前端测试和格式检查；build 生成 pages/memory/ 生产页面，该构建产物不提交 Git。更完整说明见 [dashboard/README.md](../../../dashboard/README.md)。

## 修改管理 API

1. 先修改仓库根目录 openapi.yaml。
2. 在 dashboard 中运行 pnpm generate:api，提交生成的 src/contracts/generated.ts；不要手改生成文件。
3. 同步后端路由、管理服务、Zod 运行时校验与契约样本。
4. 执行后端 contract 层及 dashboard 契约验证。具体命令见 dashboard/README.md 的“接口契约与类型生成”。

## 修改架构或文档

- 修改数据语义时，同步更新对应的 core、store、perceive、recall 或 maintain 模块页。
- 修改事件路径、服务组合或宿主边界时，更新架构总览和对应模块页。
- 文档只描述已由当前代码确认的行为；工作计划和 review 记录留在 GitHub Issues/PRs，不在 docs 中建立 RFC 或逐项工作档案。
- 中文和英文页面在 docs/zh 与 docs/en 镜像维护；站点导航配置见 mkdocs.yml，页面结构由 scripts/check_docs_structure.py 校验。

## 人格控制台预览与人格包

Mock 控制台使用 #/home、#/studio、#/memory、#/store、#/dream、
#/system?section=traces 等 hash 路由。预览选择器提供加载、空、错误和
1,000 节点／2,000 关联压力数据。预览中的安装、导入及编辑只操作内存数据。
dev:host 使用已认证的 AstrBot 页面桥接器；dev:standalone 使用真实本机 HTTP API。
生产构建可通过独立服务或 AstrBot 打开，启动和令牌配置见[管理界面操作](webui.md#本机独立控制台)。
前端测试会启动临时 Python API，可用 SEEKMEMORY_TEST_PYTHON 指定 Python 3.10+ 解释器。

内置人格文件位于 persona_seeds/&lt;id&gt;/persona.json。新增时在 index.json
登记 ID，附带 LICENSE，并遵循[人格 seed 指南](persona-seed.md)。本地导入写入
插件数据目录的 persona_packs/。移除把文件移到 .trash，不改变当前人格。
恢复时检查备份 JSON 的 ID 和版本，再从“我的人格包”导入。覆盖同 ID 文件由表单自动读取并携带当前版本与内容摘要；新版本仍由作者确认。更新蓝图不会自动应用。
