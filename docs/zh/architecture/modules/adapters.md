# adapters：AstrBot 宿主适配

## 职责

adapters 把 AstrBot 和 DSH 的事件、provider 与消息发送映射到应用端口。宿主对象不进入 core、recall 或 app/runtime 的领域策略中。`adapters/host_gateway/` 持有临时 `HostRequest` 及唯一的 Python `RuntimeInput` 入站投影；不负责身份认证、调度或领域策略。

## 组合根

独立控制台的组合根位于 `adapters/console/runtime.py`，HTTP 入口位于 `adapters/console/server.py`。它复用管理与召回用例、现有存储及 PersonaPacks，不加载 AstrBot SDK，也不启动聊天、模型或后台维护。认证和本机来源限制由 HTTP 适配层负责，详见 [WebUI](webui.md)。

AstrBotPlugin 在 start 时建立 Store、Cache、TreeService、Graph、HybridRetriever、Source-backed Buffer、CheckpointManager、各应用服务、AgentRuntime、Jobs、WebRoutes 与后台服务；stop 时依次停止后台任务与管理任务、注销本实例路由、保存缓冲、flush checkpoint，最后关闭 Store。

main.py 定义插件入口并委托 lifecycle；组合和 wiring 位于 adapters/astrbot/plugin.py。AstrBotPlugin 显式持有 hooks 与 attention 组件，不再通过多继承共享宿主状态。AstrBotHooks 在 adapters/astrbot/hooks.py 把宿主 hook 映射为服务调用：访问策略、输入接收、记忆注入、助手回复捕获、实际发送后的交付记录、运行时/工具观测。它不实现抽取、容量或维护算法。

启动和停止共用生命周期锁。初始化中途失败也会释放已创建的资源；停止先等待后台任务与管理任务退出，再保存缓冲、flush checkpoint 和关闭存储，并清空服务、执行器、缓存及宿主引用。停止被取消时仍先完成清理，再传播取消，允许安全重启。

## 端口适配

- AstrBotRuntimeAdapter 通过 astrbot.events 提取事实，并由 HostGateway 投影为 RuntimeInput，保留 scene、role、addressed、线程与消息 ID 等已有字段，并管理宿主 event extra 中的 user/reply Source ID、turn ID、final recall IDs 和 episode 去重标记。事件发生时间与进程接收时间分别记录。
- AstrBotModelGateway 提供延迟回复使用的 ModelGateway。
- AstrBotActionPort 同时提供 ActionPort 和 MessageSender：execute 接收 ActionRequest 并返回 ActionResult，既有 send 接口委托 execute 后返回布尔值。
- ProviderChatModel 将宿主 extraction/persona provider 包装为 ChatModel。
- SeekMemoryContextAdapter 将 Runtime 的 MemoryContextPort 接到现有 RecallService。
- RelationshipReader 从 Cache 按主体读取唯一且已验证的无正文 V2 快照。AstrBot 不根据关系状态拒绝回复，独立配置的 Runtime gate 保持隔离。

动作请求中的正文仅用于执行，不属于 ActionRecord 审计字段。不支持的动作返回 unsupported_action；空正文、缺少会话、宿主不可用、发送拒绝和执行异常分别返回固定原因码。宿主异常正文不会返回给调用方；取消继续向上传递，由运行时安排恢复。适配器只报告执行结果，不负责重试、动作审计去重或终态判定。

AstrBot 的时间转换集中在 astrbot/time.py 的 utc8_time_hook：用户消息、普通回复、延迟回复和运行审计均在适配层经过同一钩子，再调用既有 RunRecorder。新写入时间采用带 +08:00 的 ISO 字符串，保留明确时区；内核读取视图仍采用原有的无时区格式。字段、内核接口和数据库结构不变。

AstrBotBuffer 复用 Buffer 的入队与话题算法，AstrBotSourceView 复用 SourceStore 的原文查询；两者通过同一时间钩子转换投影，覆盖待处理消息和已处理父消息的读回。历史 Source 不改写。带时区的旧值正常换算；缺失、无效或没有时区的旧值保留原样，不猜测历史机器时区，也不凭此生成绝对事件时间或队列年龄。旧值本身是否错误、已生成的记忆是否需要修订，仍需结合原运行环境另行核对。

运行时决策仍使用 epoch 时间戳，不依赖操作系统时区。时间适配不修改 core、Buffer 或抽取原型，不改变夜间维护的调度配置。

AccessService 基于完整 session UMO、sender ID、owner/trusted 配置和 observe_groups 决定观察/召回；宿主事件信息只在边界处转换。配置和 database path 仍由插件组合根读取。

## 当前边界

显式启用 `runtime_gate_enabled` 时，AstrBotRuntimeAdapter 将 `REPLY` / `must_reply` 映射为 `should_call_llm(False)`，因为宿主参数表示**禁止默认模型请求**；其他动作映射为 `True`。关闭 gate 时不修改已有宿主标记；关系观察不会改变该 gate。此映射保留宿主自身的唤醒、已发送及 provider 检查，不启用插件内独立模型请求。

AstrBot 在接收输入后检查会话和消息编号，避免复用事件将另一会话的回复挂到旧输入。捕获回复时在事件上绑定无正文回执，发送后仅在会话、消息、轮次、运行和双方 Source 标识匹配时确认交付，已读上限取自捕获时的快照。旧回复晚到仍记录真实交付，保留后续未读。诊断记录失败不阻断回复捕获或交付确认。该关联仅在进程内生效，不控制宿主发送。

AstrBot 最低声明版本 v4.24.1 的标准非流式流水线在 `ResultDecorateStage` 提供 `on_decorating_result`，位于 `RespondStage` 前；钩子结束后仍可能发生异步装饰，`RespondStage` 可等待分段间隔并多次调用 `event.send`，因此该钩子不是紧贴每次发送的原子 guard，新输入若在检查后到实际发送前到达仍可能晚发。另有 `STREAMING_RESULT` 会跳过该钩子并由 `RespondStage` 调用 `send_streaming`，插件主动调用宿主 `send_message` 也不经过该流水线。现有回复捕获采用 `on_llm_response`，交付确认采用发送后的 `after_message_sent`，均非通用最终发送 guard；宿主内部错误还可能直接调用 `event.send`。未证明流式、分段或直接发送可在提交宿主前统一阻断。启用普通回复的同 lane 覆盖前，须分别验证宿主实际发送路径并处理用户 run 的接纳、回执关联与生命周期，不得将非流式钩子等同于全路径保障。

当前 `attention_gate` 以优先级 9999 在默认优先级的 `buffer_message` 前运行，可能先 `stop_event()`；而可选 Source-backed 准入要求先保存用户 Source、再由 `accept_user()` 独自评估注意力，不能沿用预计算决策。这两个入口的先后与回执关联须在宿主接入时一并解决，不能只新增发送前回调。

宿主 hook 注册必须绑定真实插件模块路径，避免热重载后回调无法识别。Runtime 的工具过滤在模型请求前运行；工具调用完成后的观测 hook 不能作为强制拦截。插件初始化/宿主 API 不可用时，由上层状态和 fail-open 处理，不应把 AstrBot 依赖泄漏到业务模块。

## 本机回环记忆适配层

`scripts/start_gateway.py` 为单用户网关提供目录锁和默认发现文件 `~/.seekmemory/kernel/runtime.json`。只有显式选择 `--connect-dsh PROFILE` 时才调用 `adapters/dsh/tools/connect-local.mjs` 备份并链接已有的空白配置。该入口固定使用 `loopback:default`，不适用于共享宿主。

启动器在 macOS 用 LaunchAgent、在 Linux 用 systemd 用户服务运行同一前台入口。它只枚举 DSH 配置，多个配置必须指定目标。`--status` 和 `--watch` 复用 DSH doctor 区分源码链接与宿主实际活动。`--uninstall` 仅在源码链接和备份重建的配置完全匹配时恢复，保留数据库。

`--launch` 和 `--panel` 在源码检出中检查 Dashboard 入口资源和构建输入的修改时间。需要更新时串行构建到临时目录，验证后先发布静态资源，最后替换入口。完整预构建包无需 pnpm。`--launch` 尝试接入唯一的 DSH 配置并打开管理页。`--panel` 打开同一管理页，保持宿主配置不变。启动器在独立的本机随机端口提供 ConsoleServer，通过内部队列复用网关的工作线程、管理服务、数据库和缓存。网关令牌不能访问管理接口。仅本机用户可读的临时发现文件保存启动密钥，浏览器以一次性 45 秒票据同源换取内存中的管理令牌。兑换前，页面用不含凭据的 `?gateway=1` 替换票据。该标记仅用于刷新后展示启动指引。会话失效或主动断开时也可从菜单 7 或 `--panel` 重新打开。顶部抽屉只读取汇总活动。独立控制台与 AstrBot 的入口保持不变。

Runtime 的 `accept_user` 仅对有稳定事件编号、明确标记为 private 且主体、说话人均与单用户网关所有者相同的新私聊保留说话人编号。群聊与未确认身份沿用原先的空编号。既有 Source 不回填，重放不改写原始证据。抽取描述的对象可能不同于说话人，召回仍须经过披露规则。

`adapters/loopback/runtime.py` 组装现有 Store、Buffer、RecallService 和 StatusService；`adapters/loopback/server.py` 负责本机 HTTP、令牌验证、请求映射及资源关闭。`scripts/serve.py` 只负责解析命令行并保留原来的启动方式（`python scripts/serve.py --data-dir <dir>`）。这属于宿主传输与组合根，不属于 core 规则或 services 用例；不依赖 AstrBot SDK。真实入口另在 `adapters/loopback/runtime_ingress.py` 组合进程内 AgentRuntime：用户消息经 HostGateway 生成 RuntimeInput，Source 仍由现有 `/capture` 的 Buffer 路径唯一保存，助手消息沿用同一捕获与 reply_to 关联。

此入口的 `/capture` 保存 Source 并排队，`/recall` 读取已有 Artifact；`/extract/plan` 返回就绪话题的可执行 ChatRequest（无任务返回 204），`/extract/commit` 只接受同一进程发出的任务编号和对应来源 ID，以既有验证和 CAS 提交流水线写入；错误模型输出保留排队数据供重试，重复或未知任务返回 409。正在补偿的写入保持任务状态并返回 503，不在 GET 计划请求中偷偷写入；任务仅保存在本机进程内，进程重启后旧编号失效，宿主须重新取计划。契约检查用本地捕获的消息做真正的提交，不会消费无关主题的任务；未抽取的召回仍标为未完成，不宣称已验证。`/recall` 的每次请求预算与命中上限只可在服务默认上限之内收紧，不修改共享服务配置；HTTP 错误不向调用方回显底层异常文本；无认证的健康检查不暴露本地数据库路径。新建数据目录使用仅所有者权限，运行时令牌元数据以仅所有者权限原子替换；调用方仍需保证传入的既有数据目录本身私有。数据格式、公开配置和端点路径不变。

回环 HTTP 入站由 `adapters/loopback/server.py` 和 `bounded_io.py` 处理，保留本机绑定与 Bearer 校验；request/event ID 只用于关联或去重，不是鉴权凭据。对已认证的 POST，要求单个有效 `Content-Length`，不接受分块传输；按编码后的 JSON 请求体字节数限制 `/extract/commit` 为 8 MiB，其他 POST 为 4 MiB。接收请求头总期限为 2 秒、请求体总读取期限为 5 秒：缺少长度返回 411，非法长度/JSON 或提前断流返回 400，超限返回 413，读取超时返回 408；错误不回显正文或令牌，未读完的连接关闭。未认证请求仍先返回 401；无数据格式或公开配置变更。合法请求超过上限会被拒绝，宿主必须按既有失败路径处理而不是静默当作已保存。服务仍串行执行记忆操作，限时防止永久阻塞，不保证半截请求期间后续请求立即得到服务。

健康检查与生命周期：`/healthz` 的 `app_version` 读取 `metadata.yaml`，`runtime_gate_enabled` 反映本次启动的生效配置，并附 `pid`、`ready`、`started_at`；`version` 保留为产品版本，协议版本仍由 `host_contract` 与 `runtime_contract` 表达。正常退出（Ctrl+C 及 POSIX 上的 SIGTERM）会删除本次进程发布的 `runtime.json`，且仅当文件仍是本进程写入的端口与令牌；Windows 不投递 SIGTERM 处理器，该文件保留到下一次启动覆盖。

启动器的 `--doctor` 读取本机健康状态，分别报告运行版本、门控和协议。明确的运行时协议冲突会在请求受保护的状态前终止。离线 `scripts/check_upgrade.py` 只校验发布 ZIP、校验文件和用户指定的已安装程序定义，不读取发现文件、数据库或运行配置。

离线切换工具 `scripts/offline_upgrade.py` 与两个打包器共用 `scripts/release_layout.py` 的程序边界。它仅接受显式指定的解压目录，在确认停机后暂存已校验的 ZIP 内容，复核新旧文件，保留程序备份和校验记录，再通过同级目录重命名切换。回退复核备份和当前程序后恢复最近的旧程序。程序切换不涉及数据库、宿主配置和服务启停。

回环契约与主体自证：`adapters/loopback/contract.py` 是运行时的唯一契约来源（版本、能力列表与路由表），同目录 `contract.json` 是给客户端与文档的镜像，测试保证两者一致；`/healthz` 返回 `contract`（`version`/`min`/`max`）、`capabilities` 与 `subject_fingerprint`（`sha256(owner_umo)` 前 12 位，不可逆）。客户端可据此做区间协商，并用错误的 subject 自检，发现“字段写错却仍返回 200”的对齐失误。DSH 客户端目前仍以 `host_contract` 相等作为回退，区间协商与类型生成留待后续。

认证的 `GET /platforms` 可从 `/healthz.capabilities` 的 `platforms` 发现。它直接读取本次进程的内存计数与队列深度。响应包含 `since`（启动时间）、`gateway.ready`、`gateway.queue` 和 `platforms` 列表。没有活动时列表为空。网关令牌由不同宿主共享，无法据此鉴别个人，因此 `relationship` 固定返回 `{"available":false,"reason":"shared_subject"}`。

业务请求可在 `X-SeekMemory-Platform` 头声明 `dsh`、`astrbot`、`qq` 等已知标签，见 [platforms.py](../../../../adapters/loopback/platforms.py)。缺失、重复、未知标签归入 `other`。标签只用于计数，不证明身份或连接状态。DSH 客户端报告 `dsh`，独立 AstrBot 进程内部活动不会自动进入回环计数。每行提供 `platform`、业务请求数 `requests`、HTTP 错误数 `errors`、最近 HTTP 状态 `last_status`、最近响应时间 `last_seen_at`（时间均为 Unix 秒）。`health` 为最近业务响应的 `ok` 或 `error`，不能判断在线。成功捕获（含用户输入、助手回复）、召回、交付记录、宿主报错记录和抽取提交的请求数分别为 `captures`、`recalls`、`deliveries`、`host_errors`、`extractions`。只统计认证通过的已知业务路由，排除健康、状态、平台探针。重试按请求计，重启清零，不代表去重消息数、实际送达量或计费。

网关执行模型：HTTP 处理线程只做鉴权、限额、解析与入队；记忆服务由单一 worker 线程持有，SQLite 连接与 Cache 因此保持单线程归属。`/healthz`、`/status` 不进入业务队列：`/healthz` 由内存中的启动信息与计数直接应答，`/status` 返回 worker 最近一次刷新的快照（可能略滞后于最后一次写入）。业务队列有界（默认 8，可用启动配置 `gateway_queue_size` 调整），满时返回 `429 queue_full` 并带 `Retry-After`；等待超过 30 秒返回 `503 job_timeout`。每个响应带 `x-request-id`（调用方提供合法值时回显，否则生成），`/healthz` 暴露请求计数、状态码分布、队列深度与最慢耗时；访问日志只记录路由、状态码、耗时与请求 ID，不含正文、令牌或会话标识。这不是多进程或多实例保证，也不提供跨重启队列。

运行时事件边界：`accept_user` 忽略未知字段并计入 `/status` 的 `runtime_ingress.ignored_fields`，不再整条拒绝；非对象 JSON 返回 `400 invalid_body`；`record_delivery` 的字段类型错误返回 `400 invalid_runtime_reply`，不再落到 500；`action_result` 因未接入动作账本明确返回 `501 not_implemented`。所有错误体为 `{"error": "<code>"}`，不含正文或令牌。

入站信任边界比 HostGateway 窄：回环监听器只核实本次启动的 Bearer 令牌，不证明远程身份；宿主适配器（进程内 AstrBot 与独立的 DSH 客户端）负责把已核实的平台身份映射为宿主事实。`HostGateway.project()` 仅把宿主事实映射为 RuntimeInput；会话 ID、`subject_key`、消息 ID 或事件 ID 都不能替代令牌，也不能证明调用方身份。体积与接收时限归回环 HTTP 适配器；提示词信任归 #165，披露归 RecallService，调度归 AgentRuntime。已认证的异常本机调用方仍可能占用单线程服务直至有界的接收期限；该期限不约束业务执行。

4／8 MiB 是试行传输限额，不是实测生产流量分位数。按实际 DSH `KernelClient` 的 JSON 序列化计算的字节样例（合成内容，**不是生产流量**）：2.5 万汉字 `/capture` 为 75,077 字节，140 万汉字为 4,200,103 字节，超过 4 MiB 限额；20 万空格 `/extract/commit` 为 200,050 字节，1900 汉字 `/persona` 为 5,744 字节。宣称试行限额适用于生产前，还需以仅含路由级字节数和耗时、**不含正文／令牌／身份编号**的方式测量真实宿主请求分布及慢请求频率。真实监听器的 DSH 契约测试确认：被拒绝的捕获不被当成已保存、不进入抽取队列，后续正常消息仍成功；未读取的上传被提前关闭时，DSH 客户端可能收到 HTTP 413，也可能收到连接重置（`kernel_down`），宿主不能假定一定能看到 413；这不证明生产兼容，也不覆盖独立验证服务。

本机服务按**单一逻辑主体、多宿主客户端**运行：`owner_umo`（默认 `loopback:default`）是统一主体键，不是某个平台的会话 ID。共享同一数据目录的各平台必须提交相同的稳定 `subject_key`（DSH 设置 `subjectMode=fixed`、`subjectKey=<owner_umo>`）；多个客户端可共同写入、拉取任务、召回并读取同一份共享 Persona。缺省主体键继续沿用旧版 owner；显式传入不同的键，在捕获、召回、人格读取和任务派发前返回 `403 subject_mismatch`。这不保证独立 AstrBot 进程与本机服务共用 SQLite 时的实时缓存一致性，也**不是多租户隔离**：若旧数据库曾混存多个主体，启用前须先审计并拆分；不会默默给来源不明的旧 Artifact 重新归属。不改变磁盘格式或配置键；回滚此校验会重新开放跨主体读取。对真实服务运行 DSH 契约/冒烟脚本时传入 `--subject <owner_umo>`，mock 的原默认值不变。详见 #198。

## DSH 协议桥

DSH 的 RuntimeBridge 复用 KernelClient 的本机认证连接。服务在 healthz 声明 runtime_contract: 1 后，桥接器通过 POST /runtime/events 传递输入、回复、交付、错误及动作执行结果，通过 POST /runtime/context 获取 MemoryContext。公共字段以 app/runtime/contracts/ 为准，共享非空样例同时由 Python 和 Node 测试校验。消息时间按已知毫秒或带时区字符串转为 epoch 秒；未知时间为 0，不猜历史时区。

subject_key 表示稳定记忆归属，session_id 表示本轮运行会话，二者不混用。pre-step 只在消息 ID 匹配时使用对应的 Source 回执与事件时间；服务的 runtime_gate_enabled 明确开启后，才把其 RunDecision 映射为宿主放行或拒绝，不实现第二套注意力策略。

DSH 当前只在 `session/event` 异步捕获用户与助手消息，并在 `agent/pre-step` 修改模型前决策；这两个位置不能阻止模型运行后已准备交付的旧回复。现有 `runtime_contract=1` 无跨进程 run handle/发送前有效性检查，loopback 健康检查报告本次启动的生效门控（生产组装仍默认关闭）；因此尚未提供 DSH 普通回复的旧消息抑制。若需跨进程控制，须另行审定宿主可控的最终发送入口、lane 身份及线协议/回退语义，不能把捕获成功当作发送取消。

旧服务或不支持此运行时协议的服务沿用 capture/recall。运行时写请求一旦发出，即使失败或超时，也不再补发 legacy capture，避免重复保存。普通 assistant/message 只映射为 record_reply，没有发送完成证明时不调用 record_delivery。桥接器不新增模型循环、调度器、主动发送或工具执行能力；真实 `scripts/serve.py` 现支持 runtime 接收与上下文，但 `runtime_gate_enabled=false`，会话决策仅保存在进程内，重启不承诺恢复。运行时上下文仍复用 RecallService 的披露及预算，DSH 传入显式 `budget_chars` 和 `k`；宿主不能从错误主体读取或写入。`/runtime/context` 与旧 `/recall` 只接受布尔型的显式 `private`，错误类型在披露前返回 400；字段缺失仍分别默认非私聊与私聊，不改变原有兼容行为。

DSH 每个宿主上下文只注册一次；卸载会撤销钩子、取消桥接请求并清空上下文缓存，迟到的响应不再注入。Node 集成测试覆盖真实 `scripts/serve.py` 记忆入口及其 AgentRuntime 路径。

## AstrBot 私聊中的单轮语气请求

默认的 `observe` 与历史值 `enforce` 允许在私聊社交场景下提供本轮语气建议。`off` 同时跳过维护和语气调节。关系 Artifact 不进入 Recall 或管理目录。

在允许召回的 AstrBot 私聊中，用户可以直接说“早安”“我回来啦”“好久不见，最近怎么样？”“谢谢你”或“明天见”。[RelationshipExpressionService](../../../../services/relationship_expression.py) 只识别完整的中文问候、归来、邀聊、致谢、道别和明确的语气请求（如“按我们的关系和我聊聊”）。混合问题、引用、拒绝、纠错和情绪求助保持原有处理。普通回复的 `inject_memory` 最多追加一条固定的温和、轻松或克制提示，仅供本轮使用，不能覆盖人格、事实、隐私或权限。

单纯问候或归来时省去反复的自我介绍和客服套话。明确道别时简短收尾，致谢时回应谢意，到家或下班时用一句陈述句关照，也支持“我刚到家”“终于下班了”等完整短句。上述场景不追问，也不要求用户继续聊天。邀聊保留开放的回应。

服务要求最终记忆块含可信的有效人格，且未声明固定语气。它读取本人活动 V2 关系版本，核对至多 128 条来源均在当前私聊，按存档策略重放已核验事件并比对快照，随后以当前时刻重新计算衰减。证据不足、跨会话、读取失败、召回降级或预算不足时，保留原有请求。提示不含分数、标识、消息或关系证据，不加入召回记录，不写状态，不控制回复资格。模拟宿主测试只能验证送入模型的指令，不能证明实际语气。

如果同一私聊已有记忆块，用户以“只回答数字”等明确要求结束问题或计算任务，插件可以在现有表达预算内优先提示按数字格式作答，略去寒暄。此时不读取关系投影。该格式提示不包含题目、答案或关系证据，不执行计算，也不修改记忆块、授权和披露限制。短句识别排除常见引语、转述和翻译请求。关闭关系表达、召回降级、群聊或预算不足时不追加。

## AstrBot 跨天续聊

当本人在同一标准私聊中说“我明天要面试”，次日主动说“我回来了”或“我们接着聊吧”，[continuity.py](../../../../services/continuity.py) 可给本轮模型追加一条温和询问进展的提示。仅识别整句第一人称的面试、考试、答辩、比赛、搬家、入职或演出计划。按 UTC+8 计算跨日，计划需已到所说日期，普通问候间隔 8 至 72 小时。明确说“继续聊上周的事”时只匹配上一自然周（周一至周日）提到的计划，最短间隔仍为 8 小时。无需开启主动发言，不安排发送。收到问候时先回应，再点明先前的主题，例如“之前说的搬家怎么样了？”不预设事情已经完成。明确要求继续聊时直接接上话题，用户表示延期后放弃续聊。

同一轮的语气和是否提起计划共用一次已核验的关系回放。普通问候时，温和语气下只邀请对方自选是否展开，克制语气下不主动提起旧计划。关系不明或未启用时沿用普通续聊规则。关系不决定是否回复，也不会阻止用户自己提出续聊。

主动点名“接着聊上周的面试”或“上周说的搬家，咱们接着聊吧”可以越过无关的日常对话、寒暄和别的事项。明确说“接着聊上个月的搬家”时，按北京时间检查上一自然月（含跨年），其余点名请求按上一自然周处理。同一事项需要唯一的计划起点。另一份同名计划、无法解释的同主题转述或阶段倒退都会阻止提示。普通寒暄不会延长回顾时间。用户已收尾、拒绝、要求保密或遗忘的内容不会再提示。带感受的计划只接续点名的主题，不回顾当时的心情。没有点名且窗口内出现不同计划时，不猜测用户所指。用户说“换个话题”“这件事翻篇了”等会停止自动接续。如果助手已在跨日后或至少八小时后就该主题提问或邀请过，后续寒暄也不会再触发同一提示。

普通问候会按计划类型选用不同问法。上一条本人消息若是“我明天要面试，有点紧张”这类明确计划加简短感受，到了约定日期后的问候用陈述句明确提到计划，邀请对方自选是否聊这件事，不追问结果。支持“我明天要参加比赛，心里有点紧张”等整句说法。单独的本人感受也可以影响下一次问候。比如“我今天有点累”之后留出倾听空间，“我今天很开心”之后邀请分享。仅匹配少量完整短句，既不复述情绪，也不猜测当前感受。

感受本身只用于跨日问候，计划仍受 8 至 72 小时限制，单独感受限 8 至 36 小时。中间有新的用户消息时不再沿用，也不会因明确要求回顾上周而延长。不增加情绪档案或持久化字段，不改变主动发言和回复资格。

点名时，私聊可以承接本人随后确认的准备、进行和等待消息阶段。等待只适用于面试、考试、答辩和比赛。还可以接续练琴、画画、练字、学车、学英语、跑步、游泳和读书的意愿、开始、坚持、暂停和重启记录。每一步都要核对本人原话和披露权限。只用固定措辞描述当时的阶段，不推算时长、不假定成败，也不自动发起打卡。用户附加“先听我说”等要求时只表达倾听，不回述进展。

点名回顾时，等待中的事项先提起上次仍在等消息，再留给本人说明后来如何。长期目标须先有开始或坚持的依据，才承接本人明确说出的暂停。暂停时不催促、不追问原因；只有本人明确说重新开始后才接续重启状态。不能由目标推断具体作品、成果或持续时长。

本人点名回顾暂停的目标时，可顺带提到暂停前紧邻的一次明确进展（坚持或重新开始）。不复述时长、不统计停过几次、不推测原因。要求只听时，两步都不复述。

在有开始依据的前提下，“我最近一直在练琴”可以承接坚持阶段。“我把练琴先放下了”表示临时暂停，单说“放下了”不确定。只有在暂停之后，“我又把练琴捡起来了”才算重新开始。重启时只问当时的感受。

仅在允许召回与记忆、开启 Source 召回且未降级时，普通问候和未点名续聊仍只看最近 48 条，受 `source_recall_max_candidates` 限制。点名回顾按每页最多 48 条本人消息核对，自指定自然周或月起至当前输入共计最多 8192 条记录。配置值不超过 48 时保留原先的收窄行为，达到该值即放弃。当前问候须与刚保存的最新本人输入绑定。遇到撤销、拒绝、已结束或不明的同主题消息时放弃续聊。未点名时，先前的归来问候也会阻止重复提示。已有历史证据关联的事项要求所有关联项均为本轮已全文披露的初版有效记忆，避免从原始消息恢复遗忘或改写的内容。提示来自固定主题，不复制消息，不写记忆。证据读取失败或字符预算不足时不加提示。

## 明确接口及宿主依赖

`adapters/domain.py` 导出不依赖 SDK 的共享人格文件及关系适配，`adapters/ports.py` 复用应用协议。`adapters/astrbot/domain.py` 导出 AstrBot 集成入口，有意依赖其 SDK；不依赖 SDK 的事件、运行时、时间、动作及上下文映射仍可从各自原文件导入。`adapters/astrbot/ports.py` 声明有限的 `HookHost`、`ProviderHost` 和 `MessageHost` 视图。

钩子和注意力不再转发任意未知属性，`_bindings` 明确提供有文档和类型的宿主能力视图；独立测试转接可在本地绑定相同字段。宿主仍唯一持有就绪状态、服务、仓储及运行审计清理时间戳。钩子内部工具关联与宿主资源所有权分开。

| 文件 | 职责及副作用 | 逻辑复杂度及耦合 |
|---|---|---|
| `astrbot/plugin.py` | 按依赖顺序构造资源，按生命周期顺序关闭 | 高：组装根，不实现记忆算法 |
| `astrbot/hooks.py`、`attention.py` | 映射回调并应用既有运行时、权限及交互决策 | 中至高：有限有类型宿主视图，不任意转发 |
| `astrbot/registration.py` | 稳定回调模块、名称、优先级及顺序 | 低：仅 SDK 注册，旧 hooks 导入保留别名 |
| `astrbot/events.py`、`runtime.py` | 事件、回执及附加关联映射 | 中：不导入 SDK 事件类型或实现持久化规则 |
| `astrbot/actions.py`、`model.py`、`context.py` | 宿主发送、提供方调用及明确上下文记录转发 | 低：注入的窄宿主能力 |
| `astrbot/time.py`、`topics.py` | 既有 UTC+8 写读视图及原始消息支持的话题候选 | 中：转换及队列视图，不添加时间规则 |
| `persona_packs.py`、`relationship_policy.py` | 人工本地文件及已验证关系视图 | 中：格式及访问规则仍由原职责文件管理 |

`tests/test_adapter_interface_contract.py` 保护共享导出及协议；运行时插件测试保护有限依赖及回调身份、顺序。既有宿主生命周期、取消、上下文、动作及时间钩子检查仍需执行。UTC+8 实现以移除说明字符串后的语法树比较，确认逻辑不变。管理路由、Node 及前端实现不在结构整理范围内。

后台 RunContext 使用的已观察机器人身份归宿主持有。仅用于回调的工具尝试归 AstrBotHooks 管理，资源清理后清空，避免重启后将旧工具回执交给新执行器完成。宿主生命周期回归覆盖身份捕获、停止清理及重启。

已提交编号的缓存补偿通过 `app.CacheRepairs` 共享；组装根将同一实例注入检查点、抽取、上下文及维护写入协调器。业务计划仍归各用例，按所有者计数避免无关补偿混入检查点待处理总数。

## 私聊陪伴状态与帮助

在本人私聊中发送“查看陪伴状态”可同时查看好感度和最近 7 天的使用情况。也可以分别发送“查看我的好感度”“查看我的使用情况”，或发送“记忆帮助”查看纠错、来源、遗忘与恢复示例。宿主负责检查私聊路由、权限、重复事件和投递。[PrivateStatus](../../../../services/private_status.py) 再次核对原始命令、说话人和会话，生成固定格式的回复。查询本身不会修改记忆或调用生成模型。

好感度按熟悉、信任、亲切、紧张、稳定与可信六个维度描述相处状态。复用本次私聊的 V2 证据核验和时间衰减。没有可靠快照、证据少于两条、可信度低于 0.5 或混有其他会话时不显示判断。该状态不会改变回复资格。

使用情况按宿主时区统计含今天的最近 7 个自然日，最多检查 200 条会话记录，达到截断条件会明确说明。只计入时间明确的本人输入，排除本次查询和助手发言，不汇总其他会话或估计模型费用。

## 管理端的陪伴概览

管理员登录后可读取 AstrBot 的 `GET /manage/status`。此入口不接受查询参数，不能选择其他说话人。仅当引擎就绪、`owner_umo` 指向标准主人私聊且允许召回与记忆时，返回可选的 `companion` 字段。独立控制台及旧版本可以省略此字段。该字段不包含原始消息、会话标识、用户标识或记忆编号。读取不会生成消息、修改关系或调用模型。

- `relationship` 与私聊使用同一核验流程。状态为 `available` 时提供六维文字描述及核验条数。关闭时为 `disabled`，证据不足时为 `insufficient`，后两种情况下维度和条数为空。
- `usage` 统计北京时间最近七个自然日的本人输入与活跃天数。最多检查 200 条记录，`truncated` 标记是否截断，统计不可用时返回空值。
- `platforms` 是本次进程启动以来各平台的汇总活动。仅提供平台显示名、已接收输入数、管理回复尝试数、失败数和最后活动时间（Unix 秒）。不能据此判断在线状态。

## AstrBot 首次绑定主人

`GET /manage/status` 的可选字段 `ownerBindingAvailable` 仅在当前宿主支持绑定、引擎就绪且尚未配置主人时为真。管理员在“系统 → 运行与任务”按引导操作。本人私聊发送“绑定主人”，在 5 分钟内输入收到的 8 位数字并确认。旧版宿主保留手动配置说明。独立控制台与网关不提供绑定操作。

已登录的 AstrBot 管理员通过 `POST /manage/bindOwner` 提交仅含字符串 `code` 的 JSON 对象，保留开头的零。正文最多 256 字节，不接受查询参数、用户编号或会话标识。有效绑定写入现有 `owner_umo`，不会覆盖已配置的主人。成功响应只含 `bound` 与 `reloadRequired`，后者为真时按提示重载插件。表单在提交时清空输入，错误提示不回显绑定码。

每个插件实例最多暂存 64 个私聊的待确认码，15 秒内重复申请不再发送。再次领码会替换旧码，只有成功发送的码可供确认。重启插件或成功绑定会清空全部待确认码。保存失败时恢复原配置和权限。回退旧版时保留已写入的 `owner_umo`。

## QQ 官方机器人、Telegram 与微信私聊

在 AstrBot 启用对应适配器后，用本人账号私聊机器人发送“记忆帮助”或 `/sm`。微信可直接发下表的中文短语，不需要斜杠。短命令也接受空格形式，例如 `/sm status`。只匹配完整指令，附加参数、转述和带有其他机器人用户名的命令不会触发管理操作。

| 私聊短语 | 斜杠命令 | 用途 |
| --- | --- | --- |
| 记忆帮助 | `/sm_help` | 获取用法示例 |
| 绑定主人 | `/sm_bind` | 请求管理员确认的短期绑定码 |
| 收发验收 | `/sm_check` | 绑定后验证当前私聊的收发链路 |
| 陪伴状态 | `/sm_status` | 查看当前平台和本次私聊的陪伴状态 |
| 好感度 | `/sm_affinity` | 查看相处状态 |
| 使用情况 | `/sm_usage` | 查看最近七天使用情况 |
| 我的记忆 | `/sm_list` | 列出当前私聊可披露的事实 |
| 记忆体检 | `/sm_quality` | 主人只读排查重复、冲突与证据问题 |
| 记忆变迁 | `/sm_timeline` | 主人按发言日期核对过期、偏好变化、跨日差异和近似表述 |
| 记忆治理、治理记录 | — | 主人在[私聊中预览、核实、确认和恢复](services.md#主人逐条确认治理) |
| 平台状态 | `/sm_platforms` | 仅主人可查看本次运行的活动摘要 |

适配器按 [AstrBot 的会话定义](https://github.com/AstrBotDevs/AstrBot/blob/16734c67a0ce2eab622fe8ec8c12a0f3a460c443/astrbot/core/platform/message_session.py) 区分实例 ID 和平台类型。QQ 官方的 `qq_official`、`qq_official_webhook`，Telegram 的 `telegram`，微信的 `weixin_oc` 和 `weixin_official_account` 均复用原有会话。私聊会核对实例、会话、发送者和可用的原始平台字段。信息冲突时跳过观察与召回。更换实例或账号后不会自动合并身份。记忆管理命令别名保留输入原文，遗忘、恢复仍需明确的确认指令与版本编号。

管理回复优先使用原事件，保留 QQ 消息引用和微信被动回复上下文。发送失败不会切换到另一条路由重试。[微信公众号适配器](https://github.com/AstrBotDevs/AstrBot/blob/16734c67a0ce2eab622fe8ec8c12a0f3a460c443/astrbot/core/platform/sources/weixin_official_account/weixin_offacc_adapter.py) 不支持按会话主动发送，插件不会为它安排主动关心。其他平台的送达仍受宿主权限、平台时限和主动消息配额约束。

### 私聊收发验收

绑定主人后，在有记忆与召回权限的私聊发送“收发验收”或 `/sm_check`。看到回执后，5 分钟内在同一私聊原样回复“确认收到”加空格和回执中的 6 位数字，也可发 `/sm_ack` 加空格和数字。保留开头的零。主人验收必须在已绑定的主人私聊完成。6 位回执码仅在聊天中使用，管理页绑定时使用的是另一份 8 位码。

已登录管理员可通过 AstrBot 的 `GET /manage/status` 查看可选的 `platformChecks` 与 `ownerCheck`。前者按平台汇总最近 5 分钟，后者只展示当前主人最近一次验收，过期后省略。每项仅含平台显示名 `name`、最近尝试的 Unix 秒数 `lastAttempt` 和三个计数。

- `attempted` 表示开始通过原事件发送回执。缺少原事件发送能力时不会换路由发送。
- `accepted` 表示 SDK 调用正常返回且没有明确返回 `False`。返回 `None` 或仅缓存回复也可能计入，不能证明终端收到。
- `confirmed` 表示本人返回有效回执码。它只证明这次私聊回执得到确认，不能推断持续在线或支持主动发送。确认后的提示不重复计数。

回执的最后一行可直接复制。误贴整段新旧回执、带成对引号或反引号的口令，以及手机输入的全角数字、中文冒号、全角空格或分组数字等纯数字回执格式不会写入记忆，也不会确认送达。请按原提示使用普通空格和 6 位半角数字，在有效期内重新回复。带有其他正文的普通消息仍按对话处理。

同一私聊 15 秒内不重复发码。新验收取代旧码，连续 3 次错误后须重新发起。每个实例最多保留 256 次尝试，读写时清理过期项，插件重启即清空。SeekMemory 仅在内存中核对会话、事件和回执码的摘要。这些验收消息不写入记忆、动作台账或模型请求。宿主及聊天平台遵循各自的消息保留规则。

### 本地验证平台收发

在安装了开发依赖和 AstrBot 4.30.5 的隔离环境中运行 `python -m benchmarks.platform_transport`。加 `--repo <源码目录>` 可在另一份完整源码上运行相同测试。测试使用临时配置和数据库、合成事件及本机回环 HTTP 服务。QQ 两种接入都要求保留原消息编号并使用纯文本，避免依赖 Markdown 权限。Telegram 和微信个人号使用本机模拟的服务端，微信公众号检查被动回复缓存。每条路径都验证私聊领码、管理页绑定、收发验收及本人确认。测试不使用真实账号，线上送达需在接入后按向导确认。

跨版本对比时，用同一工作区的 `benchmarks.platform_transport` 分别传入两次 `--repo`，每次指定一个目标目录。目标提供宿主夹具，评测使用当前工作区的同一份测试脚本。确认 `evaluator_sha256` 和场景编号相同再比较。五条正常收发路径都会在有效回执前分别发送带中文冒号和引号的模拟回执，检查它不会写入记忆或改变验收状态。

状态页在未绑定时检查默认模型，绑定后按主人私聊查询有效模型。若查询期间发生绑定，刷新页面可重新检查。模型检查只读取配置，不发送提示词。

### 主人私聊查看记忆变迁

发送“记忆变迁”、`/sm_timeline` 或 `/sm timeline`。命令只在已绑定且允许记忆和召回的主人私聊生效。原事件回复列出各类数量及最近的 3 组提示。发言日期采用北京时间，截止日沿用宿主日历。有效条目的编号可用于“查看记忆来源 #编号”，过期项只展示日期。

管理页通过已授权的 `GET /manage/records` 读取可选的 `lifecycle`。报告不可用时仍能查看原记忆库和独立的体检报告。时间线不提供遗忘、裁决或合并权限。
