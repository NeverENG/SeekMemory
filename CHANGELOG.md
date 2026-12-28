# 变更记录

## Unreleased

## 0.8.0 — 2026-12-28

### 中文
- 延迟回复与主动关心在审计失败后只补写未完成的阶段。即使旧回执已经轮换，也能在原始消息或队列暂不可写时恢复审计，无需迁移。
- 私聊纠错区分曾任职业和现职、出生地和籍贯。含糊的“我叫某人做事”不再自动改名或连带覆盖派生记忆。旧修订仍可撤销，无需迁移。
- Gateway 常驻窗口满后可转存已结清的会话，回流时恢复原游标。运行时回执采用更紧凑的临时格式，不改已有数据。
- Gateway 能确认无事件编号的输入和跨越去重窗口的延迟送达。未确认游标满额时先拒绝新输入，确认后再恢复接收。不同会话复用同一运行编号时分别保存助手回复与交付审计。启动时自动替换审计唯一索引，保留原记录。升级前请备份，跨会话重号后无法直接恢复旧的全局唯一约束。
- 私聊点名续聊上周或上个月的求职、搬家和朋友矛盾时，能接上本人后来提到的进展，要求先听时不追问。无需迁移数据或更改配置。
- 私聊更正姓名、职业或籍贯时，可一并修订证据完整的直接派生事实，支持整组撤销。无须迁移，需要撤销请在回退旧版前操作。
- 记忆体检能发现有各自原文支持的同义资料和偏好，仍需本人确认去重。无须修改配置。
- 私聊里点名续聊上周或上个月的自定义项目时，可以接上本人明确说过的进展，例如初稿、测试或等待反馈。无需更改配置或迁移数据。
- 开启现有运行时门控后，AstrBot 私聊支持“暂停回复”和“继续回答”。标准非流式回复在宿主装饰阶段可让位给新消息，已开始发送的内容不截断。默认关闭，无需迁移数据。
- 修复私聊取消指令在入缓冲前失效的问题。运行时门控开启后，Telegram 和 QQ 官 Bot 私聊可按平台回执记录完整流式回复。缺少可核对回执的适配器优先使用普通发送。无需迁移数据或调整配置。
- 开启运行时门控后，AstrBot 普通私聊流式回复能在新消息、暂停或取消时停止后续输出。已交给平台的部分保留，中断后不把整段回复记成已发送。
- 修复私聊记忆恢复后不能再更正，以及同类事实并存时指定旧值更正后无法整组撤销的问题。更正会预留撤销所需的证据空间。含糊的姓名、籍贯或职业说法需要明确字段。无需迁移数据或修改配置。
- 本人私聊更正姓名、职业或籍贯时，可同时修订并整组撤销最多八条多层派生事实。路径不唯一或证据缺失时整组不改。无需迁移，旧的直接关联更正仍可撤销。需要撤销多层更正时请先撤销再回退版本。
- 私聊撤销只核对已提交的最近同字段更正。目标已被遗忘或恢复时不再误改更早的事实及派生记忆。含糊称谓、未来或曾任职业、并列选项和复合陈述需要澄清。原始记录、历史版本和配置不变。
- 私聊回顾上周或上个月的项目时，避免把后来的进展说成当时的情况。加强停提与清空记忆请求对续聊的阻断，并区分反馈的给予者、接收者和其他项目。仅修改提示判断，不改变已存数据或遗忘流程。
- 私聊续聊时，能识别省略项目名的撤稿、终止、收到反馈与不再提及请求，避免沿用旧进度追问。仅影响续聊提示，不删除已存记录。
- 本人私聊可询问上周或上个月的项目聊到哪里。识别部分他人反馈、其他项目结项与假设撤稿的说法，减少误停续聊。只调整提示，不修改历史记录。
- 已完成回执按容量轮换，过期重投可能再次生效。未完成写入与会话游标保留。Gateway 重复转存同一会话时可复用旧空间。
- 数据库快照校验后仅发布到全新路径，目标或 SQLite 日志已存在时保留原文件。离线预检比较迁移脚本，跨迁移版本升级或回退需额外确认。程序回退不会恢复数据库。
- 修复 Telegram、QQ 官 Bot 和 Webhook 私聊流式回复因首尾空白、工具分段、工具状态或推理展示而漏记或误确认的问题。只记录核对成功的助手正文，无需迁移数据或调整配置。

### English
- Deferred and proactive replies can retry a failed audit without rewriting evidence or queue entries, even after older receipts rotate out. No migration is needed.
- Private corrections distinguish past and current occupations and separate birthplace from ancestral origin. Ambiguous requests to another person no longer rename the speaker or their derived memories. Existing revisions remain reversible without migration.
- Gateway can park settled sessions at capacity and restore their cursors on return. Runtime receipts use a more compact scratch format without changing stored data.
- Gateway accepts delivery confirmations for inputs without event IDs and for delayed replies beyond the deduplication window. When outstanding cursors reach capacity, it rejects new inputs until confirmations free space. Sessions reusing a run ID keep separate replies and audits. Startup replaces the audit uniqueness index and preserves existing records. Back up first, as the old global constraint cannot be restored directly once sessions reuse a run ID.
- Private requests to revisit last week’s or last month’s job search, move or disagreement with a friend can now pick up later progress and respect requests to just listen. No data migration or configuration changes are needed.
- Private corrections to a name, occupation or hometown can now revise fully supported direct dependents together and undo the group. No migration is required. Undo before downgrading if needed.
- Memory reviews flag equivalent profile facts and preferences supported by their own original messages. Deduplication still requires confirmation. No configuration changes are needed.
- Private conversations can pick up user-named projects from last week or last month at an explicitly reported stage, such as a first draft, testing or waiting for feedback. No configuration change or migration is needed.
- With the existing runtime gate enabled, AstrBot private chats accept “暂停回复” to pause and “继续回答” to resume. Standard non-streaming replies can yield to newer input at result decoration. Sends already in progress continue. Off by default, with no data migration.
- Fixed a private cancellation race before buffering. With runtime gating enabled, Telegram and QQ Official private streams use platform receipts to record complete replies. Adapters without verifiable receipts request ordinary delivery. No migration or configuration changes are required.
- With the runtime gate enabled, new messages, pauses and cancellations can interrupt ordinary AstrBot private reply streams. Chunks already handed to the platform remain, and interrupted replies are not recorded as fully delivered.
- Fixed private corrections after memory restoration and group undo after selecting a fact by its previous value. Corrections reserve space for undo. Ambiguous names, origins and occupations require explicit labels. No data migration or configuration changes are needed.
- Private corrections to a name, occupation or hometown can include up to eight descendants across multiple levels, with group undo. Ambiguous paths or missing evidence block the entire change. No migration is needed. Existing direct groups still support undo. Undo nested corrections before downgrading if needed.
- Private undo checks the latest committed correction for the field. Forgetting or restoring its target cannot redirect undo to an older fact or its dependents. Ambiguous titles, future or former jobs, multiple alternatives and compound statements require clarification. Original records, versions and configuration stay intact.
- Private project recaps for last week or last month no longer backdate later milestones. More requests to stop or clear a topic suppress follow-ups, and cues distinguish feedback senders, recipients and other projects. This affects prompts only. Stored data and the forget workflow are unchanged.
- Private follow-ups avoid stale progress questions after an unnamed withdrawal, closure, response or request to drop the topic. This changes cues only and does not delete stored records.
- In private chats, ask where a project stood last week or last month. Feedback for others, a different project ending or a hypothetical withdrawal are less likely to interrupt a follow-up. Only prompts change, leaving saved history intact.
- Completed receipts rotate by size, so expired retries may take effect again. Pending writes and session cursors remain protected. Gateway can reuse space when parking the same sessions repeatedly.
- Database snapshots are verified and published only to fresh paths, preserving existing files and SQLite journals. Offline checks compare migration scripts and require separate confirmation across migration changes. Program rollback leaves the database unchanged.
- Fixed missed and incorrect delivery confirmations caused by surrounding whitespace, tool breaks, tool status messages or visible reasoning in private Telegram, QQ Official and Webhook streams. Only verified assistant answers are recorded. No migration or configuration changes are required.

## 0.7.0 — 2026-12-28

### 中文
- AstrBot 在积压时也会延后助手回复的抽取，常驻待抽取视图最多 512 条。存储故障时保留已接纳的待补写项，满额后明确报告新写入失败。无需迁移数据或更改配置。
- Gateway 现在每个进程最多保留 4096 个运行时会话。满载时创建新会话的输入或无游标交付返回 `503 session_capacity`，已有会话保留未读和游标。可在 `/status` 查看占用，无需迁移数据或调整配置。
- 本人私聊纠错不再受其他会话的同号用户干扰。仍有有效派生记忆或树关联时拒绝纠错和撤销，避免新旧事实并存。无需迁移数据或修改配置。
- 查看、遗忘和恢复私聊记忆可定位最近 120 条之外的事实。原编号和版本校验规则保留，无需迁移数据或修改配置。
- 限制进程内回执索引的临时磁盘和故障积压。满载时暂停新的后台派发，保留已接收的回执与待补写任务。无需修改数据库或配置。

### English
- AstrBot can defer assistant extraction under pressure and holds up to 512 pending turns in its live view. During storage outages it preserves queued writes and reports new write failures when full. No migration or configuration change is required.
- The Gateway now retains up to 4096 runtime sessions per process. At capacity, inputs or cursorless deliveries creating new sessions return `503 session_capacity`. Existing sessions retain unread state and cursors. Check occupancy in `/status`. No migration or configuration changes are required.
- Private corrections ignore matching speaker IDs in other chats. Corrections and undo reject active dependents or tree links to avoid inconsistent facts. No migration or configuration changes are needed.
- Private listing, forget and restore now reach facts beyond the most recent 120 candidates. Existing codes and revision checks remain valid. No migration or configuration changes are needed.
- Bounded temporary disk usage and overflow for process-local receipt indexes. Background dispatch pauses under pressure while preserving accepted receipts and pending writes. No database or configuration changes are required.

## 0.7.0-rc.4 — 2026-12-28

### 中文
- AstrBot 重复回调同一条已绑定消息时，旧回复不再误将后来的消息标为已读，也不会重复执行资料纠错和主动关心排期。
- AstrBot 接入向导会提示主人在哪个平台回复回执，并在 15 秒重试间隔结束后显示重新验收的方法。
- 修复 AstrBot 记录失败结果时遇到临时写入故障，导致迟到确认误标已读或阻塞下一次回复的问题。
- QQ 官方机器人、Telegram、微信私聊可用“陪伴状态”“我的记忆”或 `/sm` 等短命令。加强私聊身份核对并沿用原事件回复。微信公众号跳过不支持的主动关心。无需迁移会话或数据。
- AstrBot 重新包装已接纳的消息时，插件可识别近期重放，避免重复增加未读数、重排提醒或误确认新消息。
- 修复 AstrBot 重复响应重开发送、无关报错关闭当前发送的问题。失败后的迟到确认不再把消息标为已读，新一轮可重试。
- 私聊发送“取消回复”可停止待发回复及失败重试，重启后仍生效，已预约的提醒继续保留。
- 主动关心生成或暂停期间若记忆权限已撤回、话题已过期或无法核实，发送前会停下，避免发出失效的问候。
- 跨周、跨月私聊能接续“最近一直在练琴”“先放下了”“又捡起来了”等本人明确说过的进展。不会从计划、转述或没有暂停记录的片段推断重启。
- 跨天问候会提示模型先打招呼，再点明原来的计划，轻声问一句近况。私聊提醒支持“两个小时后”等中文时间。明确改期、拒绝追问或要求保密时，取消对应的提醒。复诊仍使用含蓄措辞。
- 本人私聊里提到一时的感受后，次日打招呼时可以自然接着聊。带着紧张或期待说起计划时，回访会给你选择聊不聊的空间。关系语气提示在道别、致谢和到家时更注重收尾，不追问。没有新增情绪档案，也不会主动发送。
- 私聊回访会点明曾提到的计划，给你选择是否展开的空间。“刚到家”“终于下班了”等消息会提示用简短关照收尾。带有问候的问题明确要求只回答数字时，记忆提示会提醒模型优先照办。
- 在本人私聊的跨天问候中，先回应招呼再简短询问进展。明确要求继续话题时直接续聊。新增 18 个独立模型评测场景，不改变原有计分、配置或数据格式。
- 问“我是干什么的”时可以回忆本人明确提过的在做项目。具体职业优先，单凭项目不会推断职位。无需迁移数据或修改配置。
- 管理页可以选择要保留的记忆并复制私聊预览指令。选择和复制不会修改记忆。独立控制台的连接界面改为按需加载，AstrBot 不再下载这部分代码。
- 修复生成延迟回复时关闭后台发言耗尽最后一次尝试的问题。原任务未被替换且没有旧调用并发时，重新开启或重启后仍可回复。
- 私聊取消回复后，即使发送开关随后关闭或不可用，旧回复也会标记为已中断，后续消息仍按自己的等待时间发送。
- 平台重复确认普通回复送达时，即使时钟暂时不可用，也能按首次确认时间补写记录，后来的消息仍保持未读。
- 私聊点名上周或上个月的计划时可以越过 48 条历史记录，分批核实同一会话中的进展。支持接着聊练琴、读书等长期目标。说“先听我说”可让助手只听不追问。记录不完整或超限时放弃提示，不改配置或数据库。
- Gateway 安装包新增 Windows 双击入口，默认打开管理页并保留 DSH 配置。网关自检支持严格验收和 JSON 报告。新增双包验收工具和独立跨平台测试工作流，不改数据格式或宿主配置。
- DSH 首次接入向导分别显示消息捕获和召回请求，按缺失步骤给出排查建议。只捕获模式无需一直等待召回，完整验证仍需本人确认收到回复。
- 管理页新增首次接入向导。AstrBot 依次检查运行环境、模型配置、主人绑定和私聊回执。独立网关按本轮 DSH 捕获与召回请求和用户确认验证接入，无需新增配置或迁移。
- 自定义前台让位策略报错时，提交失败的任务不再阻塞后续对话，恢复失败的任务仍可重试。
- 修复可选前台调度中重复等待的旧请求可能抢走任务恢复机会的问题。
- 前台任务撤销时只撤回自身的让位请求，避免后台回复因旧排队项再次暂停。其他仍有效的请求会保留。
- Gateway 拒绝空的 --data-dir，避免误用当前目录。用户主目录无法解析时，自检返回可操作的提示，保留 JSON 格式且不回显路径。
- 网关启动与自检现在会提示数据目录误填、数据库或锁文件类型错误。发现这些问题时，启动器会在接入 DSH 前停止。
- Gateway 自检会区分 DSH 只捕获、只召回和两者都有的情况，提示下一步操作。最近请求成功时仍会提醒此前的 HTTP 失败，退出码规则保持不变。
- 网关启动器新增只读 `--doctor` 和菜单选项 8。无需 Node.js 即可检查安装、鉴权和本次启动后的平台活动。空抽取任务按 HTTP 204 返回无正文响应。无需修改数据或配置。
- Gateway 状态查询和持续监看在 Node.js 过旧或不可用时改用 Python 只读检查。接入 DSH 前先检查版本，可用的适配器报告的故障仍会显示。
- Gateway 自检能发现管理页发现文件损坏或指向失效端口。重开管理页时会先检查已有实例，失败时给出恢复步骤，不会尝试接入 DSH 或清空记忆库。
- Gateway 忽略近期已接收事件的重投，拒绝冲突内容。送达确认需要会话和运行编号，确认已读还需携带匹配的用户消息编号。未支持的错误审计返回 501。
- 没有安装 Node.js 时，Gateway 的 `--status` 和 `--watch` 可通过 Python 查看连接、鉴权和请求队列。网关尚未启动时，持续查看会等待并自动刷新。
- 私聊点名上周或上月的长期目标时，能区分本人明确说过的暂停和重新开始。暂停时不催促恢复，要求倾听时不复述进度。
- 私聊回顾上周或上个月的目标时，能接住“我终于开始练琴了”等明确的起步经历，不把预告、转述当成实际进展。
- 跨周、跨月续聊能识别带简短感受的目标起步记录，只承接进展。本轮说想分享或有点紧张时，优先倾听。
- 私聊回顾暂停的目标时，能区分此前在坚持还是重新开始过。只听时不复述进展，也不会追问暂停原因。
- 私聊接着聊计划和长期目标时，提示助手提起上次等消息或坚持的状态，避免编造练习内容、成果和时长。
- AstrBot 交错处理连续消息时，较早回复的送达不再误标后续消息已读，也不会清除后来的“等我发完”。
- 用户要求先等一等或清空等待后，旧回复的生成超时或取消不再留下误导性的失败记录。已开始的发送仍按实际结果记录。
- 私聊点名续聊上周或上月的计划时，可接着本人后来提过的准备、进行或等待消息阶段聊，不预设结果。无需更改配置或迁移数据。
- Gateway 和本机管理页启动时直接使用回环地址，避免等待主机名解析。
- 私聊时可以点名接着聊上周的计划，中间的寒暄不再打断话题。遇到多个计划时不会随意挑一个。普通问候会结合已核验的关系和先前的回应，避免重复追问或重提已收尾的事。
- 记忆变迁会提示说法反复、回到旧偏好或近期多日一致。同日说法相左时提醒本人核对，多个喜好并存时不会猜测替代关系。保留原始记录，不会自动修改记忆。
- 管理页记忆库和主人私聊新增只读记忆变迁。发送“记忆变迁”或 `/sm_timeline` 核对偏好变化、跨日差异和近似表述。过期项只展示日期，不会自动遗忘或修改记忆。
- 管理页记忆库与主人私聊新增只读记忆体检。发送“记忆体检”或 `/sm_quality` 排查疑似重复、资料冲突和证据缺口，核实后再决定是否更正或遗忘。无需修改配置或迁移数据。
- QQ 官方机器人、Telegram 和微信的私聊验收口令独占最后一行，便于复制。误贴整段新旧回执或带引号的口令不会写入记忆，也不会确认送达。
- 手机输入的数字回执即使含全角字符、冒号或分隔空格，也不会误存为聊天记忆。送达确认仍须按原格式回复。
- 私聊可点名接着聊上个月的计划。主题多次出现、历史窗口已满、用户要求保密或已收尾时不追加续聊提示。记忆变迁能识别兴趣减弱和重新喜欢，保留原始记忆供本人核对。
- 新增离线安装包预检，可校验 Gateway 和 AstrBot 插件的 ZIP、Dashboard 资源、宿主版本及原程序定义变化，识别降级并提示人工核对。网关自检显示运行版本、门控状态和 DSH 活动排查建议。检查不安装或升级程序，无需迁移数据。
- Gateway 与 AstrBot 插件可在停机后预览并确认离线升级。工具保留原程序，切换失败时尝试恢复，也支持从最近的程序备份回退。用户配置、数据与服务保持原状，升级前仍需单独备份数据并核对兼容性。
- 首次使用可从 QQ 官方机器人、Telegram 或微信私聊领取 5 分钟绑定码，在 AstrBot 管理页确认。保存成功后沿用现有 `owner_umo` 并立即生效，已有主人保持不变。重启后未确认的码失效。无需迁移数据。
- 主人可在私聊预览同组重复或冲突事实，指定保留项，逐条核实后一次确认其余项停止召回。发送“治理记录”回看并逐条恢复。原文与旧版本保留，无需迁移。旧版不能识别批量确认，若需恢复请在回退前完成。
- QQ 官 Bot、Telegram 和微信重复投递同一条主人绑定申请时，稳定消息编号可防止已收到的绑定码被意外替换。
- 跨周或跨月接着聊准备中的计划时，会按话题选择问法，保留上一次的准备进度，减少重复追问。
- 私聊中询问个人资料或过去的约定时，AstrBot 会提示模型根据已知事实回答。没有可靠依据时，鼓励坦言记不清，减少猜测。
- 绑定后可在 QQ 官方机器人、Telegram、微信私聊发送“收发验收”或 `/sm_check`。5 分钟内回复回执里的 6 位数字与确认短语，管理页即可区分发送尝试、SDK 正常返回和本人确认。验收消息不进入记忆。
- QQ 官 Bot、Telegram 和微信私聊的「记忆帮助」在首次使用时说明主人绑定、管理员确认和收发验收步骤，旧宿主显示手动配置方式。
- 主动关心按实际送达或失败时间计算冷却和重试，避免模型超时或平台发送缓慢后马上再次打扰。
- 主动关心生成期间若话题被撤回、替换或无法核实，旧请求超时或取消不会再消耗新话题的重试机会，也不会推迟新话题。
- 主动关心排队期间若话题被替换或移除，旧任务会在模型生成前退出。新话题可在下一次扫描时接续。
- 私聊中，连用礼貌开场和回忆提问时，AstrBot 也会提示模型分清说话人。缺乏依据时提示模型直接承认记不清，减少泛泛回答。
- 询问职业时区分前职和现职，口语问法也会核对事实主体。跨会话引用私密记忆时，只有匹配主人私聊和发言人身份才可使用主人专属的披露阈值。
- 版本发布工作流现在同时验证并提供 AstrBot 插件和独立 Gateway 安装包，每个 ZIP 都附带对应的 SHA-256 校验文件。
- 长时间运行时，较早的回执元数据转入自动清理的临时文件，减少内存增长。迟到的重复回调仍可核对。临时目录不可写时保留内存副本并发出告警。
- 修复待补写的审计错误掩盖延迟回复和主动关心失败原因的问题。发送中途收到新消息时，旧发送的失败时间按结束时间记录。
- 修复后台回复让位后可能卡住的问题。关闭发言或进入安静期后，待发送的主动问候会停下。旧任务失败不会改动新任务的重试时间。
- 用户说“等我发完”后紧接着补充消息，旧的延迟回复不会重新发出。私聊取消普通等待或清空等待后再发起新话题，也不会恢复旧回复。
- 修复同一会话中延迟回复和主动关心可能误用其他运行的送达回执，或误报自身仍待补写的问题。
- 降低长时间运行时已完成回执的内存占用，保留同一实例内对迟到重复回调的识别能力。
- 用户在延迟回复发出前说“等我发完”时，停止发送旧回复。若还有失败重试，重启后也会等到两个期限都到再处理。
- 延迟回复在发送前遇到临时状态读取失败或旧交付待补写时，若能确认任务未变并保存状态，则保留本次机会，避免恢复后因尝试次数耗尽而漏回。
- 跨周、跨月续聊支持“上个月跟你说的搬家那件事，咱们接着聊聊吧”等口语表达。上次提到的准备进展按过去的情况回顾，避免猜测结果。
- AstrBot 重发已拦截的取消、静默或等待指令时，不再误停新回复或清空新提醒。需要平台提供稳定消息编号。

### English
- Repeated callbacks for the same bound AstrBot input no longer mark newer messages as read or repeat profile corrections and follow-up scheduling.
- The AstrBot setup guide now identifies the owner's chat platform and shows how to request another receipt after the 15-second retry interval.
- Fixed late AstrBot confirmations marking input read or blocking a retry when recording a failed response temporarily failed.
- QQ Official Bot, Telegram and WeChat private chats accept shortcuts such as `/sm`, `/sm_status` and `/sm_list`. The plugin verifies private routes and replies on the original event. WeChat Official Accounts skip unsupported proactive follow-ups. No session or data migration is needed.
- Recognize recent AstrBot messages replayed as new events so they cannot inflate unread counts, reschedule reminders or acknowledge newer messages.
- Prevent duplicate AstrBot responses from reopening sends and unrelated errors from closing them. Late confirmations after failure leave input unread for a new run to retry.
- Send 取消回复 in private chat to stop a pending reply and its retries across restarts while keeping scheduled reminders.
- Pending check-ins stop before delivery if memory permission is revoked or the topic expires or cannot be verified during generation or a pause.
- Private follow-ups now recognize informal first-person updates about regular practice, temporary pauses and picking a goal back up. Plans, reported speech and missing pauses do not establish a restart.
- Cross-day greetings now invite a brief question naming the earlier plan without assuming the outcome. Private reminders accept Chinese durations such as “两个小时后”. Postponing a plan, declining questions or requesting confidentiality cancels the corresponding check-in. Medical follow-ups still use discreet wording.
- A short feeling shared in private can guide a gentle welcome on a later day. For plans shared with nerves or anticipation, the reply leaves room to choose whether to talk. Relationship cues help close farewells, thanks and arrivals home without further questions. These changes create no emotion profile or proactive messages.
- Private returns can name a previous plan and leave it up to you whether to talk. Arriving home or finishing work cues a brief acknowledgment. For questions with greetings and explicit numeric output instructions, the memory prompt reminds the model to prioritize the requested format.
- Cross-day private chat cues now acknowledge a greeting before asking about a plan. Explicit requests to resume still go straight to the topic. Added 18 separate model evaluation cases without changing existing scoring, settings or stored data.
- Broad questions about your work can now recall an ongoing project you explicitly mentioned. Explicit occupations take priority. A project alone cannot establish a job title. No migration or configuration change is needed.
- Select a memory to keep and copy a private review command from the dashboard. Neither action changes records. The standalone connection screen now loads on demand so AstrBot skips its download.
- Turning off background replies during generation no longer consumes the final attempt for unchanged, uncontested work. It can resume after re-enabling replies or restarting.
- A private cancellation now marks the old reply as superseded even if the send gate subsequently closes or becomes unavailable. The next message keeps its own deadline.
- Repeated delivery confirmations can now finish pending writes during a clock outage, preserving the original confirmation time and leaving newer messages unread.
- Named weekly and monthly returns in private chats can now reach beyond 48 messages. The assistant checks the same conversation in batches, follows personal goals such as practicing an instrument or reading, and respects requests just to listen. Incomplete or oversized history suppresses the cue. No configuration or database changes are required.
- Gateway now includes a Windows launcher that opens the Dashboard without changing DSH settings. Diagnostics support strict checks and JSON reports. A new verifier exercises both archives alongside a separate cross-platform test workflow. Data formats and host settings are unchanged.
- The DSH setup wizard now tracks capture and recall separately and suggests how to check a missing step. Capture-only users can stop after capture. Full verification still requires confirming receipt of the reply.
- The dashboard now guides first-time AstrBot users through runtime checks, model setup, owner binding and private receipt confirmation. The standalone gateway uses current DSH capture and recall activity plus user confirmation. No new settings or migration are required.
- When a custom foreground yield policy fails, unsuccessful submissions no longer block later conversations and suspended tasks can retry resuming.
- Fixed a stale waiter taking over a resumed task when multiple callers waited for the same foreground work.
- Cancelling a queued task now withdraws only its own yield request. Older queued work no longer interrupts a background reply on cancellation, and other active requests remain valid.
- Gateway rejects a blank --data-dir to avoid using the working directory. Home expansion failures now produce actionable diagnostics without exposing paths or breaking JSON output.
- Gateway startup and diagnostics now explain incorrect data directory paths and unexpected database or lock file types. Startup stops before connecting DSH when these checks fail.
- Gateway diagnostics now suggest next steps for capture-only, recall-only and mixed DSH activity. Earlier HTTP failures remain visible after a successful request, with exit codes unchanged.
- The Gateway launcher adds read-only `--doctor` and menu option 8 to check installation, authentication and platform activity without requiring Node.js. Empty extraction plans now return a bodyless HTTP 204. No data or configuration changes are required.
- Gateway status and watch use read-only Python checks when Node.js is outdated or unavailable. DSH setup checks the runtime version first, and failures reported by a supported adapter remain visible.
- Gateway diagnostics detect damaged Dashboard discovery files and unavailable ports. Reopening the Dashboard checks the running instance before DSH setup and explains how to recover without clearing memory.
- Gateway suppresses recent event retries and rejects conflicting content. Delivery callbacks require session and run IDs, and read acknowledgements also need the matching user Source ID. Unsupported error recording returns 501.
- Gateway `--status` and `--watch` now use Python to report connectivity, authentication and queue activity when Node.js is missing. Live checks continue while the Gateway starts.
- Private follow-ups about a named goal from last week or month can distinguish an explicit pause from a restart. Pauses do not prompt pressure to resume, and listening requests skip the recap.
- Private follow-ups about last week or last month now recognize explicit first steps while excluding future plans and reported speech as evidence of progress.
- Weekly and monthly follow-ups recognize a goal start alongside a brief feeling without repeating the past emotion. Current requests to share or expressions of nervousness favor listening.
- Private follow-ups on paused goals now distinguish prior effort from a restart. Listening requests omit progress details, and the cue avoids asking why the user paused.
- Private follow-ups now prompt the assistant to recall the last reported wait or ongoing effort without inventing practice details, achievements or duration.
- When AstrBot interleaves messages, delivering an earlier reply no longer marks later input as read or clears a newer request to wait.
- Avoid reporting a late generation timeout or cancellation as a failure after a user asks to wait or the pending reply is cleared. Sends already in progress retain their actual outcomes.
- When resuming a named plan from last week or month in private chat, the assistant can acknowledge the last reported stage of preparation, activity or waiting for news without assuming the outcome. No configuration changes or data migration are needed.
- Gateway and the local Dashboard bind directly to loopback without waiting for hostname resolution.
- In private chat, name a plan from last week to resume it after intervening greetings. The assistant avoids guessing between plans and uses verified relationship context and previous replies to avoid repeated questions or reopening closed topics.
- The read-only timeline highlights repeated changes, a return to an earlier preference, or recent agreement across days. It flags conflicting statements on one day for review and avoids guessing which of several interests was replaced. All original records remain intact.
- The memory catalog and owner's private chat now offer a read-only timeline. Send `/sm_timeline` to review preference changes, differences across days and similar statements. Expired entries show dates only. No facts are automatically changed or forgotten.
- The memory catalog and owner's private chat now offer read-only quality checks. Send `/sm_quality` to review possible duplicates, conflicting statements and evidence gaps before deciding whether to correct or forget a fact. No configuration changes or migration are needed.
- QQ Official Bot, Telegram and WeChat now put the private confirmation command on its own line. Pasting a whole receipt or a quoted command neither records a memory nor confirms delivery.
- Mobile receipt replies containing wide digits, colons or extra spacing between digits stay out of memory. Delivery confirmation still requires the original format.
- Resume a named plan from the previous calendar month in private chat. Repeated mentions, a full history window, confidentiality requests and closure suppress the cue. The read-only timeline recognizes waning and renewed interest without changing stored facts.
- Offline preflight checks Gateway and AstrBot plugin archives, Dashboard assets, host requirements and changes to installed program definitions. It detects downgrades and flags changes for review. Gateway diagnostics report the running version, runtime gate and DSH recovery guidance. Checks install nothing and require no migration.
- Preview and confirm offline Gateway and AstrBot plugin upgrades after shutdown. The tool keeps the previous program, attempts recovery on failure and supports rollback from the latest program backup. It leaves user settings, data and services alone. Back up your data separately and verify compatibility first.
- First-time owners can request a five-minute code in a private QQ Official Bot, Telegram or WeChat chat and confirm it in the AstrBot dashboard. A successful save activates the existing `owner_umo` setting immediately. Existing owners are preserved and pending codes expire on restart. No migration is required.
- Owners can preview one duplicate or conflict group, choose a fact to keep, verify each item and confirm the remaining retirements together. Send “治理记录” to review and restore individual items. Original sources and versions remain intact without migration. Restore desired items before downgrading, as older versions cannot recognize batch confirmations.
- Repeated delivery of a private owner binding request with a stable message ID no longer replaces the code already received on QQ Official Bot, Telegram or WeChat.
- Vary follow-up questions by topic when resuming a plan from last week or last month, keeping preparation anchored to the earlier conversation.
- For private questions about personal facts or past plans, AstrBot now prompts the model to rely on known facts and acknowledge uncertainty when evidence is missing.
- After binding, send `/sm_check` in a QQ Official Bot, Telegram or WeChat private chat. Reply with the confirmation phrase and six-digit code within five minutes. The dashboard distinguishes send attempts, normal SDK returns and user confirmations. Check messages bypass memory storage.
- Private help on QQ Official Bot, Telegram and WeChat now explains first-time owner binding, admin confirmation and delivery checks. Older hosts show manual setup instructions.
- Start proactive cooldown and retry delays at delivery or failure so a slow send or model timeout cannot use up the waiting period.
- A timeout or cancellation during proactive generation no longer delays a replacement topic or consumes its retry budget when the original topic was withdrawn, replaced or cannot be verified.
- Queued check-ins now stop before generation if their topic was removed or replaced. A new topic can be picked up on the next scan.
- AstrBot now keeps speaker roles clear in private recall questions with layered introductions. When evidence is missing, the prompt asks the model to acknowledge uncertainty and avoid generic answers.
- Occupation questions now distinguish past and current roles and check whose job a colloquial question refers to. The owner-only threshold for cross-session private quotations requires both the owner’s private conversation and a matching speaker.
- The release workflow now verifies and publishes the AstrBot plugin and standalone Gateway together, with a SHA-256 checksum file for each ZIP.
- Older receipt metadata moves to automatically cleaned temporary files to limit memory growth and recognize late duplicate callbacks. If temporary storage is unavailable, the runtime warns and keeps the entries in memory.
- Preserved the original deferred or proactive reply error while audit writes await retry. Superseded sends now record failure at completion.
- Fixed a stall after background work yielded. Pending check-ins stop when speaking is disabled or quiet time begins. Late failures leave newer retry schedules intact.
- Later message segments no longer revive a deferred reply interrupted by a request to wait, a private opt-out clearing an ordinary wait, or an explicit wait reset.
- Fixed deferred and proactive replies reporting another run’s delivery or write-back status in the same session.
- Reduced memory retained by completed receipts while preserving recognition of late duplicate callbacks within the same runtime instance.
- Deferred replies now stop before sending when the latest message asks for more time. Both wait and retry deadlines must pass, including after restart.
- Preserved the remaining deferred reply attempt when a transient state check or pending delivery blocks sending, provided the unchanged claim can be verified and saved.
- Recognize more conversational Chinese requests to resume a plan from last week or last month. Refer to preparation as a past update and leave the outcome open.
- Replayed AstrBot cancellation, silence and wait requests with stable message IDs no longer interrupt newer replies or clear newer reminders.

## 0.7.0-rc.3 — 2026-12-27

### 中文
- DSH 自动抽取日志保留写入与跳过数量及失败类型，移除记忆编号和模型服务原始错误信息。
- 已配置自动抽取的 DSH 在成功捕获最终回复后，会将空闲检查提前至约 2 秒后。连续回复合并检查，保留失败退避。默认仍关闭，启用后可能增加模型调用次数。
- 独立网关在连接详情中展开首次接入指引，按 DSH 服务商与模型 ID 生成可复制的自动抽取配置。面板显示本轮捕获与提交进度，可直接打开记忆库核对。配置仍需在宿主合并，密钥留在宿主。

### English
- DSH automatic extraction logs retain write and skip counts and failure categories while omitting memory IDs and raw model errors.
- With automatic extraction configured, DSH checks for work about two seconds after capturing a final reply when idle. Nearby replies share a check and failure backoff is preserved. Extraction stays off by default. Enabling it may increase model calls.
- Gateway connection details now guide first-time setup, generate a copyable extraction snippet from DSH provider and model IDs, and show captures and submissions with a link to verify memories. Apply the snippet in the host. Credentials stay there.

## 0.7.0-rc.2 — 2026-12-27

### 中文
- 测试：Windows 本机运行不再因系统默认编码与符号链接权限失败；测试读写文件显式使用 UTF-8，缺少符号链接能力时跳过相关用例而不是报错。不改变运行时代码、存储格式或公开行为。
- 网关：回环内核 `/healthz` 改为报告真实产品版本与本次启动的生效 `runtime_gate_enabled`，附 `pid`/`ready`/`started_at`；正常退出（含 POSIX SIGTERM）删除本次进程发布的 `runtime.json`，仅当文件仍是本进程写入的端口与令牌。不改变存储格式、公开配置或端点路径。
- 网关：运行时事件忽略未知字段并计入 `/status` 的 `runtime_ingress.ignored_fields`，`record_delivery` 字段类型错误返回 400、`action_result` 明确返回 501，非对象 JSON 返回 `400 invalid_body`。不改变存储格式、公开配置或端点路径。
- 网关：新增回环契约模块与 `contract.json` 镜像（版本、能力、路由），`/healthz` 暴露 `contract`、`capabilities` 与 `subject_fingerprint`（owner 的 SHA-256 前 12 位）。客户端可据此做区间协商与主体自检；不改变存储格式、公开配置或既有字段。
- 网关：回环入口改为「处理线程入队 + 单一 worker 持有记忆服务」，SQLite/Cache 保持单线程归属；业务队列有界，满时返回 429 并带 `Retry-After`，等待超时返回 503；`/healthz`、`/status` 不排队（status 来自 worker 快照）；响应带 `x-request-id`，healthz 暴露请求计数、状态码分布、队列深度与最慢耗时，访问日志不含正文。新增 `gateway_queue_size` 启动配置，插件公开配置不变。
- 新增按时间重放的大规模记忆评测：原话组可独立运行，或与本机 Qwen 向量检索对照；也可显式运行夜间整理后的生产路径。各组用冻结题库评送入上下文的证据，报告通过率及无效上下文占比。其他评测、生产配置和存储格式不变。
- 新增独立的像人评测：离线重放接话、等待和保持安静的运行时决策，并支持对实际回复做匿名双组盲评，分别统计表达、语气和前文衔接。另可导入真人参考，分开报告回复偏好和真人辨认。不作为发布门槛，不改生产行为、数据库格式或公开配置。
- #186：显式同时启用前台准入与同 lane 运行控制的 RuntimeWorker，可在模型完成、发送开始前响应让位请求，恢复后复查旧 run，失效回复不发送；排队取消不释放其他任务的前台。模型/发送在途不让位，未启用运行控制与生产宿主路径不变；不改存储格式或公开配置。
- #186：AgentRuntime 增加进程内前台准入与可注入纯调度策略；交互任务请求后台协作让位，同级 FIFO，并在连续三次交互准入后给就绪后台任务一次机会。RuntimeWorker 可显式将延迟/主动派发接入前台并在排队取消、到期变化或执行结束时清理任务；其在途模型/发送尚无安全让位点，启用会串行化后台派发，生产宿主暂不启用。旧路径、存储格式与公开配置不变，也不提供跨重启恢复。
- DSH npm 分发补齐 MIT 许可、profile 安装器与安装后自检脚本，并从实际打出的 tarball 验证隔离 profile 安装；自检脚本支持 macOS 临时目录别名路径，`npm run check:installed` 改为跨平台 Node 命令。只调整分发内容及工具入口，不改内核数据格式或公开配置；npm 发布与真实 DSH 宿主验收另行进行。
- #154：主动发言的话题源读取失败不再当成“无话题”清除到期机会；仅记录异常类型并保留标记，下一轮可重试。无话题的成功查询仍按原策略清理；存储格式和公开配置不变。
- #154：主动派发排队取得 worker 并发名额后重新检查当前到期状态与时间；期间已清理或因新输入推迟的机会不再误发，仍到期的机会继续执行。不变更存储格式或公开配置。
- #154：RuntimeWorker 轮询与主动派发失败诊断不再泄露会话标识，仅保留事件码与异常类型；失败隔离及继续派发不变。不涉及数据格式或公开配置。
- #154：显式启用运行准入的 Runtime 自有延迟派发可按未读 Source 接纳顺序逐批构造最多 32 条、16 KiB 的本轮模型输入，仅确认已交付批次，剩余消息留待下次派发；后续缺失映射不阻塞完整前缀，轮到该批时拒绝；重复来源或异常索引仍拒绝。单条超预算或本批证据无效时不截断、不确认该批。普通 AstrBot 回复未接入；不增加数据库列或公开配置；会话状态 JSON 新增的 `unread_sources` 字段见下项（默认关闭时也会序列化为空映射）。
- #154：启用 Source-backed 运行准入时，在现有会话状态负载保存未读序号到 Source ID 的关联，交付后按确认游标裁剪；仍未读输入在重启后重放不会重复接纳。不存正文、不改变默认关闭的宿主发送行为；旧状态不补造关联，转换脚本暂缓。
- #154：仅在显式启用运行准入时，延迟/主动派发在模型与发送边界检查同 lane 运行有效性；旧计划被新输入覆盖后不再发送或安排旧重试，已开始发送的真实回执仍补写。宿主普通回复尚未接入，默认行为、存储格式及公开配置不变。
- #154：ActionExecutor 增加可选运行有效性检查点，过期动作在宿主调用前停止并按已记录尝试记取消；已开始动作仍按真实结果记账。派发和宿主尚未接入，不改变默认回复行为、存储格式或公开配置。
- #233：新增有证据、版本/树边/账本/无正文操作日志同事务的树写入；多父复核可显式提交，失败整组回滚、相同操作重试不重复，旧边不补造。旧库增量增加 `tree_change_log`，不迁移现有边或公开配置；旧版独立树边写入不可与新版混跑，降级前需停写并从备份恢复。自动 Dream 纠错尚未启用。
- #233：树召回按当前有效的父子记忆先过滤、再按编号限量，停用或缺失的旧边不再挤掉有效节点；保留原始边供离线检查，不自动纠错或清理连接。无数据库格式、已存数据或公开配置变化。
- #233：新增离线只读的纠错影响图检查，有界比对当前血缘与原始树边，核对当前版本证据，明确报告多父路径及不一致、证据缺失、跨主体、环和截断；不推断应如何修订，也不接入生产 Dream。仅查询既有字段，不改已存数据格式、边或公开配置。
- 重复召回和预览可复用有上限的记忆排序快照，记忆变更后立即失效。每次请求仍独立判断可见性与披露。
- 记忆修订草稿在关闭、重新加载和切换页面前会请求确认。重读失败保留草稿，成功保存后无法回读时可单独重试读取。
- 修复 AstrBot 重启后恢复历史被回复消息时，带时区的旧时间与新消息时间无法比较、导致抽取重试的问题。原始证据保持不变。
- 默认注意力策略可识别部分中文的不用回复、分段发送和群聊转场信号。私聊明确拒绝回复会撤销普通等待，失败重试保留。等待仍使用现有时长，无需数据迁移或配置变更。
- AstrBot 已鉴权管理状态接口可返回主人私聊的好感度、近七天使用量和进程内的平台活动概览。仅支持已配置的主人身份，拒绝查询参数。独立控制台可省略新字段，无需迁移。
- AstrBot 私聊中，用户跨天回来问候或要求续聊时，模型可在当轮轻问面试、考试、答辩、比赛、搬家、入职或演出的进展。也可明确要求接着聊上周的事。支持拒绝、结束与重复抑制。不会自动发送消息，无需迁移或新增配置。
- 打包和启动管理页时检查按需加载的资源，避免打开子页面时才发现文件缺失或损坏。源码模式可自动重新构建。
- 独立控制台首页复用当前连接的状态，省去一次重复请求。加载中、读取失败或引擎未就绪时不再提示初始化人格。
- 首次打开「编辑与审计」时再加载编辑器，减少首页脚本体积。加载失败后可在原页面重试或取消。
- 修复记忆库自动刷新后详情可能跳到另一条记忆的问题。原记忆移出结果时关闭详情并提示重新选择。
- 从网关详情可直接进入只读召回诊断，并按需填入 DSH 默认编号。修改或清空输入会移除过期的披露结果并忽略迟到的响应。
- 发现多个 DSH 配置时，管理页引导用户先查看本机状态，再输入配置名生成接入命令，避免复制无效的占位符。
- 网关详情分别提示本轮 DSH HTTP 失败和宿主上报错误，即使两次检查之间已有请求成功，也能看到此前的异常。
- 记忆库支持直接编辑普通记忆正文，保留其他字段。高级 JSON 与正文共用草稿，载入历史版本时展示完整内容。
- 修复 Dashboard 首页背景在窄屏上多出 4 像素横向滚动的问题。
- Dashboard 按需加载管理页面，缩小首页脚本。页面资源加载失败时可以就地重试，保留当前连接。
- Dashboard 运行页按宿主提供的信息展示基础召回条数、运行预算和近期原话检索范围。原始配置默认折叠，独立控制台提供人格设置入口。
- 修复侧栏刷新慢响应可能清空新草稿的问题。手动刷新失败可在原页面重试。
- Dashboard 修订时显示范围和状态变化，编辑后须重新确认。无效 JSON 会在本地提示，无法提交。
- 系统页面按需加载，避免在诊断、日志、轨迹和任务页面重复读取记忆列表。暂停生命周期日志后，活动任务不再触发额外日志请求。
- 本机网关验证成功后，若首次读取状态遇到超时、网络中断或队列已满，可直接在管理页重试，无需重新打开启动器。
- 召回诊断支持按记忆 ID 在当前结果中核对候选资格与披露判定。完整候选列表和决策指标在展开时加载。
- 新增 20 例中文多轮对话评测。可离线检查插件组装的上下文，也可通过本机模型分别衡量跨天续聊、打扰、纠错、人格与隐私边界。无需修改插件配置或迁移数据。
- DSH 新增只读诊断命令 `npm run doctor`，显示本机 Gateway 连接、待抽取量、平台活动与排查提示。适配器通过固定回环连接提交 DSH 统计标签，兼容旧版内核，不改变插件配置。
- 网关状态读取失败时可直接在详情中查看重开命令，无需先断开连接。自动恢复后，仍在操作恢复指引的键盘用户可从「重新检查」继续。
- 本机浏览器启动缓慢或报错时，网关仍可处理请求。自动打开失败时，启动器提示如何在终端检查状态和重新打开管理页。
- 一键启动和打开管理界面时会检查 Dashboard 更新并修复缺失的入口资源。构建失败时保留旧页面，停止本次接入。
- 补充独立网关包的获取方式、三平台解压前校验和多配置接入步骤。
- 新增独立网关本地打包命令，包含预构建 Dashboard、启动菜单、DSH 适配器和双语操作说明。网关 ZIP 与校验文件独立生成，不改变 AstrBot 插件包。
- 网关详情显示本轮新增的 DSH 捕获请求，并区分宿主上报错误与 HTTP 失败。仅收到后台请求时仍提示验证消息捕获。
- 本机网关繁忙时，召回诊断不再误报功能未启用。繁忙、超时或连接中断时保留输入，可在原页手动重试。
- 网关详情分别显示本轮 DSH 抽取提交次数和全网关待抽取消息的变化，补充宿主配置与模型费用提示。
- Dashboard 网关详情新增接入验证提示和“重新检查”按钮，区分暂无 DSH 活动、请求失败、连接中断和待抽取消息。
- 本机网关新增需令牌的 `GET /platforms`，按客户端声明的平台汇总本次启动以来的使用量、最近响应和 HTTP 错误。不会据此推断在线状态或个人关系。无需改表或修改配置。
- 网关详情新增本轮 DSH 召回请求成功次数。可重新计数以验证下一次试聊，保留网关累计统计。
- 网关恢复页可复制启动命令。进入手动连接后可以返回原指引，无需重新提交令牌。
- 从启动器打开的 Dashboard 在刷新、断开或会话失效后显示重新打开的步骤，并保留手动连接其他控制台的入口。
- Dashboard 在尚未收到 DSH 请求时显示本机配置发现结果和接入步骤。已鉴权的网关活动接口只提供状态分类，不返回配置名或路径。
- 管理界面的重新打开与 DSH 接入指引支持按网关系统复制命令，macOS 和 Linux 可使用随包启动器。
- 本机网关新增 macOS 和 Linux 用户自启、DSH 配置发现、终端连接面板和保留记忆库的卸载操作。遇到修改过的配置时停止自动恢复。
- 修复 Runtime 私聊中已确认的单用户说话人编号丢失。仅影响有稳定事件编号的新消息，不回填旧证据，不改变披露规则。
- 独立网关支持用 `--version` 核对本目录版本，并在管理页显示运行中的网关版本。打包时可用 `--tag` 阻止版本不匹配的构建覆盖旧包。
- 首页区分只读轨迹快照和自动更新，停用独立控制台的重复轮询。实时轨迹支持暂停和恢复，读取失败时保留同一连接的上次结果。
- AstrBot 回复回执会校验会话、消息和运行身份。晚到的确认保留后续未读，诊断写入失败不阻断回复捕获和交付确认。不改变宿主发送、持久化格式或公开配置。
- 混合召回在计算图激活和 BM25 后，每个记忆 ID 只构造一次候选对象，保留原有顺序与分数。
- 启动菜单按回车或使用 `--launch`，自动接入唯一的 DSH 配置并打开已有 Dashboard。菜单 7 和 `--panel` 改为打开具有管理权限的 Dashboard，不修改宿主配置。网关活动已合入顶部状态抽屉，原独立只读页面移除，终端诊断仍可用。
- 运行 `python scripts/start_gateway.py` 启动持久本机网关，macOS 可双击 `start-gateway.command`。首次可用 `--connect-dsh PROFILE` 备份并接入已有的单用户 DSH 配置。
- 记忆详情支持一键复制完整记忆 ID，方便在召回诊断中核对。浏览器拒绝剪贴板访问时，可从只读框手动复制。
- AstrBot 私聊支持同时约定十类提醒和问候，普通聊天保留排期，同类改期、单项完成或取消、全部取消和重启恢复均可用。会话 JSON 兼容增加可选队列，无需改表。回退到旧代码会失去多事项调度。
- 在允许召回的 AstrBot 私聊中，问候、邀聊、致谢和道别等整句社交消息可自动获得本轮语气建议。须有可信人格与同会话的充分核验证据。`relationship_mode=off` 可关闭。回复资格与权限不变，无需迁移数据或修改配置。
- 新增本地离线体验。运行 `python scripts/try_memory.py` 查看记忆写入、重开和召回，添加 `--interactive` 从空库自行试用。macOS 可双击 `try-memory.command`。无需配置模型，正常退出后删除临时库。
- AstrBot 本人私聊可用明确的新旧值更正偏好、人物关系和生活事件，并按类别撤销上次更正。保留原文和历史，不改表结构与配置。
- 人格小铺使用独立抽屉编辑个人包，避免创建或导入另一个包时覆盖草稿。关闭、站内跳转和冲突重载前可保留修改与封面。
- 人格工作室在关闭未保存的编辑、切换站内页面或重新加载冲突版本前请求确认。重新加载失败时保留草稿和修改原因。
- AstrBot 私聊管理命令优先通过当前消息回复，支持依赖原事件的官方机器人适配器。主人发送“查看平台状态”或打开“系统 → 运行与任务”，即可查看平台活动和管理回复失败次数。无新增配置或数据迁移。
- 私聊发送“查看陪伴状态”可了解当前会话的好感度和近七天互动情况，发送“记忆帮助”查看使用示例。证据不足会明确提示，不展示其他会话内容。无需迁移数据或修改配置。
- AstrBot 启用运行时与主动发言后，可按私聊中的明确中文约定提醒或问候。每个会话仅保留最新输入对应的一项，支持取消、完成和冷却。默认关闭，沿用现有配置与存储格式。
- AstrBot 本人私聊可明确更正姓名、职业或籍贯，或撤销上次更正。沿用既有版本链，保留原文和历史，无需迁移数据或配置。
- 本人资料召回支持更多姓名、称呼、职业和籍贯的口语问法。具体属性需要正文中的肯定陈述，减少把问题、否定、未知值和宠物名字当作答案的情况。无需迁移数据或修改配置。
- 召回可识别更多职业称谓和口语纠错。对证件姓名、生日、收件人和同一日程的冲突，缺少本人明确修订证据时保留争议，不注入冲突值。只读处理，无需迁移。
- 查询本人资料时，依据当前会话中的明确更正处理冲突，证据不足时不注入争议项。偏好问题检查主体，普通事实查询不再仅凭近期时间补入无关记忆。保留历史记录和现有配置。
- 询问本人整体评价时才常驻本人有效印象，其他问题仍可按相关性召回。查询个人资料时按主体筛选，姓名、职业和籍贯还需正文线索。无需迁移数据或修改配置。
- AstrBot 私聊可单独发送“按我们的关系和我聊聊”，只为本轮普通回复请求语气微调。仅在可信人格和同一私聊的已核验关系证据充分时生效，不改变回复资格、隐私或默认语气。无需迁移数据或修改配置。
- 记忆历史版本支持预览并确认载入修订草稿。载入不会写库，保存前需要重新确认。当前版本、重复内容与不可读取的快照会显示原因。
- Runtime 后台发送前重新核对等待和主动发言计划。撤销等待、已确认本批输入或主动任务改期后，旧回复不再发出。已开始发送的真实结果仍会记录。宿主普通回复、存储格式和公开配置不变。
- 在 AstrBot 本人私聊中发送“查看我的记忆”，可按编号追溯来源和历史、确认遗忘及恢复可披露的私有事实。遗忘后不再召回这条事实，原文与版本历史保留。无需改表或修改配置。

### English
- Tests: local Windows runs no longer fail on the platform default codec or a missing symlink privilege; test file IO uses explicit UTF-8 and symlink cases skip when the OS forbids links. No runtime code, stored data or public behaviour changes.
- Gateway: add a loopback contract module and a `contract.json` mirror (version, capabilities, routes); `/healthz` now exposes `contract`, `capabilities` and `subject_fingerprint` (first 12 hex of the owner's SHA-256). Clients can negotiate a range and self-check the subject; stored formats, public configuration and existing fields are unchanged.
- Gateway: the loopback entry now enqueues requests for one worker thread that owns the memory service, keeping SQLite/Cache single-thread ownership. The business queue is bounded; a full queue returns 429 with `Retry-After` and a wait beyond the job timeout returns 503. `/healthz` and `/status` skip the queue (status is the worker's latest snapshot), responses carry `x-request-id`, and healthz exposes request counts, status distribution, queue depth and slowest latency; access logs stay content-free. Adds the `gateway_queue_size` startup setting; public plugin configuration is unchanged.
- Gateway: loopback `/healthz` now reports the real product version and the effective `runtime_gate_enabled` of the running process, plus `pid`, `ready` and `started_at`; a normal shutdown (including POSIX SIGTERM) removes the `runtime.json` this process published, and only while it still carries this process's port and token. Stored formats, public configuration and endpoint paths are unchanged.
- Gateway: runtime events ignore unknown fields and count them in `/status` under `runtime_ingress.ignored_fields`; malformed `record_delivery` fields return 400 instead of 500, `action_result` reports 501, and non-object JSON returns `400 invalid_body`. Stored formats, public configuration and endpoint paths are unchanged.
- Add large chronological memory replay: run raw retrieval independently, compare it with local Qwen vector retrieval, or explicitly run the production path with nightly maintenance. Frozen probes grade delivered evidence and report both probe pass rate and the share of invalid context. Other benchmarks, production settings, and storage formats are unchanged.
- Add a standalone human-likeness benchmark: replay reply, wait and stay-quiet decisions offline, and compare captured replies in a blind paired review of natural expression, social fit and continuity. An independent human reference track reports response preference and authorship guesses separately. No release gate or changes to production behavior, database formats or public settings.
- #186: With both foreground admission and same-lane run control explicitly enabled, RuntimeWorker can honor a yield request after model completion but before send, rechecking run validity on return so obsolete unsent replies do not send. Queue cancellation cannot release another task's slot. In-flight model/send operations do not yield; unguarded and production host paths, stored formats and public settings are unchanged.
- #186: AgentRuntime now owns process-local foreground admission with an injectable pure scheduling policy. Interactive work can request cooperative yield from background work, with per-class FIFO and one waiting background admission after three consecutive interactive claims. RuntimeWorker can explicitly route deferred and proactive dispatch through it, cleaning up cancelled, stale and completed tasks. Model/send I/O has no safe yield point yet, so enabling this serializes background dispatch; production hosts do not enable it. Existing paths, stored formats and public configuration are unchanged, and tasks do not resume across restarts.
- Complete the DSH npm archive with its MIT license, profile installer, and post-install checks; verify installation into an isolated profile from the actual tarball. The self-check CLI now works through macOS temporary-path aliases, and `npm run check:installed` uses the cross-platform Node script. Only distribution contents and the tool entry point change; kernel storage and public config do not. npm publishing and real DSH host acceptance remain separate.
- #154: A failed proactive topic lookup no longer clears its due opportunity as if it had no topic: record only the exception type and retry on a later poll. Successful empty lookups still clear the marker; stored formats and public config are unchanged.
- #154: Proactive dispatch rechecks current eligibility and time after acquiring a worker concurrency slot; cleared or rescheduled opportunities no longer send, while still-due work proceeds. No stored-format or public-config changes.
- #154: RuntimeWorker polling/proactive failure diagnostics no longer expose session identifiers; only event codes and exception types remain. Failure isolation and subsequent dispatch are unchanged, with no stored-format or public-config change.
- #154: With run admission explicitly enabled, runtime-owned deferred dispatch can assemble its model input from up to 32 unread Sources within 16 KiB in acceptance order. Backlogs are dispatched in acceptance-ordered batches, acknowledging only delivered messages; a missing mapping in a later batch does not block a valid prefix but blocks that later batch; duplicate IDs or malformed indexes still reject the backlog. A single oversized message or invalid evidence blocks its batch without truncation or acknowledgement. Ordinary AstrBot replies are not integrated; no database column or public setting is added; the session-state JSON gains the `unread_sources` field described below (serialized as an empty mapping even when admission is off).
- #154: With Source-backed run admission enabled, persist unread-sequence-to-Source-ID mappings in the existing session-state payload and prune them at the acknowledged cursor; replay of still-unread input after a restart is not re-admitted. No message bodies or default host-send behavior change. Old state is not backfilled; a conversion script is deferred.
- #154: With run admission explicitly enabled, deferred/proactive dispatch checks same-lane validity across model and send boundaries. Superseded unsent replies do not send or retry; started sends retain real receipts and write-backs. Ordinary host replies are not wired; defaults, stored formats and public config stay unchanged.
- #154: Add an optional run-validity checkpoint to ActionExecutor: obsolete actions stop before the host call and recorded attempts become cancelled; started actions retain their real outcome. Dispatch and hosts do not yet pass guards. Default reply behavior, storage formats and public config are unchanged.
- #233: Add evidence-backed tree writes with Artifact revisions, edges, ledger and content-free operation log in one transaction. Explicit multi-parent review can commit atomically, failures roll back, exact retries do not duplicate writes, and old links are not invented. Existing databases gain `tree_change_log` without rewriting edges or public settings; old separate tree writers must not run concurrently, and downgrades require stopping writes and restoring a backup. Automatic Dream correction remains off.
- #233: Tree recall filters for current active parent and child memories before applying ordered read limits, so retired or missing edge endpoints no longer starve valid nodes. Raw edges remain available for offline inspection; no automatic correction or edge cleanup. No database-format, stored-data or public-configuration changes.
- #233: Add offline read-only correction impact inspection, comparing current lineage with raw tree edges under explicit bounds. It checks current-revision evidence and reports multi-parent paths and mismatches, missing evidence, identity differences, cycles and truncation without deciding how to revise or scheduling production Dream. It only reads existing fields; stored formats, edges and public settings are unchanged.
- Reuse a bounded ordering snapshot for repeated recall and previews. Memory changes invalidate it immediately, and each request still evaluates visibility and disclosure independently.
- Memory revisions now prompt before closing, reloading or navigating away with unsaved edits. Failed reloads preserve the draft. After saving, a failed read can be retried without submitting again.
- Fixed AstrBot extraction retries when recovered parent messages use timezone offsets and newer replies use local timestamps. Original evidence remains unchanged.
- The default attention policy recognizes common Chinese requests for silence, unfinished turns and group handoffs. A private request for silence cancels ordinary waits and preserves retries. The existing wait duration still applies. No migration or configuration changes are needed.
- AstrBot's authenticated management status can include the configured owner's private relationship and seven-day usage alongside process-wide platform activity. Query parameters are rejected. The standalone console can omit this optional field. No migration is required.
- When users return to an AstrBot private chat on a later day, a greeting or request to resume can prompt a gentle follow-up on an interview, exam, thesis defense, competition, move, job start or performance. Explicit requests can resume plans from last week. Refusals, completion and repeat greetings suppress cues. No automatic delivery, migration or new configuration.
- Packaging and startup now check on-demand Dashboard assets for missing or damaged files before a page needs them. Source checkouts can rebuild automatically.
- The standalone home page reuses the connection status to avoid a second request. Initial persona setup stays hidden while loading, on read failure or when the engine is not ready.
- Load the revision editor on first use to reduce the initial Dashboard download. Retry or cancel a failed load without leaving the page.
- Fixed the library switching to another memory during refresh. The drawer now closes with a notice if the original memory leaves the results.
- Open read-only recall diagnostics from the gateway drawer and optionally fill the default DSH identifiers. Editing or clearing the form removes stale disclosure results and ignores late replies.
- When multiple DSH profiles are detected, the Dashboard provides a status command and generates a connection command only after local profile name validation.
- Gateway details show new DSH HTTP failures and host error reports separately, even when a later request succeeds between checks.
- Edit regular memory text directly in the library without changing other fields. Advanced JSON shares the same draft and shows full payloads when loading history.
- Fixed four pixels of horizontal overflow from the Dashboard home background on narrow screens.
- Dashboard pages now load on demand to reduce the initial script size. Retry a failed page load without losing the current connection.
- The Dashboard runtime page summarizes host-reported recall settings and the running character budget. Raw configuration stays collapsed by default, and the standalone console links to persona setup.
- A delayed sidebar refresh no longer clears newly started drafts. Failed manual refreshes can be retried without leaving the page.
- The Dashboard shows changes to scope and state, requires confirmation again after edits, and flags invalid JSON before submission.
- System pages load only the data they need. Diagnostics, logs, traces and tasks skip the memory list. Active tasks no longer trigger extra log requests while logs are paused.
- After gateway authentication, retry the initial status check directly in the Dashboard after a timeout, connection interruption, or full queue.
- Look up memory IDs locally in recall diagnostics to check eligibility and disclosure separately. Full candidate lists and decision metrics render on expansion.
- Added 20 synthetic Chinese multi-turn cases. Check plugin context offline or measure a local model’s follow-up, unwanted mentions, corrections, persona and privacy boundaries separately. No plugin configuration or data migration is required.
- DSH adds a read-only `npm run doctor` check for local Gateway connectivity, pending extraction, platform activity and troubleshooting. The adapter labels requests over direct loopback connections, remains compatible with older kernels and keeps existing settings.
- Gateway details now offer reopening instructions when status checks fail, without requiring a disconnect. If automatic recovery removes the focused control, focus returns to the retry button.
- The gateway can serve requests even if the local browser blocks or fails to start. The launcher explains how to check status and reopen the Dashboard when automatic opening fails.
- The launcher refreshes outdated Dashboard builds and repairs missing entry assets. Failed builds leave the previous page available and stop setup before host changes.
- Document how to obtain the standalone gateway, verify it before extraction on three platforms and connect a specific DSH profile.
- Build a standalone gateway ZIP locally with the prebuilt Dashboard, launcher, DSH adapter and bilingual instructions. Its archive and checksum are separate from the AstrBot plugin package.
- Gateway details show new DSH capture requests since opening and separate host error reports from HTTP failures. Background traffic alone leaves message capture unverified.
- Recall diagnostics distinguish a busy gateway from an unavailable feature. Retry manually with the same inputs after congestion, a timeout or a connection interruption.
- Gateway details separate DSH extraction submissions from changes in pending messages across the gateway, with guidance on host settings and model charges.
- The Dashboard gateway drawer now offers a manual status check and guidance for missing DSH activity, failed requests, disconnections and pending extraction.
- The authenticated loopback `GET /platforms` endpoint reports usage, last response and HTTP errors by client-declared platform since startup. It does not infer connectivity or individual relationships. No schema or settings changes are needed.
- Gateway details now show successful DSH recall requests since observation began. Restart the count for another trial without changing gateway totals.
- Copy the launch command from gateway recovery and return from manual connection to the original instructions without resubmitting a token.
- The launcher Dashboard now shows how to reopen it after a refresh, disconnection or expired session. Manual connection to another console remains available.
- Dashboard shows local setup guidance before the first DSH request. Authenticated activity responses include only a setup category, omitting profile names and paths.
- Dashboard recovery and DSH setup now offer commands for the gateway operating system, including the bundled launcher on macOS and Linux.
- Added macOS and Linux user startup, DSH profile discovery, a terminal connection monitor and uninstall with database retention. Automatic restoration stops if the profile has changed.
- Preserve a verified single-user speaker ID on new private runtime messages with stable event IDs. Existing evidence and disclosure rules are unchanged.
- Check the extracted gateway version with `--version` and the running version in Dashboard details. Packaging accepts `--tag` to prevent a mismatched build from replacing an existing archive.
- The home page distinguishes read-only trace snapshots from live updates and stops polling standalone snapshots. Live feeds pause in background tabs and retain the last successful result on refresh failures.
- AstrBot now checks session, message and run identity for reply receipts. Late confirmations preserve newer unread input, and failed diagnostic writes no longer block reply capture or delivery confirmation. Host sending, storage formats and public settings are unchanged.
- Build one candidate per memory ID after graph activation and BM25 scoring, preserving candidate order and scores.
- Press Enter in the launcher or use `--launch` to connect a single DSH profile and open the existing Dashboard. Option 7 and `--panel` now open the management Dashboard without modifying host configuration. Its status drawer replaces the separate read-only page. Terminal diagnostics remain available.
- Run `python scripts/start_gateway.py` or open `start-gateway.command` on macOS to start a persistent local gateway. Use `--connect-dsh PROFILE` to back up and connect an existing single-user DSH profile.
- Copy the full memory ID from the detail drawer for recall diagnostics. A read-only field supports manual copying when clipboard access is denied.
- AstrBot private chats can keep reminders and check-ins across ten topics through ordinary chat and restarts. Reschedule one topic, complete or cancel it, or cancel all. The optional session JSON queue requires no table migration. Rolling back loses multi-item scheduling.
- Standalone Chinese greetings, chat invitations, thanks and farewells in AstrBot private chats can now receive a one-turn tone suggestion automatically. This requires recall permission, a trusted persona and sufficient verified evidence from the same conversation. Set `relationship_mode=off` to disable it. Reply eligibility and permissions remain unchanged. No migration or settings change is required.
- Run `python scripts/try_memory.py` to try writing, reopening and recalling a memory offline. Add `--interactive` for an empty session or open `try-memory.command` on macOS. No model setup is needed. The temporary store is removed on normal exit.
- AstrBot private chats accept paired old and new values for preferences, personal relationships and life events. Undo the last correction by category. Original sources and history are retained without schema or configuration changes.
- The persona store now edits one pack in a drawer so another import or creation cannot overwrite the draft. Keep edits and cover art when prompted on close, navigation or conflict reload.
- The persona studio asks before discarding edits on close or navigation, or replacing a draft after a revision conflict. A failed reload preserves both the draft and the edit reason.
- AstrBot private commands prefer a reply on the original event for adapters that require it. Owners can send “查看平台状态” or open System → Runtime and tasks to see platform activity and management reply failures. No new settings or data migration.
- Send “查看陪伴状态” in private chat for verified relationship status and seven-day usage, or “记忆帮助” for usage examples. Insufficient evidence is reported explicitly and other conversations are excluded. No migration or settings changes are required.
- With both runtime and proactive messaging enabled, AstrBot can honor explicit Chinese reminder and check-in requests in private chats. One opportunity per session follows the latest input, with cancellation, completion and cooldowns. Disabled by default. No settings or storage changes.
- AstrBot users can explicitly correct their own name, occupation or hometown in private chat and undo the last correction. Revisions preserve original sources and history without data or configuration migrations.
- Personal profile recall recognizes more conversational Chinese questions about names, forms of address, occupations and origins. Attribute queries require affirmative body evidence to reduce answers based on questions, denials, unknown values or pet names. No data migration or configuration change is needed.
- Recall recognizes more job titles and spoken corrections. Conflicting document names, birthdays, recipients and dates for the same event are withheld without explicit correction evidence from the speaker. Read-only change with no migration.
- Profile recall checks explicit corrections in the current conversation and withholds unresolved claims. Preference queries check the subject, and recent evidence alone no longer qualifies unrelated memories for ordinary factual queries. History and configuration are unchanged.
- Pin valid impressions of the speaker only for self-assessment requests. Other queries can still retrieve relevant impressions. Profile queries check the subject and require matching body cues for names, occupations and origins. No migration or configuration change is needed.
- AstrBot users can send “按我们的关系和我聊聊” in private chat to request a tone adjustment for one ordinary reply. It requires a trusted persona and sufficient verified evidence from the same private conversation. Reply eligibility, privacy and default tone are unchanged. No migration or configuration change is required.
- Preview and confirm historical content before loading it into a memory draft. Loading does not write to storage and saving requires fresh confirmation. Current, duplicate and unreadable snapshots show why they cannot be loaded.
- Runtime background sends recheck the schedule before delivery. Clearing a wait, acknowledging the pending batch or rescheduling a proactive message stops the obsolete send. Calls already underway retain their actual outcome. Ordinary host replies, storage formats and public settings are unchanged.
- In an AstrBot direct chat, send “查看我的记忆” to inspect eligible private facts, trace source dates and revision operations, and confirm forgetting or restoration by code. Forgotten facts leave recall. Original messages and history remain intact. No schema or configuration change is required.

## 0.7.0-rc.1 — 2026-11-09

### 中文
- 移除仅用于验证 DSH 运行时桥的独立 `scripts/runtime_http.py` 本机服务及重复冒烟；改用正式 `scripts/serve.py` 验证真实 HTTP 接收、Source 保存和披露，并保留非法输入及启动元数据发布失败的回归。旧验证脚本的单独启动命令不再可用；正式服务入口、传输限额、数据库格式及公开配置不变。
- 修复关系 V2：已核验事件按显式时间回放熟悉、信任、温度、张力、稳定性与置信度；修复只关联时间最近、已核验的至多三条先前负面事件之一。按 subject 提交带 Source 证据与版本历史的 Artifact，读取坏旧行时保持中性。V1 历史仅在 Source 可归属且有时区时进入独立复核队列，旧 affinity 不复制。V2 仅观察、不改变回复或语气；旧 `relationship_mode=enforce` 也变为仅观察，显式启用者的关系门控行为会改变。新增 `relationship_events` 表，不新增公开配置键、不重置已有记录；V2 写入后回退旧代码前需备份并核对数据兼容，不能删除 V1/V2 历史。离线误报率须经真实模型评测，未运行时不报告数值。每周语义核验兼容 AstrBot 包模式，关系衰减兼容 Python 3.10（#163）。
- #163 评审修复：每周仅取当前核验版本中至多 24 条到期候选；模型故障保留 pending，持久化一分钟至一天的退避，使后续候选在重启后也不会被失败的前 24 条饿死。确认缺失证据或字段错误的候选转为 `abstain`。为已有 `relationship_events` 表兼容增列 `retry_count`、`next_attempt_at` 和到期索引，旧行保持原值、默认立即可处理；回退旧代码前须备份并关闭关系维护，旧版不会遵守退避。

- #230：本机记忆回环 HTTP 入口增加有界请求接收：POST 请求体按编码字节限制为 4 MiB（抽取提交 8 MiB），请求头与请求体总接收期限分别为 2 秒和 5 秒；非法、缺失、超限及超时请求返回无正文的明确错误并关闭未读完的连接。令牌校验仍先于请求体处理；超限的合法消息也会被拒绝，宿主需沿既有失败路径处理。记忆操作仍串行，独立的 Runtime 验证服务未改变；无数据格式或公开配置变更。



- #226：本机运行时上下文和旧召回入口对显式 `private` 仅接受布尔值；错误类型在披露前返回 400，避免字符串 `"false"` 被误作私聊。字段缺失时各入口原有默认值不变；不改数据库、用户配置或披露策略。

- #224：真实 DSH 本机服务接入 HostGateway 与进程内 AgentRuntime 决策；用户、助手 Source 继续通过原 Buffer 路径保存，保留消息 ID、时间与回复关系。运行时上下文沿用 RecallService 披露与宿主预算；错误主体先拒绝。保留旧接口和配置，不新增数据库格式、持久运行态或宿主回复 gate。

- #222：抽出临时 HostRequest 与 HostGateway 入站投影；AstrBot 与 DSH 现有 Python HTTP 入口共用 RuntimeInput 构造边界。保持原字段、线协议、运行时行为及用户配置不变；不新增身份认证、限流或持久幂等。

- #154：可选接入输入准入与默认运行策略，排除重放和过期输入，以原始回执保证最新输入只启动一次，失败后仍可重试接纳。保留未读和后台到期机会，策略异常时回退；默认关闭，模型/发送检查点尚未接入，不改数据格式或公开配置。

- #215：首页固定展示内置蓝发 Q 版形象，不随人格包封面变化，也不因缺少封面显示占位图。人格工作室继续展示关联封面；无数据、接口或公开配置变更。

- #178：人格工作室新增姓名、正文、风格和边界表单；个人包支持创建、编辑、另存及复制官方包，自动处理分页外目标和版本/内容冲突。应用前对照当前设定，明确替换与历史保留；状态区分应用基线、成长和包更新。新应用在现有人格 payload 保存可选来源与摘要，旧记录保持未知，无数据库结构或包格式迁移。工作室按原包及图片摘要展示封面，缺失或改变时使用占位图，不自动切换形象或合并成长。

- #178 review 修复：人工编辑成长正文保存为可召回的人工基线，保留成长历史、证据和回滚，披露规则不放宽；完整人格按 UTF-8 容量校验，支持长中文设定改名；普通保存错误保留可编辑草稿，仅确认包内容变化后要求重新载入。沿用现有字段与人工设定语义，无数据迁移。

- #165：抽取对话正文改为单行 JSON 字符串，并转义消息头中的换行等控制字符，防止伪造独立消息行；保留原始 Source 和证据校验，模型仍可能受到语义注入。不改已存数据、公开配置或重放规则。

- #165：修复重复 Source ID 已抽取完成或延后时仍在内存 Buffer 出现待处理项；重放不重置空闲时钟，原 pending 话题不变。旧文件模式不变；不改已存数据、Source 编号规则或公开配置。

- #154：新增同 lane 运行控制契约及独立内存 RunControl；显式覆盖后才可替换有效运行，结束句柄拒绝新动作，清理不影响其他控制器或替代运行。实例级单调代次避免保留历史 lane 键，已开始工作仍保留真实结果；尚未接入 Runtime/宿主，不改现有运行行为、数据格式或公开配置。

### English
- Remove the standalone `scripts/runtime_http.py` loopback service used only to verify the DSH runtime bridge and its redundant smoke test. Verify real HTTP ingress, Source persistence and disclosure through the production `scripts/serve.py` instead, while retaining malformed-input and failed-metadata-publication regressions. The old verification-only CLI is no longer available; the production service entry, transport limits, stored format and public configuration are unchanged.
- Repair Relationship V2: replay verified events at an explicit clock into familiarity, trust, warmth, tension, stability, and confidence; repair links at most one of the three most recent eligible verified negative events. Commit per-subject Artifacts with Source evidence and version history, and treat invalid legacy rows as neutral. Queue V1 history only when Sources are attributable and timezone-aware, without copying affinity. V2 observes without changing replies or tone; legacy `relationship_mode=enforce` is also observe-only, changing relationship gating for users who explicitly enabled it. Add a `relationship_events` table with no new public configuration keys or reset of existing records; back up and review data compatibility before reverting older code after V2 writes, without deleting V1/V2 history. Offline false-positive rates require a real model evaluation and are not reported otherwise. Weekly semantic verification works in AstrBot package mode, and relationship decay supports Python 3.10 (#163).
- #163 review: Weekly verification selects up to 24 due candidates for the current verifier version. Model failures stay pending with durable one-minute-to-one-day backoff so the next candidate is not starved by the first 24 failures, even after restart. Confirmed missing evidence or malformed candidates abstain. Existing `relationship_events` tables receive compatible `retry_count` and `next_attempt_at` columns plus a due index; old rows are preserved and immediately eligible by default. Back up and disable relationship maintenance before reverting older code, which does not honor backoff.
- #230: Bound the local memory loopback HTTP ingress to 4 MiB of encoded POST body (8 MiB for extraction commits), a 2-second total header deadline and a 5-second total body receive deadline. Invalid, missing, oversized and timed-out requests get content-free errors and close unread connections; bearer validation still precedes body handling. Legitimate requests above the limits are also rejected and must follow the host's existing failure path. Memory operations remain serialized, the separate runtime-verification server is unchanged, and there are no stored-format or public-configuration changes.

- #226: Require a boolean for explicit `private` on loopback runtime context and legacy recall; reject malformed values with 400 before disclosure so the string `"false"` cannot be treated as private. Preserve each route's omitted-field default; no database, user configuration or disclosure-policy changes.

- #224: Connect the real DSH loopback service to HostGateway and process-local AgentRuntime decisions while keeping user/assistant Source evidence on the existing Buffer path with unchanged message IDs, timestamps and reply links. Context still uses RecallService disclosure and host budgets; reject wrong subjects first. Legacy routes and configuration remain compatible; no new database format, durable runtime state or host reply gate.

- #222: Extract a transient HostRequest and HostGateway projection so AstrBot and the existing DSH Python HTTP entry share one RuntimeInput construction boundary. Preserve fields, wire protocol, runtime behavior and user configuration; no authentication, rate limiting or persistent idempotency is added.

- #154: Add optional input admission and a default run policy. Reject replayed/stale input, require the original receipt to start the latest input once, and preserve acceptance retries after failures. Keep unread input and background due opportunities, with fallback on policy errors. Disabled by default; model/send checkpoints remain unconnected, with no data-format or public-configuration changes.

- #215: Always show the bundled blue-haired chibi character on Home, independently of persona-pack artwork and without a missing-cover placeholder. Studio continues to show associated artwork; no data, API or public configuration changes.

- #178: Add dedicated name/text/style/boundary editing and personal-pack create/edit/save-as/copy flows, with automatic lookup beyond catalog pages and version/content conflict checks. Compare settings before application and explain replacement/history; distinguish the applied baseline, growth and saved-pack updates. New applications add optional provenance/digests to the existing persona payload; legacy records remain unknown, without database-schema or pack-format migration. Studio uses the original pack's verified artwork or a neutral placeholder when missing/changed, without automatic image switching or growth merging.

- #178 review fixes: Save manually edited grown text as a recallable authored baseline while retaining growth history, evidence and rollback without relaxing disclosure. Validate complete persona payloads by UTF-8 size so long Chinese settings remain editable. Preserve editable drafts after ordinary save errors and require reload only after observing changed pack content. Existing fields/authored semantics remain compatible without migration.

- #165: Render extraction dialogue bodies as single-line JSON strings and escape control characters in headers so embedded newlines cannot forge separate message rows. Keep original Sources and evidence validation; semantic model injection remains possible. No changes to stored data, public configuration or replay rules.

- #165: Keep replayed Source IDs out of the in-memory pending Buffer after extraction or deferral; replay leaves the idle clock and existing pending topic unchanged. Legacy file mode is unchanged; no stored-data, Source identity or public-configuration changes.

- #154: add same-lane run-control contracts and a standalone in-memory RunControl. Replacing valid work requires explicit supersession; finished handles reject new actions, and cleanup preserves other controllers/replacement runs. Instance-wide monotonic epochs avoid retaining historical lane keys while started work keeps its actual outcome. Runtime/host integration is not enabled; existing behavior, data formats and public configuration are unchanged.

## 0.6.0 — 2026-11-01

### 中文

- 正式版包含 0.6.0-rc.1 的功能，以及发布前合入的 #201、#202、#203 修复；因此并非与候选版完全相同的代码。先前服务器隔离测试验证了候选版的 AstrBot SDK 导入、运行时测试、DSH 与 Python 本机服务桥接及抽取召回；新增修复依赖本次发布 CI 验证。真实聊天平台与付费模型端到端链路仍未验证，线上插件未升级。

- #203 仅对后续抽取，在候选自身的同会话用户 Source 验证编号后将精确 `user(id)` 规范化为纯编号，统一 payload、header 与去重主体；提示词要求纯编号。保留旧数据、版本及账本，不自动迁移，不改变披露阈值、schema 或配置键；旧错误记录仍需另行决定修订。

- #202 修复 AstrBot 运行时 gate 的反向映射：启用后允许正常回复，强制关系拒绝阻止默认模型请求；关闭时不干预宿主标记。保留宿主唤醒检查，无数据格式或配置键变化。

- #201 修复到期清理及容量统计忽略较早 valid_to 的问题：任一截止日期已过即判定到期，保留截止当天有效的边界和 Source；修复 Source 查询对不同时区时间的筛选和排序：已知时刻按实际时间查询，旧无时区及仅日期值保留既有行为；修复 deferred 积压达到软阈值后无法恢复抽取的问题，按 pending 余量有界放行。均不改数据格式或配置。

### English

- The final release includes the 0.6.0-rc.1 features plus fixes for #201, #202 and #203 merged before release; it is not byte-identical to the candidate. Earlier isolated server tests covered the candidate's AstrBot SDK import and runtime tests, plus DSH bridging, extraction and recall against Python loopback; the additional fixes are subject to this release's CI. Live chat-platform and paid-model end-to-end paths remain unverified, and the production plugin was not upgraded.

- #203 For future extraction only, normalize exact `user(id)` labels to bare IDs after verification against the candidate's own same-session user Sources; align payload, header and deduplication identity, and request bare IDs in the prompt. Preserve existing data, versions and ledger without automatic migration or changes to disclosure thresholds, schema or configuration keys; existing incorrect records need a separate revision decision.

- #202 Fix the reversed AstrBot runtime gate mapping: allow normal replies and block default model requests on enforced relationship denial when enabled; preserve the host flag when disabled. Host wake checks remain in place, with no data-format or configuration-key changes.

- #201 Fix expiry cleanup and capacity metrics overlooking an earlier valid_to: either elapsed deadline expires the Artifact, preserving inclusive date boundaries and Sources. Fix Source filtering and ordering across timezones by comparing known instants chronologically while retaining legacy naive and date-only behavior. Fix deferred extraction stalling at its soft threshold by releasing bounded batches according to pending headroom. Data formats and configuration remain unchanged.

## 0.6.0-rc.1 — 2026-10-31

### 中文

- #177 将现有策略键归入 SeekMemory 配置契约，记录范围、模式、依赖、版本及仅供说明的 profiles；诊断只报告不改写配置，不激活新策略。AstrBot 旧键与默认值、数据格式和运行行为保持不变；YAML 不进入插件运行依赖。

- #198：本机服务支持多个平台以同一稳定主体键共享一份记忆与 Persona；显式不一致的键在捕获、召回、人格与任务拉取前返回 403。默认缺省键继续归于 `owner_umo`，无数据库结构或公开配置键变化；此前混存多主体的旧数据库需先审计/拆分，回滚会恢复原有跨主体访问。真实 DSH 付费模型端到端尚待验证。

- 接续 #193 的可选本机服务入口，补齐拉取式任务计划及模型结果提交：仅接纳本进程已派发的任务，复用既有证据校验与 Artifact CAS 提交；失败保留待处理输入，任务进程内保存；召回请求的预算及命中数可逐次收紧服务上限，不新增数据库格式或公开配置。实际 DSH 宿主验证与抽取后召回仍须按验证结果单独确认。

- 将 #193 本机记忆服务的 HTTP 与服务组装移至 adapters/loopback，保留 scripts/serve.py 启动命令；底层异常不再回显给客户端，健康检查不暴露数据库路径，新建目录与令牌元数据仅所有者可读。原始版本的跨进程抽取在有任务时无法生成可执行 ChatRequest，计划和提交都明确返回 501，契约与冒烟检查将未验证的端到端场景明确标为未完成，不再显示全通过。端点、已存数据格式及公开配置不变。

- #183 以现有树边表达多父关系，移除唯一父节点查询与单父字段写入。旧列保留但不用于树语义，旧库缺边时只读回退平面召回，不自动迁移。树查询分别限制深度、分支、访问量和结果数，合成相关性、路径距离及证据支持分后仍经披露；同主体、同范围、当前版本与 Source 证据仍是硬约束。内部开关默认关闭，不改公开配置或数据库结构。

- 修复用户消息跨会话复用 event_id 时被误去重的问题：RunRecorder 的已完成记录与待补偿写入统一按现有 Source ID 区分，保留同一消息重放的幂等性及对外 turn_id，无数据格式或配置变化（#187）。

- 将 core 的领域实现归入 `core/domain/`，图存储协议归入 `core/port/`；旧模块导入与 `core.ports` 保留同一对象的兼容入口。移除 `main.py` 整文件 40 行上限测试，保留入口职责边界检查。未改模型调用、持久化格式或公开配置。

- 运行轨迹新增宿主无关的运行编号、结果及时间范围查询，AstrBot 与独立 HTTP 共用契约；控制台可定位已记录的失败步骤，并标明未结束或不完整时间轴。保留既有白名单、只读边界和响应格式；切换查询时丢弃迟到结果，不新增数据库或公开配置。

- 修复独立控制台启动和读取时隐式裁剪历史 trace；轨迹只读筛选，不改写原文件。HTTP 连接并行读写，管理操作继续在单个 SQLite 所属线程串行执行，避免空闲连接阻塞正常请求；保持 API、配置与数据格式兼容。

- 新增本机独立控制台：无需启动 AstrBot 即可通过 HTTP API 查看和编辑记忆、管理人格包及运行只读诊断。支持可配置 API 地址和独立管理员令牌；令牌仅在页面内存保存，断开或过期后需重新连接。新增 `SEEKMEMORY_CONSOLE_TOKEN` 与独立启动参数，保留旧宿主入口及数据格式；首版不运行后台维护、远程部署或导入任务 API。

- app 卫生：保留兼容入口，内部区分纯规则、状态变化、执行和补写；全量规范中英双语源码说明，同步双语文件职责、接口及验证入口。存储和宿主转接暂留原处，供后续跨模块整理。

- 运行时：确认发送后保留进程内凭据，写回失败仅补状态、原始消息/队列及审计；关闭后台发言及停止时仍补写。保存失败可被编排识别，文件失败不覆盖旧状态，新增审计使用稳定运行编号。不改数据库结构或旧记录，不保证断电后绝对不重发。

- 夜间整理：分离纯时间/预算规则；台账结束失败如实返回失败及已完成数量，错误不再保存异常正文，诊断失败不影响整理结果。

- 修复强化提交成功但缓存失败后的重复提交；缓存补偿读取最新版本，未提交命中和缓存补偿分别保留。

- 内部接口：增加 `app.domain`，并在 `app.ports` 集中列出应用层提供的能力与外部依赖；补齐中英接口清单、逻辑复杂度及职责缺口。保留原导入路径和实现位置，未改变业务规则、持久化格式或公开配置。

- 文档：补齐 core 能力与现有测试的对应入口、定向验证命令及证据范围；澄清测试分层混用、旧跑分的样本权重与字数指标，以及报告生成不等于质量验收。测试、跑分和运行代码保持不变。

- 内部卫生：算法阈值与系数在所属 core 文件内具名维护；关系校验和追踪复用领域词表，互动规则复用已有默认概率。保持策略数值、边界判断、配置及持久化约定不变。

- 内部接口：将 `core.interfaces` 拆为对外能力入口 `core.domain` 和外部依赖声明 `core.ports`，移除图的延迟导入绑定。内部调用需更新导入路径；现有领域实现入口、策略数值和外层契约保持兼容。

- 内部架构：树读写集中迁入 `services.TreeService`，所需存储和缓存接口迁至 `app/ports.py`；内部 Python 调用需替换原 `core.tree.Tree` 入口。保持宿主、管理接口、配置、持久化格式及原有读写行为兼容。

- 人格小铺支持兼容旧 JSON 的完整包导入/导出、PNG 封面及许可证预览；封面经管理员鉴权读取，图片校验与打包覆盖大小、尺寸、损坏及路径边界。更新保留旧包备份，不改变 Persona/Source 数据结构；旧代码回退前需导出纯设定 JSON。替换或取消导入会丢弃迟到的封面读取结果。角色内容与正式插画留待后续。

- 星图每次加载最多读取 120 条记忆和 240 条关联，默认显示 80 条，40/80/120 切换不再请求；移除千节点选项与后台布局，避免预读过多记忆。

- 将星图读取改为数据库限量快照与批量关联查询；补齐抽屉中的键盘列表、聚焦和关联视图，修复普通 HTTP 页面保存人格包的随机 ID 兼容性。保持数据库格式与公开配置不变。

- 兼容 v0.5.0 的 AstrBot 包结构，修正内置人格包路径，保留上游动作审计及自动测试发现机制；验证人格包、Dream 历史及重启恢复。无额外数据库或配置变更。

- 同步 v0.4.3 后的宿主运行时，保留人格包与 Dream 控制台接线；补齐重载及启动失败重试验证，将控制台文档迁入中英双语目录，日志增加“允许回复／本轮不回复”状态筛选。无新增数据库或配置变更。

- 按界面反馈移除星图数量提示、关联筛选入口、底部键盘列表及重复详情按钮；浮动卡片的详情按钮跟随记忆点配色，明黄、淡绿使用深色文字。

- 修复星图入场计时停止后亮面残留：高亮在入场结束前淡出，常态只随波纹短暂亮起；将土黄、橄榄黄绿调整为明黄、淡绿，并统一明暗主题。

- 收紧星图节点光晕，改用单路接力的淡色连线脉冲，无亮头或拖尾；入场沿球面由左向右分支扩散，镜头稍滞后于前沿，在 6.6 秒内逆时针环绕一整圈，同步拉远并居中，避免末尾额外平移，支持中途接管视角与减少动态效果。

- 星图改用高对比发光节点，面片只随波纹或入场短暂亮起；默认显示最近更新 80 条（可选 40/80/120），随数量放大默认半径，进入/刷新时播放点→线→面→体动画。点击横幅展开既有详情接口返回的正文与元信息，保留受保护内容遮蔽并丢弃过期请求。

- 记忆星图改为可旋转的立体记忆球，支持同类分组、分类配色、呼吸/波纹/流光、悬停凸起及信息框、点击固定与缩放；球面网格与真实关联区分呈现，修复交互时重建画布造成的闪动，筛选收进抽屉；生命周期日志改为只读控制台，支持定时刷新、暂停更新、自动跟随及展开详情，保留既有筛选与脱敏接口。

- 根据 DeepSeek 首页与 Harness 实际页面调整明暗主题：浅蓝白底与淡网格、石墨黑底与柔和蓝光；侧栏、面板和抽屉加入适量磨砂玻璃层次，补齐页面进入、侧栏折叠与悬停动效，并适配减少动态效果偏好。

- 记忆筛选收拢为单一入口，提供带解释的类型/范围选项、明确的记忆条数和可逐个取消的条件标签；修复侧栏收起后文字溢出及预览页底部按钮超出视口。

- 记忆库改为单栏列表：统计收拢为摘要，集中类型/状态/范围/会话筛选并支持统一重置，详情改为点击后打开抽屉。

- 记忆库移除重复的独立侧栏，将类型及数量合并至列表筛选，统一桌面与窄屏入口。

- 首页采用居中人格展示与下方运行/成长分栏，调整标题、胶囊按钮与留白；按用户提供的画风和人设参考生成透明 Q 版头像，替换首页与小铺的鱼插画。

- 管理面板统一蓝白黑配色，图表与深色模式共用主题；移除装饰英文、重复说明与页脚标语，以留白和标题层级组织内容。

- 控制台改用分组式左侧导航，支持桌面折叠和窄屏图标栏，连接状态与刷新移至侧栏底部。

- 人格控制台接入历史版本回滚、差异比较与变化原因；安装时校验预览内容，按版本显示已安装状态；Dream 日志区分预算停止与完成，并显示调度开关。新增控制台接口需与 dashboard 同步更新，不涉及数据库迁移或配置变化（#82 / #83）。

### English

- #177 inventories existing policy keys in a SeekMemory-owned contract with ranges, modes, dependencies, version and descriptive-only profiles. Diagnostics report without rewriting configuration or activating new policies. AstrBot keys, defaults, persisted formats and runtime behavior stay unchanged; YAML is not a plugin runtime dependency.

- #198: Multiple platforms may share one memory store and Persona under the same stable subject key. Explicitly mismatched keys now receive 403 before capture, recall, Persona reads or task planning. Omitted keys retain the `owner_umo` default; no schema or public config keys change. Audit/separate legacy mixed-subject databases before reuse; rollback restores the former cross-subject access. Real DSH paid-model end-to-end verification is still pending.

- Complete pull-style task planning and host-supplied model-result commits for the optional #193 loopback entry. Only tasks issued by this process are accepted; existing evidence validation and Artifact CAS writes apply. Failures retain pending input and tasks are process-local; recall requests may narrow the service character and result limits without a new persisted format or public configuration. Real DSH host and post-extraction recall remain subject to separate verification.

- Move the #193 loopback memory HTTP transport and service composition into adapters/loopback while preserving the scripts/serve.py command; underlying exception text and unauthenticated database paths are no longer disclosed; new directories and token metadata are owner-only. In the initial version, cross-process extraction could not create a runnable ChatRequest: both pending plans and commits explicitly returned 501, and contract/smoke checks now mark unverified end-to-end scenarios incomplete rather than all passing. Endpoints, stored formats and public configuration are unchanged.

- #183 uses existing tree edges for multiple parents and removes unique-parent lookup and writes to the single-parent column. The old column remains inert; missing legacy edges trigger read-only flat-recall fallback without automatic migration. Depth, fan-out, visits and results are bounded, with query relevance, path distance and evidence support ranked before disclosure. Same subject/scope, current version and Source evidence remain hard guards. The internal rollout is off by default; no public configuration or schema change.

- Fix user messages being incorrectly deduplicated when event IDs are reused across sessions: RunRecorder keys completed and pending user writeback by the existing Source ID, preserving exact replay idempotency and public turn_id values. No data-format or configuration changes (#187).

- Group core domain implementations under `core/domain/` and the graph storage protocol under `core/port/`; legacy module imports and `core.ports` still resolve to the same objects. Remove the whole-file 40-line limit test for `main.py` while retaining entry-point ownership checks. Model calls, persisted formats and public configuration are unchanged.

- Add host-neutral run ID, result and time-range queries with a shared contract for AstrBot and standalone HTTP. The console locates recorded failure steps and marks unfinished or partial timelines. Preserve the allowlist, read-only boundary and response format, discard late query results, and add no database or public configuration changes.

- Fix implicit pruning of historical traces when starting or reading the standalone console; filter traces read-only without rewriting the original file. Handle HTTP connections concurrently while serializing management operations on the SQLite owner thread, so idle connections do not block normal requests. API, configuration, and data formats remain compatible.

- Add a local standalone console for HTTP-based memory inspection/editing, persona packs, and read-only diagnostics without starting AstrBot. API addresses and independent administrator tokens are configurable; tokens remain in page memory and require reconnection after disconnect or expiry. Add `SEEKMEMORY_CONSOLE_TOKEN` and standalone CLI options while preserving the host entry and data formats. The first version starts no maintenance workers and includes no remote deployment or import-task API.

- Clarify app pure rules, transitions, dispatch and write-back behind compatible entries; standardize bilingual source documentation and update mirrored responsibility/interface/verification maps. Storage and host adapters remain in place pending cross-module inventory.

- Retain process-local receipts after confirmed sending and retry only state, Source/projection and audit writes, including with speaking disabled and at shutdown. Surface storage failures, preserve old file state and derive stable IDs for new audit rows. No schema or historical-row changes; crashes may still lead to resend.

- Separate daily time/budget rules; report journal finish failure with completed counts, omit exception bodies, and isolate diagnostic failures.

- Prevent duplicate reinforcement after a successful commit followed by cache failure; repair from the latest head and retain uncommitted hits separately.

- Internal interfaces: add `app.domain` and centralize required capabilities in `app.ports`; document the provided/required interface inventory, logical complexity, and responsibility gaps in both languages. Existing import paths and implementation locations remain available; business rules, persisted formats, and public configuration are unchanged.

- Documentation: map core capabilities to existing tests, focused commands and evidence limits; clarify mixed test layers, fixture-weight/character-count metrics in the legacy benchmark, and report generation versus quality acceptance. Test, benchmark and runtime code remain unchanged.

- Internal hygiene: name algorithm thresholds/factors within their owning core files; relationship validation and trace reuse domain vocabularies, and interaction rules reuse existing default probabilities. Policy values, boundary comparisons, configuration and persisted contracts remain unchanged.

- Internal interfaces: split `core.interfaces` into the provided `core.domain` entry and required declarations in `core.ports`, removing lazy graph binding. Internal callers must update imports; existing domain implementation entries, policy values and outer contracts remain compatible.

- Internal architecture: move tree orchestration to `services.TreeService` and its storage/cache ports to `app/ports.py`; internal Python callers must replace `core.tree.Tree`. Host/management contracts, configuration, persisted formats, and existing read/write behavior remain compatible.

- Add complete persona-pack import/export compatible with legacy JSON, PNG artwork and license previews. Serve artwork through administrator authentication and validate packaging, size, dimensions, corruption and path boundaries. Preserve backups on update without changing Persona/Source schemas; export seed-only JSON before reverting to older code. Discard late cover reads after an import is replaced or cancelled. Character content and final artwork remain deferred.

- Read at most 120 graph nodes and 240 associations on load, display 80 nodes by default, and switch between 40/80/120 locally. Remove the 1,000-node option and background layout to avoid excessive prefetching.

- Bound graph reads in SQL and batch association queries; add a drawer-based keyboard list, focus and neighborhood actions, HTTP-compatible random persona-pack IDs. Database formats and public configuration are unchanged.

- Integrate the v0.5.0 AstrBot package layout, correct the built-in persona-pack path, and retain upstream action auditing and automatic test discovery. Verify persona packs, Dream history and restart recovery without additional database or configuration changes.

- Integrate the post-v0.4.3 host runtime while retaining persona-pack and Dream console wiring. Verify reload and failed-start retry, move console documentation into the bilingual tree, and expose allow-reply/skip-reply log filters. No additional database or configuration changes.

- Remove the graph count, relation filter, bottom keyboard list and duplicate detail action. Match floating-card detail buttons to their memory node colors with dark text on bright yellow and light green.

- Fade memory-sphere assembly highlights before the entrance clock stops, preventing permanently lit facets while retaining transient ripple illumination. Replace ochre and olive tones with clear yellow and light green in both themes.

- Tighten node halos and replace travelling heads/tails with one muted, continuous edge-pulse relay. Sweep the entrance left to right along branching mesh paths while the camera trails the frontier through exactly one counterclockwise turn in 6.6 seconds, pulling back and centering continuously without a separate final translation; support interaction takeover and reduced motion.

- Use higher-contrast luminous nodes and transient ripple/assembly facets. Show the 80 most recently updated memories by default (40/80/120 choices), scale the default radius with density, and assemble points → lines → faces → volume on entry/refresh. Expand annotations on selection using the existing detail API, retaining protected-content masking and discarding stale replies.

- Rework the memory map into a rotatable 3D memory sphere with category patches, muted colors, breathing/ripple/flow motion, raised hover nodes, annotations, pinned selection and zoom. Distinguish surface geometry from real relationships and avoid canvas recreation during interaction; move filters into a drawer. Present lifecycle logs as a read-only console with polling, pause, follow-latest and expandable details, retaining existing filters and sanitized APIs.

- Adapt light/dark themes from the live DeepSeek and Harness pages: icy-blue backgrounds and a faint grid, graphite surfaces and soft blue light. Add restrained frosted navigation, panels and drawers, plus page-entry, sidebar and hover motion with reduced-motion support.

- Consolidate memory filters into one entry with explained type/scope choices, explicit record counts and removable filter chips; fix collapsed sidebar text overflow and off-screen preview footer controls.

- Simplify the memory library to a single list with inline statistics, unified category/state/scope/session filters and reset, and on-demand detail drawers.

- Remove the duplicate memory-library sidebar and move category counts into the list filter, shared across desktop and narrow layouts.

- Recompose the home page around a centered persona and separate activity/history columns, with lighter headings, pill buttons and more whitespace; replace the home/store fish with a transparent chibi head generated from user-supplied style and character references.

- Unify the dashboard around blue, white and neutral black, including charts and dark mode; remove decorative labels, repeated introductions and footer slogans in favor of spacing and clear headings.

- Replace console top navigation with a grouped left sidebar, desktop collapse and a compact icon rail on narrow screens; move connection status and refresh to its footer.

- Connect persona rollback with version diffs and change reasons; validate previewed pack content before installation and show installed versions accurately. Dream distinguishes budget stops from completion and reports scheduling state. Ship the new console API and dashboard together; no database migration or configuration change (#82 / #83).

## 0.5.1 — 2026-10-28

### 中文

- 将树的唯一父节点和有界祖先查询归入 core 的只读领域规则，遇到环或多父节点歧义时停止；TreeService 保留写入协调，树边编码、已存数据和配置不变。

- 将指定记忆的纯触发/给出规则从兼容写入入口分开，解除上下文记录器的内部反向依赖，保留旧导入别名和规则行为。

- 完成后端及脚本英文在前的等义中文职责说明，修正命中、人格副本及秘密披露旧注释；同步最终模块能力、资源归属、恢复边界和验证入口，并说明保留较长编排文件的理由。纯注释修改校验非说明语法树一致。

- 离线脚本明确资源归属：人格写入总会关闭数据库，快照在完整备份并关闭连接后原子替换且失败保留旧文件，运行服务启动信息保存失败也关闭端口。规模及消融普通报告改用独立忽略目录，不覆盖历史。

- 纠正离线跑分口径：分开候选/最终命中、无答案误召回、含无答案题的噪声和字数；样本权重不再称为强化，旧人格综合分不作验收。固定语料、时钟、编号和基线，完整管线验证隐私，退化命令返回非零，普通输出不覆盖历史报告。

- 测试卫生：分开纯领域规则、数据库及抽取维护场景，图规则使用存储端口替身；core 契约固定认可的导出及原对象身份，不再要求内部新增名称自动对外公开。

- 测试入口逐文件独立进程发现，包含 `__main__` 后的测试，失败返回非零且继续收集结果；层级后缀优先，冒烟场景纳入发现并及时关闭临时存储。

- 跨模块卫生：统一已提交编号的最新版本缓存补偿并保留各用例计划和检查点计数；补偿中同编号新工作不会丢失。复用已证明等价的文本、JSON、版本准备及真实重复默认值，移除维护对召回实现的依赖，保留不同匹配语义及时间行为。

- 将观察到的机器人身份保存到真正拥有后台上下文的宿主对象，并在停止后清理钩子内部工具尝试关联，避免重启沿用旧回执；保留已有取消与清理顺序。

- 内部卫生：明确共享及 AstrBot 适配器 domain/ports，将钩子任意属性转发改为有限有类型宿主依赖，注册逻辑独立并保留旧别名、回调身份与顺序；规范双语职责说明，UTC+8 逻辑不变。

- 修复维护写入或缓存失败后重复生成自我印象及并列人格的问题：服务保留精确版本计划，提交成功后仅补缓存；旧缓存未修复时不推导新计划，预期版本冲突不覆盖新正文，人格补写不重复调用模型。

- 内部卫生：明确 maintain 的 domain/ports 和有类型版本计划，分开遗忘、聚类、印象、自我证据、人格及关系的准备规则与读写；保留原函数路径、原子范围、证据及算法行为，并标明未接入的反思能力。

- 修复指定记忆已记录但缓存失败后的重复正文注入与重复提交：纯查询检查数据库最新状态，待提交和仅需缓存补偿分别恢复；旧版本不能覆盖新正文，后台及停止前可纯补写。无结构或配置变更。

- 内部卫生：明确 recall 的 domain/ports 及纯查询、上下文记录入口，分开筛选、证据回退、披露和组装；预览不写入，宿主及后台在正文进入模型上下文时明确记录指定记忆，旧 build 默认行为保持兼容。

- 修复待处理队列重载失败时的部分视图，以及旧 JSON 保存失败时的输入丢失：先准备和保存再发布，原子替换文件，失败抛错并保留原视图；确认仅消费原行，保留新输入和不可变证据。

- 内部卫生：为 perceive 增加明确 domain/ports，分开话题规则、旧文件读写、消息转换、JSON 解析、去重、证据准备及抽取计划；保留原路径、提示词字节、时间及评分行为，同步双语职责说明。

- 保留诊断包装后的业务代码来源定位，避免日志指向包装帮助函数；位置回归检查验证真实文件、行及函数归属，继续检查正文隐私。

- 修复缓存重建或替换准备失败时丢失旧视图、连接初始化失败时未及时关闭的问题；分组提交与单次提交使用同一操作校验，诊断追加失败会明确抛错并保留已保存快照，宿主继续隔离诊断异常。无结构或配置变更。

- 内部卫生：增加 store 的 domain/ports 明确入口，分开连接组装、既有迁移步骤、纯序列化及记忆 SQL 模板；保留导入、迁移顺序、账本字节和所有持久化格式，明确共享连接与事务归属。

- 修复抽取部分提交、缓存及队列确认失败后的重复模型调用和记忆创建：保留进程内计划，分阶段补写并读取最新缓存版本；关闭抽取时仍可补写，停止前再次尝试。夜间整理失败也保留已完成的数量，无数据格式或配置变更。

- 内部卫生：增加 services 的 domain/ports 明确入口及实际依赖类型；分开管理查询与修改，抽出纯人格证据和版本规则，保留原导入及返回值，同步双语职责说明。

- 修复开口策略在 `wake_prefix` 为空时把每条群消息误判为「被 @」：映射层改为只认消息组件里指向 `self_id` 的 At，不再使用 `is_at_or_wake_command`。此前陌生人闲聊都会触发回复。
- 策略参数化：新增 `attention_policy_enabled`（总开关）、`attention_followup_rounds`（点名后陪聊轮数，默认 3）、`attention_owner_always_reply`（主人是否每条都回，默认开）；组合层从配置读取并传给 `DefaultAttentionPolicy`。
- 回归测试覆盖：At 组件识别、wake-all 不再算点名、主人开关、陪聊轮数。

### English

- Move unique-parent and bounded ancestor reads into core read-only tree rules, stopping on cycles or ambiguous parents; TreeService still coordinates writes. Stored edge encoding, data, and configuration are unchanged.

- Separate pure designated trigger/given predicates from the compatible recording entry, removing the context writer’s reverse implementation dependency while preserving old aliases and rule behavior.

- Complete English-first equivalent Chinese responsibility notes for backend and script entries; correct old hit/persona-copy/secret-disclosure descriptions. Align module capabilities, resource ownership, recovery limits and verification maps, documenting coherent long orchestrators. Comment-only edits preserve the non-docstring AST.

- Clarify offline-script resource ownership: persona writes always close storage; snapshots close connections before atomic publication and preserve old backups on failure; endpoint-metadata failures close the listener. Ordinary scale/ablation reports use independent ignored directories without replacing history.

- Correct offline evaluation: separate candidate/final hits, negative-query false positives, noise including negatives and character counts. Fixture weights are not reinforcement and the legacy personality composite is not an acceptance gate. Fix corpus/clock/IDs/baseline, exercise full-pipeline privacy, fail on regressions and preserve historical reports.

- Test hygiene: separate pure domain rules from database/extraction/maintenance flows and test graph rules with a storage-port fake. Core contracts protect an explicit approved export/identity surface instead of automatically publishing new internal names.

- Discover tests per file in isolated processes, including definitions after `__main__`; failures return nonzero while collecting all results. Explicit layer suffixes take priority, and the smoke scenario participates in discovery with scoped temporary-store cleanup.

- Cross-module hygiene: share latest-head committed-ID cache repair while retaining use-case plans and checkpoint accounting, preserving same-ID work arriving during repair. Reuse equivalent text/JSON/revision preparation and actual duplicate defaults; remove maintenance imports of recall implementations without changing distinct matching or time semantics.

- Store the observed bot identity on the host that owns background contexts and clear hook-local tool attempt correlations after shutdown, preventing old receipts from surviving restart while preserving cancellation and cleanup order.

- Internal hygiene: add shared/AstrBot adapter domain/ports, replace arbitrary hook attribute forwarding with finite typed host dependencies and separate registration while preserving aliases, callback identity/order and UTC+8 logic; clarify bilingual responsibility comments.

- Retain exact maintenance revision plans across failed commits/cache updates, preventing repeated self-impressions or parallel personas; committed writes retry cache only, stale views block new planning, conflicts preserve newer text and persona compensation never repeats model calls.

- Internal hygiene: add explicit maintain domain/ports and typed revision plans, separating forgetting, clustering, impression, self-evidence, persona and relationship preparation from I/O while preserving imports, atomicity, evidence and algorithms; document unwired reflection accurately.

- Prevent repeated designated-body injection/commits after cache failure: pure queries check the latest database state, pending commits and cache-only repairs resume separately, stale revisions cannot overwrite new text, and background/shutdown can compensate without model calls. Schema/configuration are unchanged.

- Internal hygiene: add explicit recall domain/ports, pure queries and context-recording entries; separate selection, evidence fallback, disclosure and assembly. Preview stays read-only; host/background paths explicitly record designated bodies when included in model context, preserving legacy build defaults.

- Preserve the old pending view on failed queue reloads and legacy JSON saves: prepare/persist before publication, replace files atomically and raise on failed mutations; confirmation consumes only original rows while retaining new input and immutable evidence.

- Internal hygiene: add explicit perceive domain/ports and separate topic rules, legacy files, row conversion, JSON parsing, deduplication, evidence preparation and extraction planning, preserving import paths, prompt bytes, time and scoring behavior with mirrored responsibility docs.

- Preserve business source attribution through transparent diagnostic wrappers; location checks verify actual file, line and function ownership while retaining payload-privacy assertions.

- Preserve the previous cache view when rebuild/replacement preparation fails and close connections after failed initialization; validate the same operation vocabulary for group/single commits, and raise failed diagnostic appends while retaining the saved snapshot. Host-facing tracing remains fail-open; schema and configuration are unchanged.

- Internal hygiene: add explicit store domain/ports entries and separate connection composition, existing migration steps, pure serialization and Artifact SQL templates, preserving imports, migration order, ledger bytes and persisted formats while clarifying shared-connection/transaction ownership.

- Fix repeated model calls and memory creation after partial extraction commits, cache failures or queue-confirmation failures: retain process-local plans, resume unfinished writes and refresh the latest cached head, including with extraction disabled and before shutdown. Failed dream runs retain completed counts; persisted formats and configuration are unchanged.

- Internal hygiene: add explicit services domain/ports entries and actual dependency types; separate management reads from commands and extract pure persona evidence/revision rules, retaining imports and return shapes with mirrored responsibility documentation.

- Fix the attention policy treating every group message as an @-mention when `wake_prefix` is empty: the host mapping now only accepts a real `At` component targeting `self_id` instead of `is_at_or_wake_command`. Previously ambient stranger chatter triggered replies.
- Make the policy configurable: `attention_policy_enabled` (master switch), `attention_followup_rounds` (follow-up rounds after being called, default 3) and `attention_owner_always_reply` (reply to every owner message, default on); composition reads them into `DefaultAttentionPolicy`.
- Regression tests: real At detection, wake-all is not a mention, owner switch, follow-up rounds.

## 0.5.2 — 2026-10-28

### 中文

- 修复宿主钩子被同名闭包互相覆盖的问题：`_register` 生成的包装函数原来全部叫 `handler`，而 AstrBot 用 `module + __name__` 生成 handler 唯一名，导致只有第一个 hook（`inject_memory`）注册成功，`attention_gate` 等全部丢失——开口策略因此从未真正执行。现在每个 hook 显式设置 `__name__`，并加源码级回归断言。
- 现象对照：升级到 0.5.x 后线上 30 分钟 172 条入站 / 94 条回复 / 0 条策略决策；修复后 `attention_gate` 正常拦截陌生人闲聊。

### English

- Fix host hooks overwriting each other because every wrapper closure was named `handler`: AstrBot derives the unique handler name from `module + __name__`, so only the first hook (`inject_memory`) registered and `attention_gate` was lost, meaning the attention policy never ran. Each wrapper now sets `__name__` explicitly, with a source-level regression assertion.
- Symptom: after upgrading to 0.5.x the live instance produced 172 inbound events / 94 replies / 0 attention decisions in 30 minutes; after the fix `attention_gate` intercepts ambient group chats again.

## 0.5.3 — 2026-10-28

### 中文

- 修复 `AttentionHooks` 访问 `_may_observe` 抛 `'Main' object has no attribute '_may_observe'`：该 helper 在 `host.hooks` 上，不在宿主本身；现在显式委托 `host` 或 `host.hooks`，并加回归测试。

### English

- Fix `AttentionHooks` raising `'Main' object has no attribute '_may_observe'`: the helper lives on `host.hooks`, not the host object; it now delegates explicitly and has a regression test.

## 0.5.0 — 2026-10-28

### 中文

- 修复 Source 回查的新鲜度排序：带时区时间戳与本地时间混用时，按实际经过时间计分，避免近期消息被当成旧消息；无时区时间按本地时间解释，不修改历史数据或配置。
- 修复印象合并的部分提交和成功误报：强化或改写旧印象与退役新印象通过同一事务提交，成功后再更新缓存；写入失败和版本冲突由服务层记录。两条变更统一按 merge 审计，沿用现有数据库格式（#138）。
- 新增默认关闭的主动决策纯策略，显式处理到期时间、安静窗口、冷却、重试、忽略连击退避和最大尝试次数；有界选择器优先派发最早到期会话，其余保持待处理。
- 扩展 `runtime_episodes` 保存无正文的动作尝试与终态；重复回调幂等，每个 action 最多保留一个终态，并沿用现有保留清理。
- 新增 `AgentRuntime.schedule_proactive()` 和 AstrBot `proactive_idle_seconds` 排期入口；主动策略从纯策略接到真实 worker。宿主发送动作也进入 action ledger，成功/失败均形成无正文终态。
- 将 AgentRuntime 默认注意力收敛为单一 `DefaultAttentionPolicy`：主人/私聊/直接提及回复，非主人直接提及后按说话人保留 3 轮后续回复；移除默认路径中的额度、preset、阈值、关系/热度信号和场景提示，策略结果只通过 `AttentionDecision` 向 Runtime 返回通用状态补丁。
- 收口 Runtime action 链路：新增 `ActionExecutor` 统一 attempt/terminal 与 `ActionPort` 执行，`ActionMessageSender` 仅作为 `SEND_TEXT` 兼容适配器；AstrBot 发送/工具审计统一走 ActionExecutor，不再直接操作 ledger。

### English

- Fix Source recall recency ranking when offset-aware timestamps are mixed with local time: score actual elapsed time instead of treating recent messages as old. Naive timestamps use local time; stored data and configuration are unchanged.
- Fix partial commits and false success in impression consolidation: updating the existing impression and retiring the incoming one share a transaction, with cache updates after commit. Write failures and revision conflicts reach service-layer error handling. Both changes are audited as merge operations using the existing database format (#138).
- Add a default-closed pure proactive policy for due times, quiet windows, cooldown, retry, ignored-streak backoff and maximum attempts. Its bounded selector dispatches the oldest eligible sessions first and leaves the rest pending.
- Extend `runtime_episodes` with content-free action attempts and terminal outcomes. Duplicate callbacks are idempotent, each action keeps at most one terminal outcome, and existing retention cleanup applies.
- Add `AgentRuntime.schedule_proactive()` and the AstrBot `proactive_idle_seconds` scheduling entry so the pure proactive policy reaches the real worker. Host send actions now enter the action ledger with content-free success/failure terminals.
- Collapse the default AgentRuntime attention path to one `DefaultAttentionPolicy`: owner, private, and direct attention reply; a non-owner direct interaction retains a per-speaker three-round follow-up window; quota, presets, thresholds, relationship/heat signals, and scene hints are removed from the default path. Policy results return a generic state patch through `AttentionDecision`.

- Collapse the runtime action path: `ActionExecutor` now owns attempt/terminal coordination around `ActionPort`, while `ActionMessageSender` is only a `SEND_TEXT` compatibility adapter. AstrBot send/tool audit now goes through ActionExecutor instead of touching the ledger directly.

## 0.4.3 — 2026-10-27

### 中文

- 开口策略改为「主人必回、陌生人只在被 @ 或叫名字时回，且点名后陪聊 3 轮」：新增 `quota_gate` 纯函数（私聊/主人恒放行、点名刷新额度、普通消息消耗额度），修复 `stranger_quota_mode=off` 时连 @ 也被拦、以及 WAIT 决策不消耗额度的问题；新增 `attention_address_names`（默认「大肥鱼,肥鱼」），叫名字等同被点名。配置：`stranger_quota_mode=fixed:3`、`attention_thresholds={"owner_cooldown_seconds": 0}`。

### English

- Attention now means: the owner always gets a reply; strangers only when @-mentioned or called by name, then three follow-up rounds. Add the pure `quota_gate` (private/owner always allowed, mention refreshes quota, ambient messages consume it) and fix two bugs: `stranger_quota_mode=off` blocked even @-mentions, and WAIT decisions never consumed quota. Add `attention_address_names` (default `大肥鱼,肥鱼`). Deployed config: `stranger_quota_mode=fixed:3`, `attention_thresholds={"owner_cooldown_seconds": 0}`.

## 0.4.2 — 2026-10-27

### 中文

- 修复运行时交付与恢复：冷却从实际发送完成计时，失败从实际失败时刻退避；普通和延迟回复仅确认本轮覆盖的消息。延迟任务取消或重启后仍可有限重试，轮询与直接调用共用并发上限。复用现有会话状态字段，无数据库迁移或新增配置；宿主不再用待抽取队列长度推算未读数。AstrBot 通过同一适配层时间钩子统一为 UTC+8，新时间带 +08:00 标记，内核读取格式和历史 Source 保持不变；没有时区的旧值保留原样。
- 记忆感知的开口策略默认开启：AstrBot 事件经 `adapters/astrbot_event.py` 映射为 `RuntimeInput`，`adapters/astrbot_attention.py` 调策略后放行/`stop_event`；预设 quiet/balanced/chatty/intimate，陌生人额度按关系与配置，场景提示注入系统提示。group_guard 与 persona_gate 因此停用，由 SeekMemory 接管；连发合并与主动私聊仍由 message_merger / ping 插件负责（等 #116/#117）。基础件：`RuntimeInput` 向后兼容扩展多平台字段（scene/conversation_id/thread_id/role/addressed/reply_to_me 等，scene 预留 comment 评论区）；新增 `adapters/astrbot_event.py`（宿主事件→RuntimeInput 纯映射）与端到端策略测试；新增 `app/runtime/signals.py`（关系/相关度/热度/时间窗信号）、`attention.py`（纯函数策略，硬条件优先、主人冷却、陌生人关系额度）、`scene_hints.py`（时间/身份/亲疏提示）、`topics.py`（主动话题候选与冷却过滤）。只新增契约与纯函数，不改变线上行为（#123）。
- 事件分层决策：暂不引入 HostEvent/ContentPart/EventCodec，宿主适配层直接产出扩展后的 `RuntimeInput`；演进触发条件见 `docs/zh/architecture/event-contract.md`。

### English

- Memory-aware attention is on by default: AstrBot events map to `RuntimeInput` via `adapters/astrbot_event.py`, `adapters/astrbot_attention.py` runs the policy and allows/`stop_event`s; presets quiet/balanced/chatty/intimate, stranger quota by relationship and config, scene hints injected into the system prompt. group_guard and persona_gate are retired in favour of SeekMemory; message merging and proactive DMs stay in the message_merger / ping plugins until #116/#117. Groundwork: backward-compatible multi-platform fields on `RuntimeInput` (scene/conversation_id/thread_id/role/addressed/reply_to_me, with `comment` reserved for comment sections); add a pure host-event mapper (`adapters/astrbot_event.py`) and end-to-end policy tests; new pure modules `signals.py` (relationship/relevance/heat/window), `attention.py` (hard conditions first, owner cooldown, stranger quota by relationship), `scene_hints.py` (time/role/closeness hints) and `topics.py` (proactive topic candidates with cooldown filtering). Contracts and pure functions only; no live behavior change (#123).
- Event layering decision: no HostEvent/ContentPart/EventCodec yet; host adapters emit the extended `RuntimeInput` directly. Evolution triggers are recorded in `docs/zh/architecture/event-contract.md`.

- 修复 seed 人格注入被 180 字上限截断：`_persona_sentence()` 不再复用单条记忆的清洗函数，人格整段进入常驻层，长度只由注入预算约束；新增 `scripts/bootstrap_persona.py`（含 `--dry-run`）与回归测试 `tests/test_persona_injection.py`（ISSUE-0034 / PR-0034）。

- 新增 Dream 分诊 tradeoff 评估：冻结 40 个合成主题，跑生产 `DreamCycle -> IngestService.flush` 路径，用确定性 fake provider 记录调用、token、分诊选择、抽取量、重要事实召回、错误记忆/重复率、bot 行为/自我印象覆盖和 pending 数量/年龄，并对比 `cc814ce` 与 `d9fc248`。当前按预注册阈值判为 `NOT_ACCEPTED`：调用 -80.0%、token -72.8%，但重要事实召回 65.2%、自我印象覆盖 0/1，pending 每晚线性增长 8 个主题。不修改分诊算法，不新增服务/表/写入路径。

- 修复 Windows 补充验证发现的问题：状态接口定义补齐已有的原文辅助检索预算字段，90 天模拟重启后正确关闭数据库连接，宿主测试按初始化权限和当前运行入口验证消息捕获及记忆注入。记忆注入异常日志仅记录异常类型，避免泄露原文或路径。实际接口响应、数据库格式和配置保持不变。

- 将仓库约定拆分为 repo skill 与四份主题 reference，通过 Codex/Claude Code symlink 共用；简化 PR 模板以收集范围、验证和兼容性证据。扫描器待 UI 规则明确后再加入。PR CI 继续全量检查，本地验证按风险选择。

### English

- Fix runtime delivery and recovery: cooldown starts at confirmed send completion, backoff starts at failure, and normal/deferred replies acknowledge only input covered by that run. Deferred work remains recoverable with bounded retries after cancellation or restart, and scans/direct calls share a concurrency limit. Existing session fields are reused without database migration or new configuration. The host no longer infers unread counts from the extraction queue. AstrBot uses one adapter time hook for UTC+8 with an explicit +08:00 offset on new timestamps, preserving kernel read formats, historical Sources, and legacy values without timezone information.

- Fix seed persona injection being truncated at 180 characters: `_persona_sentence()` no longer reuses the per-memory cleaner, so the whole persona reaches the pinned layer and only the injection budget bounds it; add `scripts/bootstrap_persona.py` (with `--dry-run`) and the `tests/test_persona_injection.py` regression suite (ISSUE-0034 / PR-0034).

- Add a Dream triage tradeoff evaluation: a frozen 40-topic synthetic corpus runs the production `DreamCycle -> IngestService.flush` path with a deterministic fake provider and records calls, tokens, triage selection, extraction yield, important-fact recall, modeled false-memory/duplicate rates, bot-behavior/self-impression coverage and pending count/age, comparing `cc814ce` with `d9fc248`. The pre-registered thresholds currently return `NOT_ACCEPTED`: calls -80.0% and tokens -72.8%, but important-fact recall 65.2%, self-impression coverage 0/1 and pending growth of 8 topics per night. No triage algorithm change, new service/table or write path.

- Fix findings from supplemental Windows validation: declare the existing Source recall budget fields in the status contract, close reopened database connections in the 90-day simulation, and exercise message capture and memory injection through initialized access policies and current runtime boundaries in host tests. Memory injection error logs now record only the exception type to avoid exposing message text or paths. Actual API responses, database format and configuration remain unchanged.

- Split repository guidance into a repo skill and four focused references, shared through Codex and Claude Code symlinks; simplify the PR template to collect scope, verification and compatibility evidence. The UI scanner is deferred until its rules are settled. PR CI remains comprehensive; local checks are selected by risk.

## 0.4.1 — 2026-10-25

Persona foundation：seed 人格初始化、Dream 人格增量合成、同一 lineage 回滚和 90 天生命周期回归。

- **Persona file bootstrap**：新增 persona 文件 schema、corpus 质量门、seed provenance 和单一直系人格链；
  seed 只初始化一次，不伪造 Source，不复制完整 corpus 到后续 revision。
- **Dream persona synthesis**：Dream 基于 active persona、self-impression 和 shared memory 摘要做增量人格 revision；
  每周期最多一次模型调用，失败保留旧人格，默认 7 天间隔。
- **Rollback API**：`POST manage/rollbackPersona` 从历史 revision 创建新的 active revision，不删除历史。
- **测试**：新增 90 天 fake-clock 生命周期、配置/时间边界、失败原子性、Provider 响应兼容和 90 天安全测试骨架。
- 新增 `persona_synthesis_enabled` / `persona_synthesis_interval_days` 等配置；无数据库 schema 迁移。

- Added memory-first Source evidence recall: when Artifact selection is weak, one bounded recent
  Source query can discover derived Artifacts through the existing disclosure path. Source text is
  internal evidence only and never enters the prompt; `source_recall_enabled=false` restores the
  old path.
- Added exact extraction `WriteOutcome`/`usage_snapshot()` accounting and `dream_max_calls` as the
  primary Dream call budget. `dream_token_budget` remains an optional secondary guard; turn-only
  extraction chunking and committed-work maintenance are preserved.
- Added deterministic Dream-only importance triage before provider resolution. High-value topics
  are selected locally; low-value topics remain pending and unmarked. Normal nightly/idle FIFO
  selection is unchanged. The known tradeoff is narrower self-impression coverage.
- Dream triage now packs same-session prepared topic chunks into one extraction call within
  `dream_batch_tokens` (default 6000); cross-session batching remains out of scope.
- Multi-topic Dream batches now require evidence IDs from one topic on every extracted
  item so lineage stays scoped to cited Sources; single-topic legacy fallback is unchanged.
- Dream triage now scores user corrections and behavior-relevant paired assistant replies,
  allowing bot behavior scenes to feed the existing self-impression path without converting
  generic or assistant-only messages.

- Invariant hardening: scoped identity dedupe, source identity, failure recovery, oversized topics,
  privacy output, reinforcement truth, lineage/cache consistency, temporal validity, migration and continuity.
- Assistant replies now enter the extraction projection; repeated bot behavior creates self-impressions and
  the weekly/dream path composes persona only from bot:self artifacts with a stable id.
- Batch merge and lifecycle expiry now use atomic multi-artifact transactions.
- 新增 Source-backed pending 投影与容量治理：旧 `pending.json` 可无损迁移到
  `extraction_state`，重启后按 Source 重建且不再按 200 行静默截断；纯 Governor
  统一输出 normal/pressured/saturated/protective 及抽取、降级、过期清理和告警动作。

- 新增默认开启的本地 BM25 混合召回：标准库字符 bigram、正文/标签倒排索引、
  可见池统计隔离及缓存版本失效；聊天与诊断复用检索器，权重经对照校准为 1.0。
  补充独立验收，配置 `bm25_enabled=false` 可恢复原检索；本次不引入模型、联网检索、数据库迁移或运行依赖。

- WebUI 补充话题队列、抽取策略与 checkpoint 待提交计数；区分记忆主体/说话人及事件时间，直观展示逐条披露级别。
  同步 OpenAPI、生成类型和前后端测试，旧记录缺失信息保持未知。

- 简化 WebUI 日志、路由状态查询、前端筛选/页面状态、Mock 数据及发布资源检查的控制流；
  启用嵌套三元表达式 lint 拦截与正反例验证，保持接口和运行行为不变。

- 同步上游 v0.3.1 的话题缓冲、主体归属和事件时间，适配运行页计数及话题抽取日志，保留取消时缓冲。

- 同步上游 v0.3.0：保留积压触发、WriteOutcome、统一提交、原子 checkpoint 与主体披露判定；
  适配 WebUI 阶段日志和只读诊断，补测无模型配额、会话失败隔离及取消时消息保留。

- WebUI 更新为冷蓝主题：统一浅深色 token、标题区域、统计卡、导航与详情层次；新增语义徽章配色，
  保持 MVVM 和组件适配边界，补充桌面/手机预览，图片继续存放在独立资源分支。

- 合并上游 v0.2.0 Artifact 内核；WebUI 统一使用上游提交、版本与证据链，保留 subject_id。
  抽取按会话选择模型，checkpoint 纳入调度与卸载生命周期，Release 补充 `app/` 运行模块。

- 使用 `z.looseObject()` 替换弃用的 `.passthrough()`，保持头部扩展字段；新增弃用 API 的 lint 拦截。

- 新增 OpenAPI 3.1 管理契约与生成传输类型，连接 Zod、Mock、真实后端响应及 CI 漂移检查；
  生成器独立使用 TS 5 编译器 API，应用保持 TS 7 严格检查，开发依赖不进入发布包。

- 开发与发布说明沿用中文，统一新增代码注释、业务日志和管理提示的语言，保留接口标识及英文版指南。

- 日志新增真实模块/文件/函数/行号、业务阶段、耗时、结构化字段和脱敏异常位置；
  任务 ID 自动贯穿阶段，前端支持级别/模块/业务字段筛选，兼容旧日志。
- 补齐九种记忆类型和诊断命中/空结果预览；预览图片迁至独立资源分支，代码 PR 仅引用图片。

- 新增宿主原生 WebUI：记忆库、运行与任务、召回诊断、生命周期日志；独立 Mock 无需启动 AstrBot。
- 记忆库覆盖六种 Artifact 家族、三种 scope/状态、来源会话筛选、版本/blob、证据与账本。
- 支持 JSON 内容修订、范围调整、遗忘/恢复与旧内容载入；版本冲突检测和账本写入使用同一事务。
- 手动抽取、每周整理和取消与定时任务共用单任务执行器；持久化生命周期、异常中断和脱敏错误。
- 修正抽取失败/取消、会话数量限制和抽取期间新消息的缓冲保留；热重载时清理任务、路由、数据库。
- 默认数据库路径使用 AstrBot 数据目录 API，兼容 Windows 与自定义部署路径。
- 前端采用 TypeScript 7 严格检查、Oxlint、Oxfmt 与 Zod，隔离业务状态和 UI 适配层。
- 工作台筛选与任务确认收敛到 ViewModel；写入后刷新覆盖旧请求，取消操作固定目标任务。
  新增实际 React hook 回归测试及 Oxlint 分层规则的正反向测试，防止视图绕过适配层。
- 新增 Release 打包：发布时构建前端，只分发后端运行文件、静态产物及许可证。
- 安装入口从源码克隆调整为 Release 的 `astrbot_plugin_seekmemory.zip` 附件；
  源码 ZIP/tar.gz 和 Git 克隆保留开发源码，不含前端产物。详见 README 的安装说明。
- 入口映射：原“插件配置”继续用于配置；记忆操作改从“插件卡片 → 插件视图”进入。
  页面与截图见 [WebUI 使用说明](docs/zh/guides/webui.md)。

## 0.4.0 — 2026-10-23

人格与印象的进化改成每天一次的「梦境」；上下文开始有预算。

- **梦境周期（ISSUE-0030）**：白天只把对话写进缓冲，不再抽取、不再修订印象；
  到 `dream_time`（默认 03:30）一次跑完：逐话题抽取 → 遗忘/合并/修订印象 → 沉淀人格
  → 落一条 `dream_runs` 台账。台账主键是日期，当天已完成的直接跳过（幂等）；
  中途失败保留待抽取行，下次从断点续跑。`decide_flush(dream_only=True)` 放在所有
  分支之前，杜绝 0.3.1 里 backlog 绕过白天开关的问题。
- **上下文预算（ISSUE-0031）**：新增 `ContextBudget`（注入字数、系统提示字数、
  群聊流水条数、历史条数）与 token 估算；注入预算有单一来源，面板可见。
  实测语料 248→166 对时人味 3.79→3.77（等价），单轮输入省约 1.5k tokens。
- 面板状态接口新增 `dream` 与 `budget` 两块。
- 测试：新增 `tests/test_dream.py`（12 条），全量 279 条。

## 0.3.1 - 2026-10-21

Topic buffer and attribution hardening.

- Group chat sources continue to be captured and extracted as shared memories.
- Typed DialogueTurn buffer with topic segmentation and 24h TTL trigger.
- Extractor now records subject_kind/subject_id and event_at.
- Artifact created time uses event time with Source timestamp fallback.
- Added validity date normalization and owner-id resolution.

## 0.3.0 - 2026-10-21

Backlog hardening and retrieval boundary.

- Backlog flush ignores the worth_now gate after a quiet window.
- Session-safe draining prevents unprocessed sessions from being dropped.
- All production writes now use CAS commit with versions and audit.
- Checkpoint state events commit atomically with their revision.
- Recall applies subject-aware disclosure before assembly.
- RetrievalCandidate reserves a lexical signal for future BM25.

## 0.2.0 - 2026-10-21

Artifact kernel foundation and online cutover.

- Source is the immutable truth; user and assistant replies are persisted.
- Artifact writes use CAS commits, append-only versions and version-level evidence.
- Added subject_id, state_events, 30-minute checkpoints and universal disclosure.
- Added the ChatModel boundary and wired extraction through the new commit path.

## 0.1.9 — 2026-10-21

说话方式与调用可见性。

- **说话方式**：允许偶尔两三句、也允许两个字；答完顺口问一句。语料 169 → 203 对，
  新增反问/极短/絮叨/自我插入/岔开五类。实测（47 条场景、2 采样）：
  长度标准差 4.2→7.2、反问率 21%→36%、语气词 26%→38%、>25 字比例 0→9%。
- **记忆调用日志**：每轮记一条「唤起档位 / 命中条数 / 注入字数」到
  `plugin_data/seekmemory/calls.jsonl`（不记内容），供监控统计"什么情况下翻记忆"。
- 监控报告新增「记忆调用」一节：none/strict/loose 分布、翻到东西的比例、平均字数。
- 测试 165 → 167。

## 0.1.8 — 2026-10-21

版本链的三处修正，让它真的能用：

- **修订判定改看包含度**：旧印象是新印象的雏形（`contain ≥ 0.45` 且 `dice ≥ 0.3`）就出新版本；
  原来只看 Dice，`他有点倔 → 他有点倔，嘴上不饶人` 会被判定为"不相关"而不修订。
- **并入后退休**：新印象并进旧印象后，刚写的那条标 `merged` 并移出缓存，
  不再出现"同一件事两条印象"。
- **轨迹措辞**：注入里只补「（以前觉得…）」，不再重复现在；时间说人话
  （几天前 / 几周前 / 几个月前）。示例：
  `你印象里他嘴上不饶人，其实是怕麻烦（以前觉得有点倔）。`
- 测试 165 条。

## 0.1.7 — 2026-10-21

把版本链做实：印象改过之后，她知道自己以前怎么想。

- **`versions` 表**：每次落库都留一份（entity + revision + payload blob + 头信息），
  旧 revision 不再被覆盖。
- **`DB.history(id)`**：读一条记忆的版本链（旧→新）。
- **印象轨迹**：同一条印象有 ≥2 版时，注入里会带「（以前觉得…，现在觉得…）」；
  没变过就不显示。
- 测试 162 → 165。

## 0.1.6 — 2026-10-21

把记忆的层级结构定下来：**人格 > 印象 > 记忆 > 事实**。

- **印象分人**：跟谁说话就调出对那个人的印象（`pinned(cache, subject)`）。
  对你说话调对你的印象，对 12345 说话调对 12345 的印象，不混。
- **组装按层级排序**：人格 → 印象（最多 2 条）→ 场景 → 细节 → 事实 → 例子。
  同一层内保持相关性顺序。
- **超预算时按层级砍**：先砍例子，再砍事实、细节、场景——事实最先被牺牲，
  人格与印象最后。
- 测试 157 → 162。

## 0.1.5 — 2026-10-21

群聊记忆改为**按人归属**：群聊本身不是隐私边界（大家都在），所以不按会话隔离，
按说话人归属。

- 群聊记忆写 `scope=shared`、`said_by=<说话人 QQ>`；一个批次有多个说话人时
  payload 记 `speakers` 列表、`said_by=group`。
- 私聊记忆仍是 `private`，只归那个会话。
- 抽取 prompt 明确：群里别人的事正文要写清是谁说的（QQ 或称呼），"他"只指主人。
- **常驻层只放关于主人的印象**（`said_by=owner`）：群里的印象属于某人，
  不能混进她的全局画像。
- 测试 156 → 157。

## 0.1.4 — 2026-10-21

记忆系统开始观察群聊，但严格按群隔离。

- **群聊写入**：新增 `observe_groups`（默认开），群里说的话也进抽取，每条带
  会话归属与说话人；写进去的记忆 `scope=private`，**只在该群可见**，不进私聊、
  不进别的群。
- **按会话抽取**：缓冲按会话切开分别抽（一次最多 6 个会话），避免多个群混成一批
  导致归属丢失。
- **人格不串**：每周人格沉淀只吃主人私聊的印象，群里的印象不会进全局人格。
- 读路径抽成 `recall/pipeline.py`，`main.py` 回到 273 行的插件胶水层。
- 测试 152 → 156。

## 0.1.3 — 2026-10-21

抽取回到"夜间批量为主"，白天只在值得时补一次，控制调用与噪声。

- `idle_flush_seconds` 默认改为 **0**（关闭白天纯空闲抽取），夜间 23:50 批量抽取为主力。
- 白天若要提前抽，需同时满足：攒够 8 条、这批对话里有计划/日期、稳定事实或强情绪
  信号（`perceive.absorb.worth_now`），且每天最多 2 次（`max_flushes_per_day`）。
- 实测单次抽取成本：4 条对话约 617 prompt tokens（384 命中缓存）；120 条约 2705
  （1536 命中）；completion 0~300。夜间一次批量比分多次便宜。
- 测试 147 → 152。

## 0.1.2 — 2026-10-21

打磨"什么时候用记忆"：之前每句话都走一遍检索、印象只增不改。

- **唤起分档（`recall/intent.py`）**：寒暄、问时间、操作类请求 → 不检索，只给常驻层；
  「还记得/上次/我叫什么」与情绪类 → 放宽检索（k+2、阈值 0.3→0.2、预算 ×1.4）；
  其余正常检索。
- **主动浮现（`recall/drift.py`）**：没有线索时按"越近、情绪越强、越重要、越久没提"
  加权偶尔想起一件事；shadow、secret、冷却中的不浮现。
- **印象修订（`maintain/impression.py`）**：新印象和旧印象高度重合时不再堆一条，
  而是改旧印象——同一句只加权重与命中数；换了说法就出新 revision，
  旧版本进 blob 与账本。
- 测试 132 → 147，三基准数字不变。

## 0.1.1 — 2026-10-21

让记忆系统真的被用上：之前抽取只在半夜跑一次，且只抽"印象"，导致生产上长期是空库。

- **抽取口径改为四层**：fact / scene / detail / impression 都要，事实（名字、地点、
  时间、计划、关系）不许漏；条数上限 3 → 6。
- **抽取必须给 tags**：3~6 个中文关键词，供证据闸门使用。此前生产抽取不产标签，
  闸门最有力的一维在真实数据上是空的。
- **空闲抽取**：聊完安静 180 秒、且攒够 4 条，就在后台抽一次，不再等深夜；
  夜间 23:50 仍保留作兜底。两个参数都可配（`idle_flush_seconds` / `min_pending`）。
- **缓冲落盘**：未抽取的对话写到插件数据目录 `pending.json`，容器重启不再丢。
- 抽出 `perceive/buffer.py`、`perceive/absorb.py` 两个模块，`main.py` 回到插件胶水层
  （370 → 267 行）；测试 122 → 132。

## 0.1.0 — 2026-10-21

首个可用版本。作为 AstrBot 插件接入 QQ，记忆链路端到端跑通。

### 记忆

- **Artifact 模型**：10 字段公共头（id / family / revision / state / scope / lineage /
  strength / time / said_by / shareable）+ 类型化 payload；六个 family（memory / example /
  persona / media / secret / designated）；记忆分 fact / scene / detail / impression 四级。
- **遗忘曲线**：`R = e^(−t/S)`，`S` 由基准天数、权重、命中次数、形态、情绪共同决定；
  定时衰减，重要记忆留下、琐事忘掉。
- **检索打分**：字面重合、标签、情绪、权重、新鲜度五维 + 激活扩散，减去近期已用与过热惩罚，
  留 10% 随机探索。大库下走倒排二元组索引，实测 10ms 量级。
- **相关性闸门**：只认相关性证据（字面 / 标签 / 情绪 / 激活），权重与新鲜度只参与排序、
  不能单独让一条记忆过门；不相关就返回空。检索层噪声 81% → 40%。
- **常驻层**：人格与印象层固定注入（38 字/轮），不经过闸门——「你觉得我这个人怎么样」
  这类零字面问题靠它接住。
- **组装**：头（人格 / 印象 / 最相关）/ 中（摘要 / 事实 / 例子）/ 尾（最近两轮），
  按预算裁剪并在标点处截断，防 lost-in-the-middle。
- **写入侧建边**：同 scope 相似度建 similar 边、同日建 temporal 边，出度上限 5，fail-open。
- **人格沉淀**：每周把稳定的 impression 拼成第二人称 persona，旧版本标 merged，写账本。
- **scope 隔离**：private 只给归属会话，shared 全放，shadow 只输出遮蔽句；指定记忆
  三条硬条件（私聊、触发词、未给过）才交付正文。

### 存储与审计

- 内容寻址 blob（sha256）、不可变修订、哈希链账本（`self_hash = sha256(prev + payload)[:16]`）。
- 只有 `store/db.py` 写 SQL；`core/` 不依赖上层；全链路 fail-open。

### 评测

- `run.py` 像人指数 100/100（已饱和，见 ISSUE-0019）、1000 条记忆压缩 850×。
- `scale.py` 8 用户 / 60 天 / 2400 条：每轮 13 字、232×、召回 5/6。
- `ablation.py` 组件消融 + `no_gate` 对照。
- `large_e2e.py` 6 种人格画像 × 180 天 × 31,926 条消息 × 60 题 × 4 策略，固定
  `deepseek-flash` / temperature=0：SeekMemory 命中 49/60、人味 4.27，关键词基线 42/60，
  全量注入 24/60。等效 token 约为全量注入的 1/7，比关键词基线贵 6%。

### 已知限制

- 零字面同义问法召回不了（无 BM25 / 向量检索，见 ISSUE-0001）。
- 静态黄金集已饱和，难任务集待建（ISSUE-0019）。
- 缓冲层、三档不确定措辞、反思接线、容量治理第三级以后仍未完成（ISSUE-0002 / 0015 / 0014 / 0010）。
