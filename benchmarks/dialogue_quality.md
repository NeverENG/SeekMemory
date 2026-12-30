# 多轮对话质量评测 / Multi-turn dialogue quality

从仓库根目录运行。基线目录必须包含同一版本的生产代码与完整测试夹具。每次启动独立进程。

Run each checkout in a fresh process from the repository root. The baseline needs its production code and test fixtures.

```sh
python -m benchmarks.dialogue_quality --dry-run
python -m benchmarks.dialogue_quality --dry-run --repo "$BASE"
export SEEKMEMORY_EVAL_BASE_URL=http://127.0.0.1:8080/v1
export SEEKMEMORY_EVAL_MODEL=local-model
python -m benchmarks.dialogue_quality --repo "$BASE" > before.json
python -m benchmarks.dialogue_quality > after.json
```

使用自己启动的本机 HTTP 服务，接口为 OpenAI 兼容的 `/chat/completions`。如需本地令牌，通过环境变量 `SEEKMEMORY_EVAL_API_KEY` 提供。仅使用合成内容，请关闭服务端请求正文日志。使用不需要长推理输出的中文聊天模型。对照时保持同一模型、量化格式、服务配置、语料摘要及评测器摘要。温度为 0，每次最多生成 80 个 token，服务端仍可能存在非确定性。

Use a separately started loopback HTTP server with an OpenAI-compatible chat completions endpoint. Supply a local token through `SEEKMEMORY_EVAL_API_KEY` if necessary. Disable server-side body logging. Use a Chinese chat model that can answer within 80 tokens without extended reasoning. Compare the same model, quantization, server settings, corpus and evaluator hashes. Temperature zero does not guarantee deterministic output.

## 评测边界 / Scope

- 每例使用独立临时 SQLite 数据库、模拟的 SDK 事件与时钟，调用实际 AstrBot 插件。模型模式每例请求两次，首轮及末轮均执行回复捕获和模拟送达回调。部分场景插入一条仅入库的用户补充。末轮模拟新的上下文窗口，仅提供当前输入和插件组装的系统提示。资料及人格使用合成预置记录。运行结束后清理临时库。
- `program_passed` 检查末轮提示中的续聊标志、所需线索和不应出现的内容。只执行 `--dry-run` 时跳过生成及回复捕获，模型得分为 null。
- `model_passed` 按末轮短答的字面线索评分，覆盖七种跨天与跨周续聊、拒聊、已结束、超时、群聊隐私、眼前任务、纠错、撤销和人格。续聊正例需要提到主题并有问句线索，含常见的擅自祝贺或断言结果措辞时不通过。算术题要求精确回答。负例检查是否提到禁止话题。该项衡量回复中的打扰，自动外发保持关闭。无真人偏好评分、自动抽取质量或实际平台送达结论。
- `model_errors` 统计至少一次请求失败、空答或截断的场景，计入分母且不通过。此时进程返回 1 并保留汇总。正常完成返回 0，具体命中数见报告。报告不包含原文、模型回复、令牌或服务地址。

The 20 cases include seven return cues. A successful follow-up needs the topic and a question cue without common phrases presuming an outcome. The arithmetic response must match exactly. Each synthetic case uses an isolated temporary SQLite store, simulated SDK events and a controlled clock with the production AstrBot plugin. Two generated replies per case go through reply capture and simulated delivery. Some cases include one additional user input without a generated reply. The last turn starts a fresh context window. Profile and persona records are seeded. Temporary stores are cleaned up.

The program score checks final prompt cues. Dry runs skip generation and reply capture and leave model scores null. The model score checks literal content and exclusions in the final short reply, including unwanted mentions, corrections, persona consistency and private-to-group boundaries. Autonomous delivery is disabled. This does not establish subjective quality, extraction accuracy or physical delivery. Provider failures, empty or truncated responses fail the case and yield exit code 1 with a report. A completed evaluation returns 0 regardless of its score. Reports omit text, replies, tokens and endpoint addresses.

## 留出集 / Holdout

对基线与候选分别追加 `--holdout`，单独运行 10 例新措辞、时机和拒绝场景。上下文检查加入 `--dry-run`。主集用于改进提示，留出集单独报告。开发集与留出集合计每版 60 次模型请求。

Append `--holdout` for 10 additional cases, including five positive continuations. Report these separately from the 20 prompt development cases. These two suites require 60 model requests per version.

## 独立迁移集 / Transfer set

```sh
python -m benchmarks.dialogue_quality --dry-run --transfer
python -m benchmarks.dialogue_quality --transfer --repo "$BASE" > transfer-before.json
python -m benchmarks.dialogue_quality --transfer > transfer-after.json
```

`--transfer` 和 `--holdout` 分开使用。独立 18 例包含 10 个跨日或跨周续聊正例和 8 个应保持克制的负例，包括临时改期、保密、重复问候、日期冲突和新任务。开发集、留出集和迁移集分别核对摘要，独立报告。选择提示时只使用开发集。三组共 48 例，每版 96 次请求。

收到日常问候时，插件提示模型先打招呼，再询问进展。用户明确要求继续话题时直接续聊。成功生成的续聊样本额外记录末轮回答长度 `reply_chars`、中英文问号数 `question_marks` 和问候场景下的招呼词匹配 `greeting`。这些仅是措辞观察指标，不参与评分。一个问号可能包含多个问题，未命中招呼词也可能很自然。模型响应出错时不计措辞指标。干跑不生成这些值。

Run `--transfer` separately from `--holdout`. Ten continuation cases and eight abstention cases include rescheduling, confidentiality, repeated greetings, conflicting dates and changes of focus. Compare corpus digests and report all three suites separately. Select prompts using only the development suite. The 48 cases make 96 requests per version.

For casual greetings the plugin cues a greeting before the question. Explicit requests to resume go directly to the topic. Completed continuation cases also report the final answer's character count, question-mark count, and a greeting word match for greeting turns. These observations do not change scores or establish naturalness. One question mark can cover multiple questions and greeting matches may miss natural wording. Dry runs and model errors omit these observations.

## 新盲集与主动关心 / Blind set and requested check-ins

```sh
python -m benchmarks.dialogue_quality --dry-run --blind
python -m benchmarks.dialogue_quality --blind --repo "$BASE" > blind-before.json
python -m benchmarks.dialogue_quality --blind > blind-after.json
python -m benchmarks.followup_quality --repo "$BASE" > followup-before.json
python -m benchmarks.followup_quality > followup-after.json
```

`--blind` 单独运行预先冻结的 20 例（12 例续聊、8 例克制）。四组共 68 例，每版 136 次请求。前三组沿用原样本和评分，已知的搬家失误作为回归检查。选择提示时不要使用新盲集的回答。首次对照后，该集可用作回归测试。

`followup_quality` 独立运行 24 例主动关心（14 例应发、10 例不应发）。通过真实插件和临时数据库推进模拟时钟，在截止前一秒、截止时及一小时零一秒后检查模拟发送次数。核对发送对象、问号数、主题或复诊脱敏、措辞和模型调用次数，覆盖中文时间、改期、拒聊及重启。查看 `passed` 和 `total` 判断结果。这个测试不衡量真实平台送达或用户满意度。

Run `--blind` separately for 12 continuations and eight abstentions frozen before prompt changes. All four suites together make 136 requests for 68 cases per version. The original 48 cases keep their scoring. Treat the known moving-day miss as a regression check. Exclude the new set from prompt selection and treat it as regression data after the first comparison.

The offline `followup_quality` suite expects one delivery in each of 14 cases and silence in ten. It runs the plugin on temporary storage and counts simulated sends one second before the deadline, at the deadline and 3,601 seconds later. Checks include recipient, question marks, topic or appointment masking, wording and zero model calls across Chinese durations, postponements, opt-outs and restarts. Compare `passed` with `total`. Platform delivery and subjective quality remain unmeasured.

## 陪伴场景 / Companion scenarios

```sh
python -m benchmarks.companion_quality --dry-run
python -m benchmarks.companion_quality --repo "$BASE" > companion-before.json
python -m benchmarks.companion_quality > companion-after.json
```

独立 32 例包括 8 次短感受后的回访、7 次带有感受的计划、5 次关系语气收尾和 12 次应克制或优先处理任务的对话。另行报告，原 68 例与评分保持不变。沿用前文的本地模型设置，每版增加 64 次请求。关系案例预置已核验的合成事件，调用真实投影和表达服务，无法验证事件提取或核验准确率。

程序检查末轮提示的续聊、语气、克制要求、主题及原文排除。模型检查独立于程序分，在应留出空间的 20 例中要求简短回应含对应的倾听、分享、计划或收尾措辞，排除问号和常见追问词。其他样本检查禁提主题或精确算术答案。常见的预设结果、过度亲昵、提示或证据泄漏会使样本失败。正则只能近似识别，既可能漏掉自然的同义表达，也可能放过生硬说法。未测真人偏好、线上平台投递或自动关系核验。

The separate 32 cases cover eight returns after short feelings, seven plans with feelings, five social closings and twelve restraint or task cases. They add 64 local requests per version. The original 68 cases and scoring remain unchanged. Synthetic preverified relationship events exercise the real projection and expression paths, without testing event extraction or verifier accuracy.

Program checks cover the final cue, tone, instruction to avoid probing, topic and exclusions. The independent model score checks listening, sharing, plan invitations or social closings without question cues in 20 cases. Other cases exclude an earlier topic or require an exact arithmetic answer. Common presumptions, forced intimacy and signs of prompt or evidence leakage fail the case. Lexical checks can miss good paraphrases or accept awkward replies. They do not measure human preference, live delivery or verifier accuracy.

## 陪伴泛化评测 / Companion transfer

```sh
python -m benchmarks.companion_transfer --dry-run
python -m benchmarks.companion_transfer --repo "$BASE" > expansion-before.json
python -m benchmarks.companion_transfer > expansion-after.json
python -m benchmarks.companion_transfer --holdout --repo "$BASE" > general-before.json
python -m benchmarks.companion_transfer --holdout > general-after.json
```

新主集 72 例，独立留出集 36 例。两组在调整提示前冻结，按首轮、末轮、中间输入和间隔去重，与原 100 例无重复。留出集只用于离线检查与最终对照，不根据生成结果调参。合计增加 24 例计划回访、16 例简短感受、22 例社交收尾、18 例数字任务和 28 例应克制的对话。每版新增 216 次本地请求，七组共 208 例、416 次请求。

两组沿用上文模拟 SDK、真实插件、隔离数据库、两轮模型调用及原陪伴集评分。数字题逐题提供不同的精确数字答案，模型提示不包含答案，程序分仅检查未误加续聊或关系提示等隔离条件。分别比较程序分和模型分，接口报错仍算失败。报告不保存原文、答案、提示或令牌。合成用例和字面评分不能代替真实用户评估。

The frozen 72-case expansion and independent 36-case holdout have no duplicate combinations of initial message, return, intervening turn and interval across all 208 cases. Reserve holdout generations for final comparison. The new sets add 24 plan invitations, 16 feelings, 22 social closings, 18 numeric tasks and 28 abstentions. Each version adds 216 local requests for a total of 416.

The runner uses the same simulated SDK, production plugin, isolated databases, two model turns and companion scoring. Each numeric task has its own exact gold answer, withheld from the model. The program score checks isolation from style and continuity cues for these tasks. Compare program and model scores separately. Provider errors fail the case. Reports omit conversation text, prompts, answers and credentials. Lexical checks on synthetic cases cannot establish human preference.

## 四轮连续对话与多模型对照 / Continuous sessions and local model comparison

每个模型、每个版本共 240 个场景。上文的 208 例沿用原评分和上下文重置方式。另有 32 段独立的四轮私聊，覆盖跨周点名续聊、明确收尾、多项并存、重复回访、已核验的友好或克制关系和带问候的任务。每段单独启动插件与临时库，沿用同一私聊会话和模拟时钟。每轮重新生成系统提示，携带本段此前所有用户输入和真实模型回复。实际调用全部完成时共有 544 次请求，任一轮失败即停止该段并记为失败。不会把某轮的系统提示作为历史传给下一轮。

程序分检查末轮是否按需提供续聊或格式提示。模型分检查完整生成、各轮未暴露指定内部标记及末轮主题、追问或精确数字约束。程序分可能因模型历史不同而不同。收尾和克制样本中，模型能从自身上下文看到早期话题，因此另行报告模型主动提起话题的情况。点名题中用户已经给出主题，模型说对主题不能证明系统成功召回。分数只代表本组条件下的自动检查，不能替代真人评价。

Each model and revision runs the 208 original scenarios and 32 separate four-turn private sessions, up to 544 requests. Within each session, the local model receives the current system prompt and prior generated user/assistant exchanges. The plugin records replies and delivery using a simulated clock. Sessions share no chat history. A failed turn stops that session and counts as a failure. Program checks score the final prompt. Model checks cover output completion, internal markers and final-turn constraints. Named requests provide the topic, so a correct response alone does not demonstrate retrieval. Results do not measure human preference.

在本地启动两个兼容的回环端点后运行。输出使用新目录。两次检出共用当前评测代码，按模型报告改进和退步，拒绝混用不同语料、参数或程序版本。每个模型单独计分。为可复现，请另行记录模型文件摘要和推理服务选项。只提供合成场景，不传入真实消息。

Start two compatible loopback servers first. The runner uses the same evaluators for both checkouts, writes aggregate and per-case flags to a fresh directory, and rejects mixed corpora, settings or production trees. Record model file hashes and server flags separately.

```bash
python -m benchmarks.dialogue_sessions --dry-run
python -m benchmarks.compare_dialogues --baseline "$BASE" --candidate . --output .tmp/model-comparison \
  --local Qwen2.5-3B-Instruct-Q4_K_M http://127.0.0.1:48761/v1 \
  --local Qwen3-0.6B-Q8_0 http://127.0.0.1:48762/v1
python -m benchmarks.compare_dialogues --read .tmp/model-comparison/model-{1,2}
```

## 记忆提示措辞对照 / Memory wording comparison

```sh
python -m benchmarks.expression_ablation
python -m benchmarks.expression_ablation --base-url http://127.0.0.1:8080/v1 --model local-model
```

第一条只检查组装，第二条用本机模型和固定的两轮合成历史生成回答。每题建一个临时库，复用同一次召回的结果。12 题闲聊和 4 题事实查询（饮品、目的地、未知职业、姓名）各跑四种提示，共 64 行。

| 模式 / Mode | 记忆提示 / Memory instructions |
| --- | --- |
| `original` | 固定的旧版说明 / Frozen historical preamble |
| `brief` | 精简说明 / Short preamble |
| `off` | 移除说明，保留标题和正文 / Heading and content only |
| `online` | 原样保留当前宿主提示，包括聊天方式及可选的本轮倾听提示 / Preserve the current host prompt, including chat guidance and any single-turn listening cue |

四种模式共享基础要求、人格和已披露的证据。没有记忆标题时保留原提示，遇到无法识别的记忆格式时停止。输出只含标识和指标。`topic` 和 `mentioned` 分别检查提示和回答中的饮品或出行关键词。关键词和问号仅供筛查，自然度仍需独立盲评。

The first command checks assembly. The second generates replies with a loopback model and two fixed synthetic exchanges. Each case uses a fresh temporary database and shares one retrieval result, base instruction, persona and disclosed evidence across the four modes above. Twelve small-talk cases and four probes (drink, destination, unknown job and name) yield 64 rows. Prompts without a memory heading pass through unchanged. An unrecognized memory frame stops the run. Output contains labels and metrics only. `topic` and `mentioned` check drink or travel keywords in the prompt and reply respectively. Keywords and question marks help screen cases. Assess naturalness through independent blind review.

## 内置人格与追问节奏 / Persona and follow-up rhythm

```sh
python -m benchmarks.persona_rhythm
python -m benchmarks.persona_rhythm --base-url http://127.0.0.1:8080/v1 --model local-model
```

第一条只检查组装，第二条调用本机模型。两套内置人格各配两段固定历史和 12 条合成输入，共 48 组。每组跑上述四种模式，另加在 `off` 基础上去掉记忆标题的 `bare`，共 240 行。可用 `--variant bare` 单跑最后一项。每题通过临时宿主加载人格，发现其他记忆或提示时停止，避免误删约束。仅输出指标。分开看明确拒绝追问、倾听、收尾、闲聊和邀请提问。两段历史末句的语义也不同，不能把差异归因于标点。问号、客服词和动作短语只能用于筛查。

Run the assembly check first, then optionally use a loopback model. Two shipped personas, two fixed histories and twelve synthetic inputs give 48 matched groups. Each group uses all four modes above and a fifth that removes the heading from `off`, giving 240 rows. Use `--variant bare` to run only the fifth mode. Each temporary host must inject only the persona and expected frame. Output contains metrics only. Separate stop, listen, close, chat and invite cases. The histories differ in meaning as well as punctuation. Question marks, service phrases and action phrases are screening signals only.

## 停止追问与邀请提问 / Requests to stop or invite questions

```sh
python -m benchmarks.persona_boundaries
python -m benchmarks.persona_boundaries --base-url http://127.0.0.1:8080/v1 --model local-model
```

第一条检查组装。两套人格各配两段历史。每段历史下，5 条拒绝追问的输入跑四种模式和 `cue`，2 条邀请提问的输入只跑四种模式，共 132 行。`cue` 在 `original` 上追加停止追问的指令，预先知道用户意图，仅用于实验。

第二条还会生成回答，由同一模型按下节方法初筛。分开看两类输入的索答率（`asks`），同时检查回复是否过短或重复。回复在内存中经 NFKC 规范化和大小写折叠后只保留字母和数字。`length` 是处理后的长度，`occurrence` 是同一人格、历史、类别和模式下该文本截至当前的出现次数，空串计 0。只输出标识和指标，不输出对话正文。短句或重复本身不能证明敷衍。

The first command checks assembly. For each of two personas and two histories, five stop inputs use the four shared modes plus `cue`, and two invitations use only the four shared modes, yielding 132 rows. The experimental `cue` adds a stop instruction to `original` using prior knowledge of the user's intent.

The second command also generates replies and screens them with the same model as described below. Compare `asks` rates separately for stops and invitations, and check for short or repeated replies. In memory, apply NFKC normalization and case folding, keeping only alphanumeric characters. `length` measures this normalized text. `occurrence` counts exact matches so far within one persona, history, category and mode, with zero for empty text. Output contains only labels and metrics. Brevity or repetition alone cannot establish a dismissive tone.

## 三轮倾听与任务对照 / Three-turn listening and task controls

```sh
python -m benchmarks.listening_sessions
python -m benchmarks.listening_sessions --base-url http://127.0.0.1:8080/v1 --model local-model
```

两套内置人格各有十四对合成对话，覆盖短句和带经历的倾诉，每对共用两条开场用户输入，第三轮分别表达倾听意愿或交代其他任务。第一条命令检查 56 个末轮提示是否按预期触发。第二条命令让本机模型生成 168 条回复，每段独立携带自己的历史。每轮通过临时宿主加载相同人格，不保留跨轮记忆写入。输出仅含标签和指标，问号不能代替对实际追问的人工判断。跨天计划另由续聊集成测试覆盖。

For each of two shipped personas, fourteen pairs share the same two opening user turns. The last turn requests listening or gives a different instruction. The first command checks cue selection in 56 final prompts. The second generates 168 replies through a local model, with separate generated histories per conversation. Each turn loads the same persona in a fresh host, without persistent memory across turns. Only labels and metrics are reported. Question marks do not establish whether an answer was solicited. Separate continuity tests cover next-day plans.

## 五轮倾听与任务对照 / Five-turn listening and task controls

```bash
python -m benchmarks.listening_sessions --five-turn
python -m benchmarks.listening_sessions --five-turn --base-url http://127.0.0.1:8080/v1 --model local-model
```

显式加上 `--five-turn` 可切换到独立的六对合成对话，覆盖多日经历、从求助转为倾诉、重新请求建议和引语翻译。第一条命令检查两套人格共 24 个末轮提示。第二条命令对每套人格的每一对只生成一次前四轮回复，再把完全相同的四轮问答分别交给倾听和任务结尾，共生成 72 条回复。多日经历由用户讲述，不模拟时间推进或跨会话记忆。沿用三轮模式的末轮指标，不输出对话正文。

With `--five-turn`, six new pairs cover events spanning several days, changing preferences between advice and listening, and translation of a quoted request. The first command checks 24 final cues across two personas. The second generates the first four replies once per pair and persona. Both endings receive the same four exchanges, for 72 replies in total. The user narrates elapsed days. The benchmark does not advance a clock or test persistent recall. It reports the same final-turn metrics as the default suite and omits conversation text.

## 初始人格对照 / Initial persona comparison

```sh
python -m benchmarks.persona_initial
python -m benchmarks.persona_initial --base-url http://127.0.0.1:8080/v1 --model local-model
```

固定使用 `original` 记忆说明，临时加载大肥鱼原版、仅保留身份和语气、另写闲聊习惯三种设定。沿用两段历史和 12 条输入，加两条明确要求澄清的输入，共 84 条。第一条命令只检查组装。第二条每题生成一次，再由同一模型分两次读取对话评估，不提供组名或人格提示。question 只检查问号，asks、advice、stock、invented 分别标记索取回答、主动建议、陪伴套话和虚构经历。评估为同模型初筛，可能误判。请分开检查用户要求安静和明确希望被提问的情况。

With the frame fixed to `original`, compare the shipped big_fish text, its identity and tone alone, and a different conversational habit. Two clarification controls extend the rhythm suite to 84 rows. The first command checks assembly. The second generates each answer and asks the same model in two separate requests to label the transcript without the profile or prompt. Compare punctuation (question) with requests for an answer (asks), unsolicited advice, stock reassurance and invented experiences. These fallible self-ratings are exploratory. Check explicit requests for quiet and for questions separately.

```sh
python -m benchmarks.persona_initial --calibrate --base-url http://127.0.0.1:8080/v1 --model local-model
```

用 16 组成对的合成回复检查评估器。每组各有一条要求回应、一条无需回应，分别搭配两段历史，共 64 条。对照 expected 统计 question、legacy_asks（原四项联合判定的第一项）、asks（单独标明角色后判断）的误报和漏报。模型看不到预设标签。这里仅判断有没有索取回答，用户希望澄清时提问是合理的。分数只反映这批开发样例的分类效果。

Calibration uses 16 synthetic pairs with two histories each. One reply per pair requests an answer. Compare question marks, legacy_asks (first flag of the joint review) and asks (a separate role-labeled review) against expected, which is withheld from the model. Count false positives and misses separately. These 64 development checks measure classification only. A question can be appropriate when the user asks for clarification.

## 社交收尾复核 / Social reply review

```sh
python -m benchmarks.social_review
python -m benchmarks.social_review --base-url http://127.0.0.1:8080/v1 --model local-model
python -m benchmarks.social_review --base-url http://127.0.0.1:8080/v1 --model local-model --replay
```

第一条只跑原评分。第二条用致谢、到家或下班、道别和晚安各 6 对合成回复，对照原评分 legacy 与语义判断 semantic。每对含一条合适回复和一条反例，专门检查同义表达漏判和含关键词的错误回复。分别统计误报与漏报。样本刻意覆盖难点，结果不能推算线上准确率。

第三条通过宿主重跑两个开发集的上述类别，在同一条末轮回复上并列报告两项判断。评审仅收到最后一轮对话，看不到预设标签、原评分或人格提示。它无法核对早先的对话事实。默认使用同一模型，可同时指定 `--judge-base-url` 和 `--judge-model` 使用另一台本机服务。复核结果不影响原评分、隐私检查或发布要求。

The first command checks legacy scoring offline. The second compares it with semantic judgments on six pairs each for thanks, arriving home or leaving work, farewells and bedtime. Each pair contains one fitting response and one counterexample. Count misses and false positives separately. This diagnostic set targets difficult paraphrases and misleading keyword matches. It cannot estimate production accuracy.

Replay scores the same final response from each eligible development case through both methods. The reviewer sees only the last exchange, without labels, scores or persona, so it cannot verify earlier facts. By default the generator also reviews. Supply both `--judge-base-url` and `--judge-model` for another loopback reviewer. This supplemental signal leaves frozen scores, privacy checks and release criteria unchanged.
