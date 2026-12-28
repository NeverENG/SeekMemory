# store：持久化与派生读模型

## 职责

store 是唯一 SQL 边界。Store 在 [store/composition.py](../../../../store/composition.py) 组合一个 SqliteDatabase 连接和各领域仓储；连接共用使跨表写入可在同一事务内完成。

## 仓储分工

| 仓储 | 持久化内容 |
|---|---|
| ArtifactRepository | 当前 nodes、内容 blobs、artifact_versions、版本级 artifact_evidence、edges、state_events 和提交账本 |
| SourceRepository | 不可变 Source 与只读 Source 查询 |
| ExtractionRepository | Source admission 的 extraction_state 投影、重试/退避/deferred/extracted/dead |
| LedgerRepository | 追加式哈希链条目和校验 |
| RuntimeStateRepository | 按会话可变的运行时状态 |
| RuntimeEpisodeRepository | 追加式运行结果与无正文动作元数据，以及共享保留清理 |
| DreamRepository | 每日 Dream 执行状态与汇总 |
| StoreMetricsRepository | 容量观测的只读计数 |
| RelationshipEventRepository | 不复制正文的候选、复核结果、版本与 Source ID；pending/verified/abstain 保留于 `relationship_events` |
| TraceStore | 单独的有界 JSONL Agent Run Trace，不走业务 Artifact 版本链 |

SQL schema 和迁移由 SqliteDatabase 管理；仓储共享连接，不创建各自数据库文件。数据库打开时创建 schema 并补充兼容迁移。

## 事务边界

- Artifact commit 校验 expected_revision 与下一 revision，并在单个事务中写 blob、node head、版本快照、版本级证据、state event 和 ledger。commit_many 把一组更新放在一个事务中，任何一条失败则整组回滚。
- extraction admission 在同一事务内写 Source blob/row 与队列状态。队列正文通过联接 Source 读取；成功/失败只更改队列状态，不删除原始消息。
- Source ID 采用幂等写入。重复 Source 不会变成新的事实行。
- 关系候选以事件 ID 和 verifier 版本幂等入队，核验决定只允许 pending 转 verified 或 abstain；只有 verified 能参与关系 Artifact 版本提交。旧 Source 和 V1 版本不覆盖。
- 模型或 provider 故障时，pending 行保留 `retry_count` 和 UTC `next_attempt_at`；有界查询按实际时间协调新候选与延后重试。打开旧库时，给既有 `relationship_events` 表幂等增列（默认 0、空值）并建到期索引，不改写 Source 或 V1 历史。V2 写入后回退旧代码前须备份，并将 `relationship_mode` 设为 `off`；旧代码不遵守新的退避计划。
- 运行时动作行在 `runtime_episodes` 中增加可空动作身份和状态元数据。启动时保留已有审计行，将普通记录的全局运行编号唯一索引替换为按会话和非空运行编号联合唯一的索引。索引替换失败时事务回滚。动作行可以共享运行编号。部分唯一索引确保每个 action 至多一个终态；触发器会忽略终态之后到达的尝试。动作行沿用 episode 的清理上限。
- 升级前请备份数据库。不同会话写入相同运行编号后，旧版的全局唯一索引无法直接重建。需要回退到旧约束时先停写，单独保存升级后的数据库，使用升级前的备份恢复。备份不含升级后的新增记录。
- `runtime_state` 继续以 JSON payload 保存 `SessionState`；后续回复窗口按说话人保存在 `followup_by_speaker`，旧额度字段不再解释为运行时状态。

树事务沿用 `edges` 作为当前查询投影，增量创建仅存操作编号、计划摘要、受影响编号/版本和边前后元数据的 `tree_change_log`；不存正文，不推断旧边的历史来源，不补造旧 `parent` 字段缺边。显式操作 ID 的同计划重试不重复提交，异计划冲突；事务内重查版本、边快照、当前证据与有界防环后，版本/证据/账本/边/日志一并提交或回滚。旧 `add_edge` 保留供非树图边及测试种子使用，不作为生产树边写入口。回退新写入可停用调用方；若旧版仍独立写树边，不能与新写入混跑，回退旧程序前须停写并从部署前备份恢复。

点名续聊使用 `SourceRepository.session_user_pages`。先检查会话的时间和角色，按实际时刻排序。时间边界预筛最多检查 16384 条元数据，窗口内最多 8192 条消息（含助手）。只分批读取用户正文，单条正文和元数据分别不超过 8 KiB，全部用户正文合计不超过 512 KiB。缺失、超限、时间不明或最新发言不唯一时放弃整次提示，不能用部分历史推断。未改变其他查询或存储结构。

## Cache

Cache 仅持有 active Artifact，并维护 family、level、subject 索引。读路径用它构建候选池。put/remove/load 更新单调递增的 version；HybridRetriever 用 version 确认自己的内存索引是否过期。Cache 不能取代数据库提交，也不应在 CAS 失败时提前更新。

每个 Cache 实例最多保留一份按 ID 排序的全量快照，仅包含已有对象的引用。超过 65,536 项时按次排序，不保留快照。增删、替换和成功重载立即使快照失效。每次读取返回独立列表，会话可见性、触发条件、时效和披露仍按请求判断。

## 恢复与诊断

Artifact 版本快照和证据是审计事实；ledger 的哈希链用于检查账本连续性。Runtime episodes、Dream 状态和 Run Trace 分属不同用途，不能拿诊断轨迹代替 Artifact 变更账本。旧行解析、schema 演进和仓储实现都留在 store。TraceStore 的只读模式在内存中校验与筛选事件，拒绝追加，初始化和 snapshot 均不创建、裁剪或重写文件；写入模式继续由生产者执行持久化和保留清理。

## 接口与文件归属

`store/domain.py` 明确导出仓储集合、仓储、缓存、追踪及受支持的账本帮助函数，原包入口和实现路径保持兼容。`store/ports.py` 仅声明缓存读取接口与追踪时钟；SQLite 和文件系统类型在这个外部适配层保留为具体类型。store 文件不依赖 app、services 或宿主适配器。

| 文件 | 职责与资源归属 | 逻辑复杂度及耦合 |
|---|---|---|
| `composition.py` | 创建仓储对象，共同借用一个自有 SQLite 连接，`close()` 关闭连接 | 低：仅组装，不包含 SQL |
| `sqlite.py` | 打开和关闭连接，初始化既有结构并委托迁移，保留现有时间帮助函数 | 低至中：SQLite 和文件系统适配 |
| `migrations.py` | 有序执行兼容字段、旧版本、索引和触发器步骤 | 中：共享迁移事务，语句顺序不变 |
| `serialization.py` | 既有 JSON 编码与旧值解析，无 SQL 或时钟 | 低：纯转换，持久化字节稳定 |
| `artifact_codec.py` | 记忆数据行及头部转换，原 SQL 导入保留兼容别名 | 低至中：纯转换 |
| `artifact_sql.py` | 既有记忆 SQL 模板，不执行语句 | 低：仅语句 |
| `artifacts.py`、`tree_transactions.py`、`tree_validation.py` | 版本读写与分组提交；后者独占树版本、入边快照、边投影、操作日志的原子提交与校验 | 高：多表事务所有者，不写缓存 |
| `sources.py`、`extraction.py` | 不可变证据、队列接纳及结果；入队共用一个事务 | 中：证据和队列职责明确，不调用模型 |
| `ledger.py` | 唯一链条编码与哈希，以及加入调用方事务的追加函数 | 中：稳定字节契约，帮助函数不独立提交 |
| `runtime_state.py`、`runtime_episodes.py`、`dreams.py` | 分别负责调度状态、审计及每日运行事务 | 中：不拥有记忆规则 |
| `metrics.py` | 通过借用连接读取容量用量 | 低：只读查询 |
| `cache.py`、`run_trace.py` | 派生有效记忆索引及独立诊断 JSONL | 中：进程状态和文件锁，与业务事实分开 |

仓储借用连接，不关闭连接；公开写入操作负责事务。`_commit_conn`、`write_source_conn`、`append_ledger_conn` 加入调用方事务，不能独立提交。离线反向依赖查询从当前有效 memory 的 `lineage.derived_from` 读取有界编号，跳过不成数组或坏 JSON 的旧值；还可有界读取当前版本的证据编号，不创建索引或写入。树的当前有效父/子查询在 SQL 层连接两端有效 memory 后限量；原始 `tree_parents` / `tree_children` 仍读取未清理的边，供离线检查。两种读取都不改边、不迁移旧库。`set_parent` 是既有的独立兼容字段写入，不是记忆版本与连接的整体事务。

`tests/test_store_interface_contract.py` 验证明确接口的对象身份、帮助函数兼容及共享连接；原有迁移、内核、抽取、运行动作及导入顺序场景验证行为，不能据此声称真实宿主或模型已经运行。

## 失败时的发布与清理

Cache 先准备完整的临时索引，再替换现有视图并递增 `version`。仓储读取或数据行准备失败时，所有旧索引和变化标记都保留。`put()` 在移除原值前准备正文及索引键。缓存沿用单执行线程的归属约定，不增加跨线程事务保证。

SQLite、结构初始化或仓储构造的任一阶段失败时，关闭刚打开的连接，包含取消情况。`commit()` 和非空 `commit_many()` 在写入前验证同一允许操作清单；分组冲突仍使整组事务回滚。结构、迁移顺序、持久化值和时间转换不变。

`TraceStore.append()` 在验证或文件写入失败时设置 `persistence_error` 并抛错，保留上次已保存的内存快照。面向宿主的 `RunTracer` 隔离普通诊断异常，因此失败追踪既不会被误确认为成功，也不会中断聊天。生产者写入模式下，诊断快照读取可能裁剪保留行；裁剪失败时报告持久化状态，保留上次已保存状态。诊断不能替代业务提交凭据。

`tests/test_store_failure_recovery.py` 覆盖缓存读取失败、部分重建或替换准备失败、连接清理、无效分组操作及追踪替换失败。撤销恢复提交无需数据迁移。

### 私聊治理的原子提交

本人私聊管理通过 `private_fact_heads` 依次读取当前版本编号，按编号查找时只加载匹配的事实。按页查看时跳过不符合披露要求的候选，遇到下一页首项即停止。原有 `private_facts` 的 120 条限制仍适用于治理和报告。纠错、撤销、本人遗忘与恢复在 `BEGIN IMMEDIATE` 事务内检查有效派生及树边后再提交。回退旧代码后，较早的记录仍保留，但可能无法通过私聊定位。

`ArtifactRepository.commit_profile_group` 在同一写事务内复核主事实、所有层级有效派生项、版本、证据、来源身份与聚合树边。按父节点在前的顺序核验唯一派生路径，逐个核对活动子节点集合。每项追加修订并在现有账本原因中记录相同的成员与命令摘要。多层组的摘要还包含派生边，单层沿用原摘要，升级前提交的直接组仍可撤销。整组撤销核对每项最近一次非强化操作，成员缺失时即使只剩主事实也拒绝。保留一个撤销证据位置。无须迁移，旧版可读修订但不支持整组撤销，需撤销时请在回退前完成。

`ArtifactRepository.commit_reviewed_forget` 使用独立的 `BEGIN IMMEDIATE` 事务，同时核对保留项和待停用项的当前版本、来源关联、不可变来源、依赖及树边。保留项不写入。对其余 1–3 个条目沿用 `forget` 操作和 `forgotten` 状态，在同一事务中追加版本、证据及账本。任一步失败均回滚，成功后服务才更新缓存。原有每条 64 个来源编号的上限需容纳预览、所有核实、最终确认，并预留一次恢复。

`verified_private_forget` 在恢复和回看时核对当前证据与版本对应的治理账本。恢复沿用 `revise` 写入新的 `active` 版本。无需变更表结构、配置或迁移数据。旧版本仍将停用项排除在召回之外，但无法识别新的批量确认命令。回退前如需恢复，应在支持治理的版本中逐条恢复。

### 记忆变迁的只读数据来源

时间线复用 `private_facts`、`current_evidence_ids` 和 `sources_by_ids`。只读当前版本的来源关联和已有日期字段，不写入过期状态，不创建时间线表或额外历史副本。截止日只影响查询时的有效性，已遗忘记录始终排除。回退不需要迁移数据。
