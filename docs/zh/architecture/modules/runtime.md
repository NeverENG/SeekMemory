# Agent Runtime：会话注意力与运行时动作

## 职责

app/runtime 定义不依赖 AstrBot 的会话状态、注意力决策和运行时动作生命周期。它处理“何时观察、何时回复或等待”及延迟回复的协调，不取代 SeekMemory 的 Extraction、Recall 或普通 AstrBot 工具循环。

## 对象与策略

- RuntimeInput 是从宿主事件裁剪出的输入；RunContext 是一项待执行任务的上下文。
- SessionState 保存 wait、retry、quiet、proactive、unread/read-through、dispatch 尝试等会话运行状态。它不是 Source 或 Artifact。
- `DefaultAttentionPolicy` 优先识别明确的中文话轮信号。要求不用回复时返回 `IGNORE`，私聊还会撤销未派发的普通等待，但保留失败重试。明确表示内容未发完时返回 `WAIT`，只有 `wait_seconds > 0` 才安排期限。群聊中点名助手后再发下一段，无需重复点名。
- 当宿主标记 `scene=group`，非主人且未点名助手的消息若明确转向其他人、改为私聊或结束话题，返回 `IGNORE`。忽略仅关闭该发言者的追问窗口，不清除群内已有期限。其余消息仍按主人、私聊、直接提及和同一发言者追问（默认 3 轮）决定回复，普通环境消息仍为 `OBSERVE`。规则依赖有限的语言线索，无法可靠识别所有引用、昵称或语境。
- TimingPolicy 是纯 wait/retry 截止时间策略。Scheduler 只读持久化状态并返回 due runs；RuntimeWorker 轮询、去重并分发，不拥有记忆规则。
- MemoryContextPort 将运行时输入交给既有 RecallService；Runtime 本身不实现第二套记忆检索。
- ActionPort 接收临时 ActionRequest（session_id、kind、text），返回 ActionResult（ok、reason）。MessageSender 的布尔发送接口保持兼容；ActionRecord 仍只保存无正文审计信息，执行结果不负责决定审计终态。

**进程内前台调度（#186 首步）**

组装方可通过 `AgentRuntime(..., scheduling_policy=...)` 注入纯调度策略；不增加插件公开配置。

每个 `AgentRuntime` 拥有独立的 `foreground: ForegroundScheduler`，由同一事件循环线程上的工作负载显式调用；原有读取到期会话的 `Scheduler` 和同 lane `RunControl` 保持各自职责。`submit(agent_id, lane_id, priority)` 只登记任务元数据（随机 task_id、Agent、lane、交互/后台优先级），不保存消息正文、进度或外部调用；lane 由接入方确认隔离，不能直接将记忆主体当作跨宿主 lane。调度策略 `SchedulingPolicy.pick/should_yield` 纯计算，默认同级 FIFO、交互优先；若后台任务一直就绪，连续领取 3 次交互任务后给后台一次准入机会。此公平性只作用于每次领取，不强制中断一个长期占用前台的任务。

状态按 `READY → RUNNING → YIELD_REQUESTED → SUSPENDED → READY` 迁移。`claim_next()` 只在前台空闲时准入一项；较高优先级任务就绪只提出让位请求，原任务仍占前台，直到它自己保存/核对最小进度并调用 `yield_at_checkpoint(task_id)` 才交还执行权。接入方验证外部环境后调用 `resume(task_id)` 重新排队；`finish(task_id)` 只能释放当前任务，迟到的旧任务回调不能释放新任务。`abandon(task_id)` 只移除未运行的任务，不撤销在途动作；若请求让位的高优先级任务已撤销，当前任务继续运行。等待 I/O 本身不是安全点，不自动释放执行权；已开始动作仍由工作负载按真实回执处理。

前台只记住本次运行期间实际发出让位请求的任务。每个新到的任务都单独对运行态进行一次策略判断。撤销只移除该任务的请求，不再调用策略。最后一个请求撤销后，原任务继续运行。公平调度前已在排队的任务保留原位置，不会因其他任务撤销而追加让位请求。确认让位或完成后清除本代请求。

提交和恢复在登记就绪任务之前评估让位策略。若自定义策略抛出异常，调用方收到原异常，当前任务继续运行。失败的提交不留队列项，恢复失败的任务仍处于原代次的暂停状态，可以重试。

`claim_when_ready` 只等待调用开始时的那次排队。若其他调用方已领取该任务，即使在等待者醒来前已再次让位并恢复，旧等待也返回 `None`。恢复后由本次持有者重新申请准入。

`RuntimeWorker(..., foreground=runtime.foreground)` 可显式把延迟/主动派发接入该前台：任务排队时不领取到期状态，准入后仍复查开关、时间与到期机会；排队取消、执行结束或异常均清理自己登记的任务。未显式传入时保留原 Worker 并发行为。若同时显式启用同 lane `RunControl`，模型完成且尚未开始发送时，Worker 在前台收到让位请求才确认安全点、重新排队并等待准入；恢复后重新检查 run 有效性，已失效的旧回复不会发送，等待期间取消也不会释放别人的前台权。模型调用进行中和发送已开始后**均不让位**；未启用 `RunControl` 的 Worker 仍持有前台直至整次派发结束。因此不能把此检查点当作在途 I/O 的暂停或恢复。生产 AstrBot 组装暂不启用，普通 AstrBot/DSH 回复及 Dream/浏览任务也未接入，不能宣称全局唯一执行权已覆盖宿主。任务不持久化、不跨重启恢复；不改存储格式或公开配置。回退时不传 `foreground` 即恢复旧路径。

`contracts/runs.py` 定义同 lane 运行控制契约，并由 `app.runtime.contracts` 导出。`RunKind` 区分用户、延迟和主动运行；`RunTrigger` 携带显式时间与可选的 `RuntimeInput`，调用方负责在策略执行前接纳用户输入并排除过期/重放；该数据对象本身不执行接纳。`ActiveRunView` 只暴露运行标识、lane、代次、类型、开始时间及 `action_started`，不含正文或工具参数。`RunTransition.supersede_active` 表达旧计划的逻辑失效，只阻止未开始动作，不表示宿主调用已经终止、动作已撤销或任务已让位。`start_new=True, supersede_active=False` 在没有有效运行时允许启动；存在有效运行时保留旧句柄，`begin()` 返回空，替换须先显式应用覆盖意图。`RunPolicy.decide(state, trigger, active)` 是同步纯策略，不修改输入、不执行 I/O，也不决定全局优先级或 `YIELD`；若保留旧运行，调用方须有可靠待处理入口并保证之后重评估，否则使用默认覆盖策略。

`runs.py` 提供独立的内存组件 `RunControl` 与 `RunHandle`，由同一事件循环线程使用。`lane_id` 是实例内的覆盖范围，不等于记忆 `subject_key` 或全局会话身份；只有已经确认宿主与机器人实例隔离的路径才能复用现有 `session_id`，不据此生成或修改持久化会话键。`begin(lane_id, trigger)` 仅在没有有效当前句柄时创建运行，否则返回空，不自动覆盖；获准替换时，由调用方先执行 `supersede(lane_id, run_id)`，首次失效返回真并保留原因，重复、已关闭或过期请求返回假。其他 lane 不受影响。`finish()` 幂等关闭本控制器创建的句柄，且仅当它是当前同一个句柄时移除活动记录；被替换旧运行的结束不清除新运行，其他控制器及复制句柄的结束不影响原运行。`current()` 不创建状态。

epoch 由控制器实例的单调计数器发放，同 lane 重开及跨 lane 交错后仍严格递增，但不保证逐 lane 从 1 开始或连续。控制器不为已结束 lane 保留代次字典，仅持有活动记录和实例计数；调用方释放已结束句柄后，其 lane 身份可被回收。epoch 不跨实例或重启比较，也不表示全局调度优先级；运行身份仍结合 run_id 与实际句柄校验。

句柄只保存元数据、独立 `closed` 状态、无控制器引用的私有归属标记及可等待的 `superseded` 信号，不持有触发对象、消息、prompt、工具参数或宿主任务。`is_valid()` 仅在未关闭且未覆盖时为真；`raise_if_invalid()` 对关闭句柄抛出 `RunClosedError`，对被覆盖句柄抛出 `RunSupersededError`，均区别于 `asyncio.CancelledError`。结束不设置 superseded 信号，关闭后的覆盖请求也不改写结束原因。`mark_action_started()` 在端口调用边界同步检查有效性并记录开始；只读 `view()` 是元数据快照，不替代实时有效性检查。已开始标记在关闭/覆盖后仍保留，已开始工作可继续返回真实结果；标记不表示成功、失败或已收到回执，也不提供外部调用的原子撤销或回执核对。

有效性信号不代表已请求宿主 abort 或已安全让位；宿主 abort、全局调度和恢复由各自边界处理。句柄不跨线程、跨进程控制，也不在重启后恢复。

## 运行准入与输入接纳

`AgentRuntime(..., run_control_enabled=True, run_policy=None)` 显式启用同 lane 运行准入。组装方须提供专用 `RunRecorder`，在同一事件循环线程使用，并先确认宿主、机器人实例隔离，再以 `session_id` 作为 lane。`accept_user()` 要求稳定的事件 ID（显式参数优先于 `RuntimeInput.event_id`），并独自执行注意力评估；启用时不接受预计算 `decision`。默认仍关闭，不改变现有宿主组装、回执线协议、持久化键或公开配置；仅启用时 Runtime 自有的后台模型/发送检查点已接入；普通 AstrBot/DSH 宿主回复尚未接入。

输入先完成 Source 及投影记录，再评估注意力并保存状态。`RecordedTurn.replayed` 标识当前 recorder 生命期内重复返回的回执，不以数据库已有 Source 推断接纳已完成。状态保存失败仍可重试，后台补完投影也不会消耗第一次接纳机会。重放返回 `IGNORE/replayed_event`，不推进状态或覆盖运行；过期输入保留 Source 证据。二者均不返回可确认消息的游标。相同或未知时间不等于重放；缺少可靠时间时，以成功接纳的先后为准，失败重试也遵循此顺序。这里是进程内记录，不保证崩溃后严格单次处理。

`begin_run(lane_id, trigger, receipt=receipt)` 要求本 Runtime 返回的原始 `UserRunReceipt`、匹配的输入，以及仍等于当前 lane 最新未读序号、尚未被交付确认的游标。只有 `REPLY` 回执可启动 USER，成功后仅消费一次；`WAIT`/`OBSERVE` 输入仍可使旧计划失效，但不启动用户运行。接纳本身不预占运行；若期间有后台运行开始，启动时重新应用策略。准入记录在领取或调用方释放回执后清理，不保留历史 lane 索引；失败的接纳保留待重试。Recorder 原有已完成回执缓存不在此处清理，因此这不代表整个 Runtime 的内存已受限。

`DefaultRunPolicy` 允许空闲 lane 启动，新用户输入覆盖同 lane 旧计划，后台触发则保留有效运行和到期标记。注入策略只收到独立状态快照和只读运行视图；异常或错误返回类型会回退默认策略；当前没有待处理输入重评估入口，因此 USER 策略拒绝启动或要求保留有效旧运行时也会回退。诊断仅保存生成的运行元数据、事件码和异常类型，不记录正文、lane/Source ID 或异常消息。覆盖不删除 Source、不确认未读，也不把已开始动作记作取消；`WAIT` 期间的新输入仍重新评估注意力。

延迟回复进入宿主发送接口前，若同会话用户明确表示还没说完、私聊撤销普通等待或调用方清空等待，旧批次返回 `superseded`。同一 Runtime 内，即使后续分段改写了最近的决策原因或重新安排等待，旧批次也不会恢复发送。中断标记仅保留到该批次退出。尚未送达的消息保留未读。等待和失败重试期限并存时，调度与发送均以较晚者为准，重启后也沿用该期限。已进入宿主发送接口的动作仍按实际结果处理。

Runtime 自有后台派发在发起动作和进入宿主端口前同步复核本次领取的会话状态，即使未启用运行准入也会检查。延迟回复在等待及重试均被清除、本批已被确认、重试改期或另一次派发已领取时停止。主动发言在机会变更、出现新输入或已有其他回复时停止。失效返回 `superseded`，不会发起宿主调用或重试旧回复。已有同会话交付待补写时返回 `writeback_pending`，无法验证状态时返回 `state_unavailable`，两者均不发送。已开始的发送保留真实结果。关闭运行准入时，仅有新消息延长原等待仍沿用既有交付游标语义，不保证阻断所有旧回复。此检查不接管宿主普通发送。

延迟回复在发送前被关闭、暂时无法核实开关或会话状态、或被同会话待补写的交付阻挡时，若原任务仍未变化且领取时没有更早的同会话并发调用，则归还本次尝试，保留此前的失败次数和到期时间。若归还写入失败，返回 `state_unavailable`。取消、模型失败和已开始的发送仍计入尝试。

仅启用运行准入时，`dispatch_deferred` 与 `dispatch_proactive` 为隔离的 session lane 领取背景运行句柄；同 lane 已有有效运行时返回 `run_busy`，不消耗到期机会。运行编号采用该句柄的 run_id（默认关闭时仍使用既有 `RunContext.run_id`）；退出时只释放本句柄。模型前、返回后及发送前检查有效性，`_send_text` 把含该句柄的领取检查交给 ActionExecutor 或在旧 MessageSender 调用前标记动作开始。若在未开始发送时被新输入覆盖，结果为 `superseded`，不重试旧回复、不记普通错误，也不清除 Source、新输入及补写凭据；覆盖后宿主取消仍向上传播而不安排旧重试。发送已开始则保留真实回执、交付及待补写结果，不能保证撤回；已失效且已开始发送的真实失败记错误、不重试旧计划，未失效的普通失败继续按既有路径重试。此前的已到期主动机会仍由策略重新评估，不能从失效推断它已被消耗。宿主仍未启用此能力，不能据此宣称普通模型回复不会晚发。

仅在启用 Source-backed 运行准入时，接纳输入将 `unread_sources`（未读序号字符串 → Source ID）与注意力状态一起写入现有 `SessionState` 持久负载；交付确认只裁掉已确认序号的映射。重启后对仍未读的相同 Source ID 不重复接纳。此映射不存正文；默认关闭运行准入时，状态 JSON 仍会序列化空映射。旧状态没有映射时不猜测历史未读 Source；若直接启用此读取路径，历史未读批次会因证据缺失而拒绝派发，后续转换脚本另议。Runtime 自有延迟派发在显式运行准入且注入 Source 读取端口后，按已领取的序号精确读取同会话未读用户 Source，组装有界、只读的模型输入；多条消息只用本轮匿名发言者编号区分说话人，不注入原始说话人编号；按接纳顺序每批最多 32 条、组装后最多 16 KiB；成功交付只确认本批末尾序号，剩余消息保持待处理，下一次调度继续读取且不重复交付已确认批次。每次只要求本批 Source 齐全：后续批次缺失映射不阻止已完整的前缀，但其轮到时拒绝，不跳过；重复 Source ID 或异常索引仍整体拒绝。单条超出 16 KiB、当前批次证据缺失、跨会话或序号断裂时拒绝当前批次，不发送或确认该批输入；失败保留待重试状态。不截断单条消息。该能力不接管普通 AstrBot 回复或其宿主上下文。

Worker 先取得并发名额，再申请前台，防止单名额下让位的任务与下一任务互相等待。前台每次准入递增进程内代次。Worker 只用当前代次让位、恢复和释放；恢复排队时旧运行被覆盖会立即退出。已进入宿主的调用仍等待真实结果。

即使未启用运行准入，Worker 也在实际发送前复查发言开关。AstrBot 的主动发言另查主动开关，安静期、冷却或忽略次数改变时放弃本次主动发送。开关关闭返回 `disabled`，读取失败返回 `state_unavailable`，均保留原到期状态。旧模型失败不会替另一次领取安排重试。

## 主动策略与动作审计

`DefaultProactivePolicy` 是确定性的纯状态策略。它要求显式传入 `now`，返回下一次可执行时间，并检查到期时间、安静截止时间、冷却、重试、忽略连击退避和尝试次数上限。它不做 I/O、不调用模型、不修改状态；默认关闭，只有 runtime composition 明确启用后才会生效。`plan_proactive_dispatch` 按到期时间排序可执行会话，应用每轮派发上限，并将超出部分作为仍然到期的任务留待后续轮次。宿主通过 `AgentRuntime.schedule_proactive()` 持久化显式到期时间；AstrBot 在启用 proactive 后由消息入口按 `proactive_idle_seconds` 排期。`TopicSource` 从 Source-backed 缓冲投影中提供记忆由头；成功查询但没有候选时 worker 清除该次主动机会，不发送空主动。话题查询抛错则仅记无正文诊断，保留到期标记供后续轮询重试，不把暂时失败当作没有候选。

主动关心从平台确认发送时开始冷却。模型或发送超时、任务取消时，重试等待从本次尝试结束时起算。补写沿用原确认时间，不重复发送。结束时钟不可读、越界或倒退时沿用开始时间。

### 私聊约定的提醒和问候

AstrBot 仅在 `runtime_gate_enabled` 与 `proactive_enabled` 都为真时派发，默认关闭。可在私聊发送「30分钟后提醒我面试」「明天问问我考试怎么样」「稍后关心一下我的复诊」。识别完整的中文请求，支持阿拉伯数字和一至九十九的中文数字，例如「十分钟后提醒我喝水」「两个小时后再问问我考试」。可用分钟、小时或天（最长 7 天），「明天」「后天」分别按 24 和 48 小时计算。实际时间取请求延迟和 `proactive_idle_seconds` 中较长者，受轮询、安静时段和现有冷却约束。它不保证准点，也不会把普通聊天自动推断为预约。

主动任务获得执行名额后，Worker 在调用模型之前重新核对话题来源提供的约定和未完话题。即使到期时间相同，话题消失、正文改变或来源编号变化也会让旧任务退出，不计为发送失败。下一轮扫描重新选择仍到期的话题。

有话题来源的主动任务还会在进入宿主发送接口前同步复核。生成或让位期间若权限撤销、话题过期或来源改变，返回 `superseded`；读取异常返回 `state_unavailable`。两者均不发送、不消耗发送重试次数，保留原到期标记供下一轮重评。已进入宿主的动作仍以实际结果为准。

基于话题的主动关心在生成失败或取消时，也会在记录重试前复核原话题。原话题失效或暂时无法核实时，不会把旧任务的冷却和重试次数记到同一时刻到期的新话题上。取消仍向调用方传播。话题未变时沿用原有退避规则，已开始的发送仍记录实际结果。

私聊按主题分别排期，每个主题保留最近一次明确约定，最多十项。普通聊天不覆盖待办。用户说「取消面试提醒」或「面试已经结束了」时移除面试一项。「面试改期了」「先别提面试了」「面试的事要保密」也会移除面试。改期后需重新约定时间。「取消提醒」「取消全部提醒」「暂时不要打扰我」会清空全部约定。「这件事别再问了」仅撤销唯一一项待问候事项，具体提醒保留。若有多项待问候，需点名要取消的主题。只有没有待办时，普通输入才按原策略安排闲聊。旧请求不会从缓冲恢复为闲聊。

会话 JSON 新增可选 `followup_due`，只保存 Source 编号和截止时间，`proactive_due_at` 继续指向最近期限。旧数据缺少队列字段时按空队列读取，原有单次派发仍检查最新用户 Source。无需改表或迁移，重启保留队列。回退旧代码将失去多事项调度，应先关闭主动发言并处理未完成的约定。每次按期限选择一项，超过期限 24 小时、证据无效或重试耗尽只移除该项。确认送达后按已领取的 Source 编号移除，保留期间新增的约定。

发送前核对 Source、发言人、私聊会话和记忆权限。只支持面试、考试、复诊、带钥匙、取快递、开会、喝水、交作业、答辩和比赛。用固定短句，经原有动作执行与交付确认路径发送，不调用模型或额外召回，复诊只用泛化措辞。

当主动派发等待 worker 并发名额时，获得名额后按新时刻重新读取当前会话状态并评估主动策略；旧机会已清理或被新输入推迟则跳过，不调用模型/发送，也不消耗新的到期标记。

`ActionExecutor` 是 Runtime 发起 action 的唯一执行/审计协调者：先写 attempt，再调用 `ActionPort`，最后写 terminal；可选的 `RunHandle` guard 在尝试前及宿主调用前同步检查，过期时不调用宿主；若尝试已记录则记 `cancelled`。宿主调用一旦开始，即便随后被覆盖也按实际回执记录，不伪称撤销。启用运行准入的 Runtime 自有后台派发已传入此 guard；普通宿主回复尚未接入。`ActionMessageSender` 只是 `SEND_TEXT` 的兼容适配器。`ActionLedger` 记录动作尝试及至多一个终态（`succeeded`、`failed` 或 `cancelled`）。幂等键由会话、run、动作类型和宿主 callback key 稳定生成；callback key 本身不会落盘。`RepoActionSink` 通过 `RuntimeEpisodeRepository` 写入元数据。审计仅保留标识符、时间戳、受限原因码、尝试序号和状态，不保存消息正文、prompt、工具参数或结果。

`SessionState` 保存会话级调度状态和按说话人分开的 `followup_by_speaker` 后续回复计数。它不是记忆主体；说话人身份仍由 `speaker_id` 表达。

## 两条运行路径

**普通 AstrBot 回复**：hook 将用户消息交给 AgentRuntime.accept_user；RunRecorder 写用户 Source/队列；请求 hook 由 runtime.build_context 取得记忆；模型与宿主发送完成后，capture/delivery hooks 经 AgentRuntime/RunRecorder 记录助手 Source、召回强化和 EpisodeRecord。

accept_user 返回的 UserRunReceipt 包含本轮接收时的消息确认序号 read_through_seq。宿主只在事件上携带该序号，并在发送完成时传回 record_delivery；运行时只确认该序号及以前的消息，保留此后到达的未读消息和等待任务。重复或乱序确认不能使已读位置或最近发言时间倒退。缺少序号的旧调用、过期事件只更新交付时间，不清空未读。待抽取队列不是未读计数；宿主不从队列长度推算会话未读数。

**延迟 ambient 回复**：开启 runtime_gate_enabled 后，worker 根据已到期 wait/retry 选择会话；Runtime 领取 dispatch、构建记忆上下文、调用 ModelGateway、通过 MessageSender 发送，再记录助手 Source 与 EpisodeRecord。失败会按每会话上限和指数退避重试。该路径直接调用 provider，不运行完整 AstrBot agent/tool 循环。

等待和重试期限在模型与发送执行期间保留，尝试次数在调用前持久化。默认未启用运行准入时，取消会安排有限重试并继续抛出取消信号；启用准入后，被新输入覆盖的旧计划即使收到宿主取消也不安排旧回复重试，取消信号仍向上传播。进程中断后，原有 Scheduler 可从同一状态恢复。重试次数跨重启保留，新 Source 使用自己的次数预算。只有成功确认对应消息或旧任务耗尽时才清理相应任务，不能覆盖期间新消息安排的期限。运行时保存领取时的状态快照以区分旧标记与新任务，不增加数据库字段、表或第二套调度循环。

成功发送后重新读取注入时钟，作为交付审计和最近发言时间的起点；失败或取消后也重新读时钟，从失败时刻开始退避。显式传入的 now 是该次运行的时间下界。RuntimeWorker.dispatch 统一管理并发名额与会话去重；轮询、直接调用共用此入口。排队也占用会话去重标记，取得名额后复查开关、时钟和到期状态，取消会释放名额与标记。这只保证单个 worker 进程中的协调，不保证跨进程严格单次发送。

runtime_gate_enabled 默认 false。关闭时，等待和后台 deferred dispatch 不活跃；普通事件捕获、记忆注入和审计仍由插件 hook 承担。

## 写回与诊断

RuntimeWorker 的轮询/主动派发失败诊断仅记录事件码与异常类型，不传入会话 ID 或异常正文；失败仍隔离到该次任务，其他 lane 可继续执行。

RunRecorder 是 Source、pending projection、checkpoint 和 episode 的唯一运行时写回协调者，以 run_id 和确定性 Source ID 防止重复回调重复写入。runtime_episodes 是追加式业务审计元数据；RunTracer/TraceStore 是受字段白名单约束的诊断时间线。二者不保存对话正文，不互相替代。

AstrBot 同一输入事件再次进入消息缓冲时，若保留了原绑定且稳定消息编号、会话、发送者和正文均匹配，沿用首次接纳的已读游标，不重复执行资料纠错或主动关心排期。管理指令仍由插件拦截。缺少稳定消息编号时不按正文去重。

AstrBot 每次运行只开启一次待发送动作。只有匹配的送达确认才能推进已读游标。智能体报错会撤销待发送回执，保留未读状态，新运行可在同一事件上重试。送达后，迟到的响应和错误无法重开发送动作，正常结束仍会记入诊断。失败回执在写入审计前撤销。若审计写入失败，错误仍向上报告，运行时在进程内补写；旧确认不能标记已读，新运行无需等待补写。

用户消息的已完成回执与待补偿写入都以现有 Source ID 为内部键，保留会话、说话人及正文的身份边界。不同会话可复用 event_id；同一消息重放不会重复写入。对外 turn_id 仍保留原 event_id（缺失时使用 Source ID）。

### 运行轨迹事件边界

`app/runtime/tracing.py` 的 RunTracer 是宿主无关生产者，事件仅需要 get_extra/set_extra 关联状态；`core/domain/operations/trace.py` 拥有字段清理与运行投影，`store/run_trace.py` 拥有 JSONL 持久化。管理查询消费同一快照，见 [WebUI](webui.md#运行轨迹查询)。

| 事件 | 记录时机 |
|---|---|
| `agent_begin` | 运行开始，关联随机生成的 run_id |
| `llm_request` / `llm_response` | 请求编号、召回白名单摘要与可用耗时；不含模型输入输出 |
| `tool_call` / `tool_result` | 工具名及可用耗时；不含参数或返回正文，未知结果保持 unknown |
| `agent_done` | 运行结束状态 |
| `message_sent` | 已观察到发送成功；独立于记忆注入 |

公共事件字段只有 run_id、sequence、at、event、request_index、status、duration_ms、tool、recall。recall 仅保留有界生成 ID、计数、固定 mode/fallback/disclosure 枚举和 gate 数值；不保存消息、提示词、响应、来源正文、工具参数/结果、用户/会话标识或凭据。写入和重载均重新清理未知字段。事件状态为 running/ok/error/unknown；运行状态沿用投影：结束错误为 error，其他结束或发送成功为 completed，重启前未结束为 interrupted，其余为 running。

TraceStore 默认保留 7 天、最多 5000 条事件。生产者清理过期与超量记录；诊断写入失败不阻断主流程，并通过 persistence_error 提示记录可能不完整。记录保留或缺失不能用来证明未执行某步骤。独立控制台在启动时只读加载离线文件；替换快照后需重启服务，不与运行中的宿主共用数据目录。

ToolPolicy 在模型请求前可从 req.func_tool 移除不允许的工具；观察工具调用的 hook 只是诊断信号，不能单独阻止执行。实际过滤由 runtime_tool_filter_enabled 控制，默认关闭。

## 交付后补写

Runtime 在确认发送后立即保留进程内交付凭据。会话确认、Source/队列及审计分阶段完成；失败返回 `RunResult(delivered=True, error="writeback_pending")`，不重新生成或发送。`AgentRuntime.retry_writebacks()` 返回完成的补写项数；worker 每轮在发言开关判断前调用，停止时再次尝试。同一会话旧交付未补完时，后台新发言暂停，普通消息仍接收。普通回复即使原始消息保存失败，也返回已准备编号供宿主关联交付；交付回调先确认会话，再补原始消息及审计。

指定运行编号时，只有同会话、同编号的回执能确认送达。其他运行尚未补写完成时，新派发返回 `delivered=False` 和 `writeback_pending`。发送期间如有其他交付并发发生，已发送的回复仍只报告自己的补写状态。

延迟回复或主动关心失败时，若审计已进入进程内补写队列，调用方仍收到原始模型或发送错误类型。补写只重试审计，进程退出后尚未补写的记录可能丢失。新消息抢占已开始的发送后，旧发送的失败时间按实际结束时间记录，不为旧回复安排重试。

RunRecorder 保留原始消息、投影及逐条强化的完成位置，失败仅重试缺失阶段。新仓储审计的稳定编号来自会话和 run_id，历史记录不改写。状态读取错误不再伪装成空会话，状态/审计写入失败保留 last_error 并抛出；编排方负责重试，诊断仍不影响业务。文件替换失败保留磁盘和内存中的旧状态。

凭据及补偿不跨进程持久化。突然退出或发送结果未知仍可能重试，不能据此承诺跨重启单次发送。

## 内部文件及资源

运行时入口保留在 runtime.py；transitions.py 只计算独立状态副本，dispatch.py 通过端口执行后台任务，writeback.py 管理已确认交付的补偿。三者不反向依赖 AgentRuntime；recorder.py 唯一协调原始消息/队列/强化/审计写回。现有 state、episode、actions 内的存储转接以及宿主 tracing、工具过滤暂留原处。源码说明统一英文在前、中文等义，接口清单见 app 模块文档。

文件审计补偿以原有 `session_id/run_id` 字段识别完整已保存行；追加结果不确定时重新读取已保存编号，防止再次追加。此去重仅覆盖同实例及重建实例后的完整行，不是跨进程文件锁，也不增加文件字段。

记忆上下文构造使用纯 `RecallService.query()`。前台召回和 AgentRuntime 的 `SeekMemoryContextAdapter` 因而共用服务注入的隐私策略；Runtime 不持有第二份隐私矩阵，也不重新披露原始候选。明确包含记录通过可选通用 `MemoryContextRecorder` 转发；普通宿主钩子在附加到请求后调用，后台在模型调用前立即调用。运行时不包含指定记忆规则；旧 `RecallService.build()` 仍是兼容的查询加记录入口。

现有注意力与主动选择策略分别由 `app/runtime/policy/attention.py`、`proactive.py` 维护；旧 `app.runtime.attention`、`proactive` 导入保留为同一模块对象的兼容入口。工具策略暂留 `app/runtime/tools.py`，因为它还包含宿主形状的过滤入口；`contracts/` 仍声明数据和端口，`runtime.py`、`dispatch.py`、`actions.py` 等仍负责执行与副作用。本次仅移动文件，不改变策略、调度或中断语义。

`app/runtime/contracts/context.py` 定义 `MemoryContextRequest` 和 `MemoryContext` 数据契约；`app/runtime/port/capabilities.py` 声明此前位于 `contracts/ports.py` 的外部能力协议（时钟、模型、记忆、发送与仓储等）。旧 `contracts/ports.py` 只转发同一对象以保留导入路径；原本与状态和动作 DTO 紧邻的 `SessionStateStore`、`ActionPort` 等协议暂留各自契约文件，不为目录整齐而改变声明所有权。
