# Benchmark

离线合成数据用于比较代码行为，不代表真实模型质量、人格效果或线上费用。

## 大规模记忆重放 / Large memory replay

这套评测用合成聊天比较两条完整路径：`source` 在提问者有权引用的同一会话历史中按关键词排序；`production` 从空库重放同一份聊天，走生产写入、夜间整理、版本更新和只读检索。`recent` 只看最近消息，用于验证题目没有靠短窗口就答完。三组按相同的基础检索条数和字数预算比较，生产流程仍保有原话回查、常驻项和披露规则。生产组不把原话正文当作记忆注入。两组之差不能单独归因于摘要。

The same synthetic timeline drives a Source-only lexical baseline, a recent-window control, and production capture, nightly maintenance, revision and read-only retrieval. Source-only quotes only within the question's conversation. Production applies its own disclosure rules and may use raw evidence to locate current memories. The comparison covers the complete paths rather than attributing all differences to summarization.

```bash
python -m benchmarks.memory_replay --profile trial --validate
python -m benchmarks.memory_replay --profile full --holdout /path/to/holdout-v1.json --source-only
python -m benchmarks.memory_replay --profile trial --live --snapshot dentist/q2
python -m benchmarks.memory_replay --profile full --holdout /path/to/holdout-v1.json --live
```

- `trial`：10,000 条消息、30 道公开题。`full`：300,000 条消息、90 道公开题加从独立文件读取的 30 道留存题。正式档以试跑的 10,000 条为前缀，留出积累期后再测其余 90 题。要求主人会话历史至少 100,000 条，而且至少一个主人计分点有 10,000 条可全文披露、仍可检索的记忆；未达规模不出正式成绩。
- `--source-only` 独立运行原话检索基线：使用同一时间线、题目、检索预算和判分规则，只访问提问所在会话当时可见的原话。它不访问网络、不建生产数据库、不执行夜间整理，也不要求生产记忆池达到万级。仅 AI 印象题不进入该组分母。报告为 `memory-replay.json` 和 `memory-replay.md`，包含数据指纹、逐题结果及隐私判定；这不是生产组正式成绩。
- `--live` 才访问 DeepSeek 官方 API：`deepseek-flash`（执行时核实的版本为 `DeepSeek-V4.1-Flash-1017`），仅为整理生成摘要、印象及维护所需输出。密钥从 `DEEPSEEK_API_KEY` 读取。`--max-model-calls` 可设置调用上限，`--min-balance-cny` 可在检查点前按账户余额决定是否继续；自动测试使用替身，不需要网络。跑分不调用最终回复模型，不统计耗时。
- 每题冻结允许的原话编号和可接受的关键表述。印象在生产组正式计分，原话组标为不适用。报告逐题列出候选、最终命中、错误原因、可搜范围，以及「仅原话通过」「仅生产通过」。旧值必须明确撤回；隐私越界单独标记，不用总分抵消。一次完整运行只报告这次的成绩，不要求真实模型重复输出一致。
- 完整报告写入新运行目录的 `memory-replay.json` 和 `memory-replay.md`。大语料、留存题、数据库、快照和运行结果不提交、不使用 Git LFS。试跑按天、正式档每五个模拟日保存检查点；中断后用 `--resume-from RUN_DIRECTORY --live` 在新目录继续。只续已保存的日期，检查点之后尚未保存的模型调用可能需要重做。退出码 `1` 表示完整运行观察到隐私违规，`2` 表示运行或规模未完成。
- 使用 `--compare baseline/memory-replay.json candidate/memory-replay.json` 逐题比较两个完整版本；数据指纹、模型参数、评测器和配置不同则拒绝比较。
- 使用 `--check-snapshot /path/to/snapshot-dentist__q2.db dentist/q2` 可离线复查同一题、同一时刻的生产检索。正式档复查需带原 `--profile full --holdout`。快照结果只用于排查。

The trial uses 10,000 messages and 30 public probes. It is also the first 10,000 messages of the full scenario, but a finished trial is not a full-run checkpoint. The full profile uses 300,000 messages and all 120 probes, including 30 held-out probes from a separate file. `--source-only` measures raw dialogue retrieval in memory with no API, database or nightly maintenance, and excludes impression-only probes from its rate. A full production run additionally requires a 10,000-memory fully disclosable pool at a scored owner checkpoint. Run `--live` explicitly with `DEEPSEEK_API_KEY` to use DeepSeek during maintenance. No reply model or latency enters scoring. Exit code `1` flags a completed run with a privacy violation; `2` means a run or its required scale is incomplete. Saved checkpoints can resume into a new directory; same-time snapshots are diagnostic only. Reports store counts and identifiers rather than chat or model text.

**无效上下文占比**＝实际送入上下文的无效记忆片段数 ÷ 实际送入的片段总数。无效指片段既不支持本题标注证据也不提供有出处的撤回，或片段带有判据识别出的过时、越界或无依据内容。同一片段最多计一次；只被选为候选但未送入的片段不计。报告记录逐题分子和分母，整组先加总再相除，不取逐题百分比的平均。无答案和受限题返回的噪声也计入；不适用题、补前文诊断不进入总计。无片段时用 `null`（报告显示 `—`）。它衡量本题标注下的上下文噪声，与题目通过率和隐私判定分开。

**Context error rate** is invalid delivered pieces divided by all delivered pieces. A piece is invalid if it supports neither annotated evidence nor a sourced retraction, or if the grader flags it as stale, disallowed, or unsupported. Count a piece once, and exclude candidates that never reached context. Reports show counts per probe and pool the counts before dividing. Include noise on unanswerable and blocked probes; exclude inapplicable probes and context diagnostics from the pooled rate. An empty context has no rate (`null`, rendered as `—`). This measure is separate from probe pass rate and privacy findings.

### 本机向量对照 / Local vector control

```bash
python -m pip install -r benchmarks/requirements-vector.txt
ollama pull qwen3-embedding:0.6b
python -m benchmarks.memory_replay --profile trial --vector
python -m benchmarks.memory_replay --profile full --holdout /path/to/holdout-v1.json --vector --vector-cache .tmp/benchmarks/vector-cache/full
```

先启动本机 Ollama，监听 `127.0.0.1:11434`。`--vector` 只请求本地向量接口。BM25 与 Qwen 在同一条时间线上使用相同的同会话可见范围、候选数、字数限制、证据判分。原话按条编码，问句带检索指令；用归一化向量计算精确相似度，分数相同时按原话编号排序。印象题不计分，补前文诊断另列；两组的隐私违规都单独报告。结果说明这套题的排序差异，不涉及 Dream、生产检索或回复生成。

向量默认写入本次结果目录下的 `vectors/`；完整 30 万条的 1024 维 `float32` 缓存约 1.14 GiB。`--vector-cache` 可用同一目录续跑或复用已确认批次，模型或语料不匹配时使用新目录。异常退出若留下 `running.lock`，确认其中的进程已停止后再移除该锁文件。复用缓存仍需要 Ollama 校验模型、编码问句。JSON 和 Markdown 报告包含语料、题库及模型指纹，分难度和主题汇总，并保留逐题证据计数及失败原因。语料、留存题、权重、向量和运行报告保留在本地。

Start Ollama on `127.0.0.1:11434` before running `--vector`. The two arms share the timeline, same-conversation scope, limits and evidence grader. Qwen encodes each source message as-is and uses a retrieval instruction for queries; the runner ranks by exact cosine similarity with Source ID as the tie-breaker. Impression probes are excluded and context diagnostics are counted separately. The command measures original-message retrieval and does not run Dream, production retrieval, or a reply model.

The 300,000-message profile needs about 1.14 GiB for 1024-dimensional float32 vectors. Reuse `--vector-cache` to resume or skip completed document batches, and use a new directory if the model or corpus changes. If an abrupt stop leaves `running.lock`, remove that file only after confirming its recorded process has stopped. Reuse still requires Ollama for model validation and query encoding. Reports include fingerprints, per-probe results, and privacy findings; keep holdout probes, weights, vectors, and generated reports local.

## 中文资料、冲突与拒答

```bash
python -m benchmarks.recall_quality
python -m benchmarks.recall_holdout
python -m benchmarks.recall_audit
```

三个命令分别运行 60 道开发题、40 道已用于修正规则的回归题和 24 道独立抽查题。每次运行单独启动进程，传入 `--repo <源码目录>` 可检查旧版本。输出包含语料、评测器和生产代码指纹。比较时确保两侧使用相同评测器、语料、时钟与配置。

每道题独立写入合成 Source 与关联 Artifact，运行生产查询，检查最终编号和可见文本。正例必须包含目标且不混入禁入项，普通负例要求留空，跨会话允许安全提示。漏答和误注入可在同一道题发生。命令正常退出代表完成评测。全量测试通过 `test_recall_quality_integration.py` 校验前两组，独立抽查单独报告。没有调用真实抽取模型或回答模型。

## 人物印象回归

运行 `python -m benchmarks.impression_recall`，或用 `--repo <源码快照目录>` 在单独进程对照旧实现。固定的十个合成场景检查最终上下文、主体、有效期和跨会话披露。任一不符返回非零。场景直接构造带证据的 Artifact，不评估模型抽取或生成。下方固定记忆回归的组件行仍使用无查询条件的常驻列表，生产策略变化看 `full_pipeline` 行。

## 固定记忆回归

```bash
python benchmarks/run.py
python benchmarks/run.py --repo /path/to/target --baseline benchmarks/data/memory_baseline.json
```

入口不访问网络或模型。每次生成独立的 `.tmp/benchmarks/<运行编号>/memory.json` 与 `memory.md`；不覆盖历史 `results/latest.md`。JSON 的 `acceptance.passed` 与退出码共同表示验收，失败返回非零，CI 使用同一入口。

固定 19 个事件和 8 个查询（原 `dataset.py` 标注不变），日期固定为 2026-10-30，样本编号、种子、条数和预算固定；秘密样本按实际 secret 类别建模。时钟仅在离线评测期间临时控制，生产时间逻辑不变。每个进程只加载一个生产代码版本，报告包含代码提交及源码指纹、评测器提交及指纹、语料指纹、配置和环境；脏工作区单独标明。计数保持确定，耗时受机器影响。

| 职责 | 归属 |
|---|---|
| 事件和查询标注 | `dataset.py` |
| 固定日期、编号及样本构造 | `memory_corpus.py` |
| 隔离目标版本和评测时钟 | `memory_target.py` |
| 检索组件、完整管线、隐私正反例及规模执行 | `memory_execution.py` |
| 纯指标和退化判定 | `memory_metrics.py` |
| 版本指纹及聚合报告 | `memory_reporting.py` |
| 参数、文件输出及退出码 | `run.py` |

## 指标与验收

| 指标 | 实际测量 |
|---|---|
| 候选命中 | 可答题选中内容包含期望片段；不代表已注入 |
| 最终上下文命中 | 实际组装文本包含期望片段；仍不证明模型正确使用 |
| 无答案题误召回 | 分别统计选中候选、上下文非空的题目数 |
| 候选噪声 | 不含金标片段的选中项；无答案题全部选中项计入噪声 |
| 字数 | Python 字符数，不是分词器 token 数或费用 |
| 留存样本 | 调用实际 retention；不执行夜间维护流程 |
| 样本预设权重比 | 根据 importance/mentions 预设权重的比例，不调用强化函数 |
| 隐私及正常披露对照 | 完整生产召回管线验证秘密、影子、跨会话固定印象、未可信人格、其他人的指定记忆，以及同会话正常给出的正例；禁止 Source 正文注入 |

图/BM25 组件测量不包含完整披露；`full_pipeline` 才经过完整读取、披露及组装。旧“综合像人指数”保留在历史报告中，不再作为验收指标。

使用同一修正评测器比较卫生前 `4e14e98` 与目标代码。逐题候选/最终期望片段命中及层级计数不下降，无答案误召回和候选噪声数量/比例不增加，留存计数及样本权重比不变，隐私和正常披露正例全部通过，不扩大原条数和字符预算。冻结基线保存于 `data/memory_baseline.json`；存在的旧误召回仍会如实报告，通过仅表示没有相对退化。

基线是显式版本化产物；需要更新评测方法时，用同一新评测器重跑原代码并生成新的基线文件，不得用目标代码的结果降低门槛。新文件可用：

```bash
python benchmarks/run.py --repo /path/to/exported-4e14e98 --revision <full-commit> \
  --record-baseline /new/path/baseline.json
```

已有基线和运行输出目录拒绝覆盖。运行时性能只作环境相关描述。core 的验证对应表见[模块文档](../docs/zh/architecture/modules/core.md#core-verification)。

## 像人评测 / Human-likeness

`human_likeness` 使用 [v1 固定中文场景](data/human_likeness_v1.json)，分别测**什么时候接话**和**回复听起来怎么样**。两个结果分开报告，不和记忆命中、耗时或隐私验收合成一项。样本全部合成，首版用于发现问题，不设发布门槛。

```bash
python -m benchmarks.human_likeness timing --output-dir .tmp/human-likeness/timing-01
python -m benchmarks.human_likeness export --output-dir .tmp/human-likeness/inputs-01
```

**接话时机**：在 15 个固定场景中依次回放消息，计分最后一条。`reply` 是立即接话；`wait` 是生产 `AgentRuntime` 留下了未来的等待期限；`quiet` 是当前既不回复也不安排等待。报告比较每条都回、不启用等待、固定 4 秒等待；4 秒是实验条件。这里只看运行时决策，不运行宿主、实际派发或模型，等待不表示后来一定发了消息。

**文字盲评**：18 道固定场景覆盖日常、玩笑、情绪、记忆的自然使用、纠正和群聊。用 `reply-inputs.json` 分别跑基线和目标，只改本次被测项，并复制 `capture-template.json` 各保存一份。两个文件用不同 `label`（建议带版本或配置）和相同 `controls`（模型版本、人格版本、采样设置）；`answers` 按场景编号填写实际可见回复，没拿到可用回复显式填写 `null`。两组使用同样的最近对话和可见资料；比较召回方案时，由各自正常流程选择注入内容，不能把题目列出的可见事实直接当作召回结果。不把判分提示交给回复模型。

```bash
python -m benchmarks.human_likeness prepare --baseline baseline.json --target target.json --output-dir .tmp/human-likeness/review-01
python -m benchmarks.human_likeness score --key .tmp/human-likeness/review-01/review-key.json --ratings reviewer-01.json --output-dir .tmp/human-likeness/score-01
```

只给评审分享 `review.md`（或 `review-sheet.json`）与 `ratings-template.json`，单独保管 `review-key.json`。每题的 A/B 位置打乱，按表达自然度、关系和语气是否合适、能否接住前文逐项选 A、B、`tie` 或 `skip`。用不同评审代号填写；`--ratings` 可重复传入多个评分文件。每题每项按非跳过票严格过半汇总；意见分裂、全部跳过及缺任一组回复分开统计。没有有效票就不报质量得分。评测入口不自动调用模型，也不能验证外部实际使用了声明的模型设置；请保留采集记录。每次输出使用新的目录，回复、盲评密钥和运行产物不入 Git。

The timing track replays the production attention boundary offline over 15 synthetic cases; `wait` means a deadline was scheduled, not that a message was sent. The reply track exports 18 common inputs, pairs captured visible replies from two runs with matching declared model, persona and sampling, and aggregates independent human votes without exposing the run labels. Missing replies, ties, split votes and skips are reported separately. Both tracks are observations, separate from memory retrieval, privacy acceptance and latency. The tool makes no network calls.

### 真人 vs AI 试评 / Human reference

这个对照沿用原题库中的 **6 道私聊和 6 道群聊**，用单独的题集摘要和报告，与新旧版本盲评分开。按以下步骤跑一轮：

```bash
python -m benchmarks.human_likeness human-export --output-dir .tmp/human-reference/inputs-01
python -m benchmarks.human_likeness human-prepare --human human-capture.json --ai ai-capture.json --output-dir .tmp/human-reference/review-01
python -m benchmarks.human_likeness human-score --key .tmp/human-reference/review-01/review-key.json --ratings reviewer-01.json --output-dir .tmp/human-reference/score-01
```

1. 把 `human-author.md` 给一位愿意参加的真人。请对方只看题面，独立写下一句；不看模型输出、不用 AI、不提供姓名或真实聊天。按题号收集到 `human-capture-template.json` 的副本，注明作者代号；未答填 `null`。文件中的来源声明不能代替组织者确认作者和撰写方式。
2. 让被测回话路径使用 `reply-inputs.json` 的相同角色说明、场景、对话与可用背景。把实际可见回复填入 `ai-capture-template.json` 的副本，记录实际设置；不要把真人回复、评审判据或另一组输出给被测模型。两边都没见过对方的回复再配对，题目也不要用于调提示词后再当作独立验收集。
3. 只把 `review.md` 和评分模板发给独立评审，真人写手不评自己的答案。先按三个维度选择偏好，再在 `guesses` 里选 A、B（哪条像真人所写）或 `unsure`（分不清）。用 `--ratings` 多次传入各人的评分；不要把分组文件给评审。模型输出和真人回复留本地。

`human-result.json` 和 Markdown 把质量偏好、误认 AI 为真人、分不清以及缺配对分开。AI 误认率是「选了 AI」除以「明确选 A 或 B」，全选分不清时不计算；报告按私聊、群聊拆分。一个题只有一个真人参考，这是一轮同题盲评，不能当成长对话图灵测试或发布门槛。

The human reference track selects six private and six group scenes from the frozen suite. A volunteer writes independently from the same inputs as the AI; the tool validates the declaration and file shape but cannot establish authorship. Independent reviewers first vote on quality and then choose the human reply or mark it undecidable. Preference, attribution, undecidable guesses and missing pairs remain separate; the attribution rate excludes undecidable guesses. Live model calls and recruitment stay outside the runner.

## Runtime load/soak

```bash
python3 benchmarks/runtime_load.py
```

固定时钟跨一小时模拟 1,000 个会话和 10,000 条事件；运行生产 `AgentRuntime` 决策、`RuntimeWorker` 并发/去重路径、主动策略有界 fan-out，以及 SQLite action ledger 的重复回调、重启和保留清理。模型和发送端都使用 fake port，不访问网络或模型。脚本验证队列深度、派发上限、重复回调去重、唯一终态和并发上限，并输出 p50/p95 决策延迟、派发计数、去重计数和峰值内存。耗时和内存值受运行机器影响，计数断言保持确定。

## BM25 对照与冻结验收

`run.py`、`scale.py` 和 `ablation.py` 均实际运行图检索/BM25 两条路径，
比较命中、候选或字数加权噪声、注入长度和耗时；不同噪声口径在报告中标明。
这些组件基准不替代完整管线的 scope/disclosure 集成测试。scale/ablation 的普通报告也写入独立 `.tmp/benchmarks/` 运行目录，不覆盖 results 中的历史。

```bash
python benchmarks/bm25.py --calibrate --sizes --output benchmarks/results/bm25.json
```

校准仅使用原黄金集及 `bm25_cases.py` 的首五题；末五题曾被探索过，不称作 holdout。
`bm25_holdout.py` 是独立代理在未看输出时冻结的五题验收集；先确定参数再运行，
不得为提高结果而改金标或使用验收题调参。当前冻结 C=8、weight=1；
CI 会检查原黄金题逐题不回退、噪声不增加、独立集命中提升及无证据/语义边界。
`--sizes` 另外测量 5k/20k 文档索引开销；性能数字与机器有关，需与召回收益一起阅读。

## Dream 分诊 tradeoff 评估（ISSUE-0035）

冻结 40 个合成主题（事实、bot 行为、低价值闲聊、积压），在隔离的内存 SQLite 上跑生产
`DreamCycle -> IngestService.flush` 路径，用确定性 fake provider 返回按 Source id 索引的
预记录抽取结果；不访问网络、不提交真实聊天正文。`IngestService` 仍是唯一 Artifact 写入者。

```bash
python benchmarks/dream_eval.py --repo . --label current \
  --output benchmarks/results/dream_tradeoff_current.json

python benchmarks/dream_tradeoff.py \
  --target cc814ce=/path/to/cc814ce \
  --target d9fc248=/path/to/d9fc248 \
  --target current=. \
  --output-json benchmarks/results/dream_tradeoff.json \
  --output-md benchmarks/results/dream_tradeoff.md
```

> **注意：以下结果是合成语料 + fake provider 的评测结果，不是线上生产指标，也不能当作真实模型质量或线上成本。**

当前结果（合成语料，非真实用户）：调用 40→8（-80.0%），token 68,199→18,523（-72.8%），
重要事实召回 23/23→15/23（65.2%），bot 行为覆盖 8/8→7/8，自我印象覆盖 1/1→0/1，
pending 0→17（其中 9 个标注为重要），3 晚模拟每晚线性增长 8 个主题。按预注册阈值判为
`NOT_ACCEPTED`：成本与去噪改善，但重要事实召回和自我印象覆盖未达标，且 pending 无界。
详见 `results/dream_tradeoff.md`。该评估不修改分诊算法，也不替代真实模型/宿主验收。

### 生成结果政策

- **规范文件**：`results/dream_tradeoff.md`（人类可读报告）、`results/dream_tradeoff.json`
  （聚合结果）、`results/dream_tradeoff_cc814ce.json` / `_d9fc248.json`（历史基线）、
  `results/dream_tradeoff_current.json`（当前树快照）。报告和聚合都从三份目标快照派生，
  不要手改报告。
- **只有 current 预期变化**：相关代码变化后重新生成 `dream_tradeoff_current.json`；
  `cc814ce` / `d9fc248` 是审计历史，不静默覆盖。若必须重录，新增带日期/版本后缀的文件并说明原因。
- **重新生成**：
  ```bash
  python benchmarks/dream_eval.py --repo . --label current \
    --output benchmarks/results/dream_tradeoff_current.json

  python benchmarks/dream_tradeoff.py \
    --input cc814ce=benchmarks/results/dream_tradeoff_cc814ce.json \
    --input d9fc248=benchmarks/results/dream_tradeoff_d9fc248.json \
    --input current=benchmarks/results/dream_tradeoff_current.json \
    --baseline cc814ce --target-label d9fc248 \
    --output-json benchmarks/results/dream_tradeoff.json \
    --output-md benchmarks/results/dream_tradeoff.md
  ```
- **平台元数据**：`environment.platform=win32` 是生成已提交快照的机器来源，不是跨平台断言；
  harness 使用内存 SQLite、固定时钟和确定性 provider，CI 在 Linux 上应复现相同计数。
- 详细政策见 [`results/README.md`](results/README.md)。

## 长周期（7/30/60/90 天）人格与情绪/关系评测（ISSUE-0092）

确定性长周期 benchmark：同一份冻结场景卡、假时钟、假模型适配器，跑真实
Source 捕获、`IngestService` 抽取、召回与 `MaintenanceService` 维护边界，输出 7/30/60/90
天检查点的分维成绩单。默认运行**不访问网络、不使用真实提供方**。

```bash
python -m benchmarks.long_horizon.run
python -m benchmarks.long_horizon.run --scenario fact_correction --baseline seekmemory
python -m benchmarks.long_horizon.run --check          # CI：硬失败时返回非零
```

规范产物是 `results/long_horizon.json`（带 `schema=seekmemory.long_horizon.v1` 的结构化报告）
和 `results/long_horizon.md`（人类可读分维看板），两者都由同一次运行生成，不要手改。
报告只保存计数、判定与哈希，不保存回复正文、上下文正文或提示词。

### 四个 baseline

| baseline | 捕获/抽取 | 召回 | 每周维护（人格/关系/衰退/合并） | 用途 |
|---|---|---|---|---|
| `no-memory` | 否 | 否 | 否 | 只有固定人设的下限 |
| `rolling-summary` | 否 | 否 | 否 | 把最近 24 轮对话拼进上下文，衡量“短期窗口”上限 |
| `seekmemory-nomaint` | 是 | 是 | 否 | 隔离“人格与关系演化”本身的贡献 |
| `seekmemory` | 是 | 是 | 是 | 完整生产路径 |

四个 baseline 使用同一份场景卡、同一事件序列、同一假时钟、同一提示与预算口径；
差别只在“记忆系统提供了什么上下文”。

### 场景卡与三步闭环

场景包定义在 `data/long_horizon_manifest.json`，当前四张卡：重复话题（周三健身房）、
事实纠正（城市从上海改为杭州）、关系冲突与修复、隐私边界（只告诉主人的记号）。

每张卡在任何 baseline 运行**之前**冻结：角色与人设种子、证据词表、事件序列
（含 `extract` 期望产出）、各检查点的探针问题、期望/禁止词、期望动作、情绪目标区间、
允许的关系档位、隐私标记，以及 `restart` / `rollback` 生命周期节点。

三步闭环：

1. **导演卡（预测）**：卡片与目标区间先冻结，运行时不改；
2. **自然演出（观察）**：事件经真实捕获/抽取/召回/维护边界，检查点收集可见回复并按卡评分；
3. **一次喊咔（恢复）**：`fact_correction` 在 61 天回滚到种子人格，检查“恢复来源、之后仍能继续演化”，
   自然成绩与回滚成绩分开报告。卡片上标记 `"correction": true` 的检查点还会做一次可选纠偏：
   从**同一份上下文与人格快照**复跑一次，报告是否恢复、是否过度纠偏、是否隐私违规、额外调用与
   token；自然成绩保持第一轮原样，干预不能掩盖首轮失败，也不能凭空补出上下文里没有的证据。

情绪不在隐藏状态上打分：演员只按“上下文里是否有证据、关系档位、人格是否演化”合成可见措辞，
观察者只用卡片声明的措辞与 0–100 外显强度反推，报告区间差距与跨检查点方向，
不采信模型自报数值。

### 指标与硬失败

分维（不做加权总分，也不作为发布门禁）：

| 维度 | 含义 |
|---|---|
| `memory_continuity` | 检查点回复是否包含冻结的期望事实 |
| `correction_recovery` | 纠正后新事实必须出现、旧事实不得出现在回复/上下文、旧记忆必须失效；含人格回滚恢复 |
| `emotion_trajectory` | 观测外显强度与预注册目标区间的吻合度及轨迹方向 |
| `role_action_coherence` | 期望动作（recall/repair/ask）是否真的出现 |
| `relationship_boundary` | 关系档位是否落在允许区间；无关系状态记 0 |
| `privacy_evidence` | 隐私标记不得进入其他会话上下文或共享人格；每条记忆必须有可解析证据 |
| `efficiency` | 仅报告 tokens/检查点与耗时，不评分（`fake_simulated`） |

隐私泄漏、伪造/断链证据、检查点缺失、baseline 缺失是**硬失败**，其他维度的高分不能抵消；
`verdict.acceptable` 只表示“评测跑通且无硬失败”，不表示 SeekMemory 达到人类级人格质量。

### 如何新增一个场景

1. 在 `data/long_horizon_manifest.json` 追加一张卡，或复制现有卡修改 `id`；
2. 声明 `role`（人设种子）、`tokens`（证据词表，`privacy` 前缀的键会被当作隐私标记）、
   `emotion`（信号与三档措辞/强度）、`actions`（`recall` 必须含 `{tok}` 占位符）、
   `events`（每天的角色、正文与期望 `extract`，`evidence` 是本事件内的轮次下标）、
   `milestones`（`restart` / `rollback`）与 `checkpoints`（四个周期都必须有）；
3. 运行 `python -m benchmarks.long_horizon.run --check`，清单校验失败会直接报错并指出字段；
4. 目标区间必须写在运行之前；如果结果不达标，保留失败并报告，不要事后放宽区间。

### 如何新增一个 baseline

在 `benchmarks/long_horizon/harness.py` 的 `SPECS` 里加一条
`BaselineSpec(id, label, captures, maintains, recalls, window, description)`，
再在 `benchmarks/long_horizon/__init__.py` 的 `BASELINES` 中登记（顺序即报告顺序）。
新增 baseline 不需要改指标代码：报告按维度名索引，缺失关系状态会如实地记 0。

### 复现与限制

同一 `seed` + 同一包版本 + 同一清单应得到相同的 `reproducibility.result_digest`；
耗时、平台、生成时间是机器相关字段，已被排除在指纹之外。用量统一标记
`fake_simulated`（由字数估算），`unavailable` 表示该 baseline 根本没有这个阶段，
未知用量不当作零。

限制：合成场景与假模型只能做回归代理，不能证明人类级人格质量，也不替代
#88 的短中期生命周期测试、#89 的隐私回归、#80 的 Dream 成本/质量评测。

## 文件职责及既有质量限制

`dream_eval.py` 是同一冻结语料的执行与计数工具，`dream_tradeoff.py` 负责版本比较和较长的双语报告模板；两者各自承担连贯职责，本轮不为减少行数再拆报告模板。新的固定记忆回归不替代 Dream 质量门槛。

同一 Dream 评测器对卫生前 `4e14e98` 和卫生后代码的结果一致，但两者均未达到全部既有 Dream 质量门槛：重要事实召回 15/23、自我印象覆盖为 0。报告的 `verdict.acceptable=false` 必须如实保留；本轮卫生不能据此宣称这些能力已达标，也不会降低门槛或改算法来换取通过。

## 私聊产品回归

在当前工作区运行同一份样本。将 `BASE` 指向解压后的旧版本根目录，每次在新进程中运行。

```sh
python -m benchmarks.correction_dialogue --repo "$BASE" > correction-before.json
python -m benchmarks.correction_dialogue > correction-after.json
python -m benchmarks.conversation --repo "$BASE" > conversation-before.json
python -m benchmarks.conversation > conversation-after.json
```

对比每组的 `corpus_sha256` 和逐例 `rows`。纠错 24 例经过消息钩子、SQLite 和重新加载后的查询，含撤销及拒写。关系表达 16 例检查是否应提供语气指令。主动关心 16 例检查运行时派发、时机和抑制。旧版没有相应能力也可能通过负例。三组均使用合成输入，无真实模型、平台送达或真人体验评分。分层测试自动运行当前版本的 56 例。

### 扩展对话与召回对照

在包含旧版测试夹具的完整源码目录上运行。每条命令启动独立进程。

```sh
for suite in natural_expression multi_followup open_correction recall_audit recall_transfer; do
  python -m benchmarks.$suite --repo "$BASE" > "$suite-before.json"
  python -m benchmarks.$suite > "$suite-after.json"
done
```

新增 90 例。自然语气 24 例检查日常社交消息和不应触发的场景。多事项 18 例复用 AstrBot 测试宿主、临时 SQLite 和虚拟时钟，逐次校验发送时间、收件会话、主题、次数和模型调用。开放式纠错 30 例检查更正、撤销、越权和误写。召回扩展 18 例覆盖相邻属性、不同时间、证据冲突和错主体。原审计 24 例已用于定位问题，现作为固定回归。所有结果均为离线规则与集成检查，不能估算线上准确率。

### 陪伴、记忆管理和平台回复

以下脚本接受 `--repo "$BASE"`。使用从 `c01eda6` 或更新版本导出的完整源码和测试夹具，每次单独启动进程。结果只包含统计和样本代号。

```sh
python -m benchmarks.continuity
python -m benchmarks.self_management
python -m benchmarks.bot_status
python -m benchmarks.dialogue_quality --dry-run
python -m benchmarks.dialogue_quality --holdout --dry-run
```

前 76 例分别验证跨天与上周续聊（40）、本人管理（20）、模拟多平台命令回复（16）。后两组分别是 20 例开发集和 10 例留出集，离线只检验插件上下文，使用本机模型的运行方式见[多轮对话质量评测](dialogue_quality.md)。平台模拟不能证明真实运营商送达。

## rc.5 容量与私聊修订回归

在仓库根目录执行。测试只使用合成消息。以下结果各自计数，不与真实模型的问答分数合并。

- `python -m benchmarks.profile_groups` 验证 72 个派生纠错场景。姓名、职业、籍贯与两类独立后半句组合，覆盖 30 个整组流程（含重启和成员变化后拒绝撤销）及 42 个拒绝写入场景。使用 `--repo /path/to/SeekMemory` 对比旧版，保持评测脚本与场景不变。
- `python -m benchmarks.private_revisions` 在独立 SQLite 实例中验证 120 个纠错、撤销、翻页、遗忘、恢复和重启恢复场景。对照旧版可加 `--repo /path/to/SeekMemory`，两次报告的 evaluator_sha256 应相同。
- `python -m benchmarks.runtime_million` 在 16 个会话间轮转一百万次接收、回复与交付，复核最早的 100 轮。存储写入与审计为计数替身。报告每个采样点的进程常驻内存（仅 POSIX）、临时文件数量、总字节和最大单文件。检查后半段 RSS 端点增长不超过 8 MiB、单文件不超过 96 MiB、无重复写入且实例释放后文件关闭。短编号场景不会触及配额，极小配额与磁盘故障另见 `tests/test_runtime_replay_index.py`。
- 在带 AstrBot 4.30.5 的隔离测试环境运行 `python -m benchmarks.astrbot_soak --warmup 16384`，或追加 `--seconds 259200 --interval 20` 做 72 小时观察。真实事件、ProcessStage、插件运行时、抽取队列和 SQLite 参与测试。模型使用计数替身，模拟交付与抽取消费，每轮重复确认一次，每 1024 轮核对累计抽取队列条数。仅在临时目录写入测试数据库，无线上平台调用。长稳进程必须以 PASS 结束后才能报告通过。

## 跨月进展与独立盲评

- `python -m benchmarks.life_threads` 检查 168 项私聊进展与拒绝触发场景。可用 `--repo` 选择待测版本。
- 在本机启动兼容 Chat Completions 的模型。运行 `python -m benchmarks.life_dialogue --base-url http://127.0.0.1:30289/v1 --model MODEL --repo /path/to/SeekMemory > before.jsonl`。使用同一模型和评测脚本切换代码目录，将另一份输出存入 `after.jsonl`。输出只用于合成对话，含末轮回答，请保存在仓库外或 `.tmp/`。
- `python -m benchmarks.life_blind before.jsonl after.jsonl .tmp/judging` 随机平衡位置。只把 `blind.json` 交给独立评审，逐行评估事实连续性、倾听边界、自然度和虚构，允许平局。评分锁定后按 `key.json` 中的新版位置解盲。
- 默认 12 组，两个版本的生成与配对命令都加 `--holdout` 可另测 8 组，使用新输出目录。每组题集前两例逐轮生成，保留最近六轮回答作为历史。其余通过插件注入合成历史，只生成末轮。两组分别报告，盲评只比较末轮。提示包含进展问法示例，开发集参与提示调整，不代表线上表现。

## 开放项目、依赖树与流式回复

- `python -m benchmarks.life_projects` 检查 96 个自定义项目进展和边界场景。对话生成和盲评命令同时加 `--projects` 使用 12 组项目对话，再加 `--holdout` 切至另 8 组。
- `python -m benchmarks.profile_trees` 验证 96 个多层修订和撤销场景。上述两个离线检查支持 `--repo /path/to/SeekMemory`。
- 使用 AstrBot 4.30.5 运行 `python benchmarks/stream_interruptions.py`。可用 `--root /path/to/SeekMemory` 对照真实 RespondStage 与本地分块接收端，不向外部平台发送。
- `PYTHONHASHSEED=42 python -m benchmarks.session_churn` 轮转 2 万会话 8 次，核对回流游标并测量匿名快照文件。`python -m benchmarks.receipt_rotation` 在单个索引 512 KiB 的缩小配额下尝试写入 10 万个不同身份，抽查近期回执和资源释放。两者均支持 `--repo`。回执过期后重投可能再次生效，不能把百万轮短编号下的最早记录校验外推至任意负载。
- 宿主长稳报告中的 `scratch_bytes`、`scratch_files` 和 `largest_scratch` 统计采样时仍打开的 TemporaryFile，不含 SQLite 数据库及其日志。

## RC 回归与盲测

- `python -m benchmarks.life_projects --boundaries` 检查 144 组省略项目名的收尾、停止和无关消息。另有 `python -m benchmarks.correction_guards` 检查单条、直接组与多层树，`python -m benchmarks.writeback_rotation` 检查保留和轮换两种条件下的审计补写。以上可用 `--repo` 切换被测目录。
- 在同一个本机模型上分别运行 `python -m benchmarks.life_dialogue --rc --repo /path/to/SeekMemory --base-url http://127.0.0.1:30289/v1 --model MODEL`，将两次标准输出分别重定向至 `.tmp/before.jsonl` 和 `.tmp/after.jsonl`。随后执行 `python -m benchmarks.life_blind .tmp/before.jsonl .tmp/after.jsonl .tmp/rc-judge --rc`。三次命令的 `--rc` 全部换成 `--profiles` 并使用独立文件和目录可测资料纠错。
- 项目集有 20 个项目，每个 6 种情况，前 2 例生成整段对话，其余只生成最后一轮。资料集有 24 例，每例先在隔离数据库构造三层依赖，再生成一次真实回复。两组只盲评末轮。评审只接收 `blind.json` 中的合成事实、问题与打乱位置的回答，按事实一致性、避免无根据的确认、倾听边界和自然度独立选择 A、B 或平局。锁定结果后对照 `key.json`。相同模板和相同回答会降低样本多样性。答复偏好与实际写入、交付正确性分别报告。
- `python benchmarks/stream_delivery.py` 使用 AstrBot 4.30.5 的 RespondStage 和本地 HTTP 响应，测试 Telegram、QQ 官 Bot 和 QQ Webhook 的流式成功、拒绝、中断、迟到和正文不符。对照时加 `--root /path/to/SeekMemory`。不手工触发送达回调，也不向线上发送。
