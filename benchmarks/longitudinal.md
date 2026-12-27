# 跨周续聊决策 / Cross-week return decisions

```sh
python -m benchmarks.longitudinal --repo "$BASE" > longitudinal-before.json
python -m benchmarks.longitudinal > longitudinal-after.json
```

这 40 例独立于模型集，通过真实 AstrBot 插件路径、临时 SQLite、模拟 SDK 事件和时钟检查末轮提示。覆盖上一自然周点名、转场、指代不清、事项结束、保密、过期、重启、既往问候、关系语气、群聊和临时任务。起点为 UTC+8 的周五。历史助手回复作为合成 Source 写入，关系投影用已核验的合成事件构建。

先核对 `corpus_sha256` 和待测版本，再比较 `passed` 与 `total`。需要接续时应出现相应主题，温和邀请不应追问。需要克制时不应出现续聊提示。另检查提示未带出完整计划、未主动发言、未请求模型。报告只含版本、摘要、用例代号和判断结果。此集不能证明模型遵循提示或真实平台送达，也不评估关系事件核验器。

These 40 independent cases check final prompt decisions using the production AstrBot plugin, temporary SQLite, simulated SDK events and a clock starting on Friday in UTC+8. Scenarios cover named plans from the previous week, intervening turns, ambiguity, closures, privacy, expiry, restart, repeated contact, relationship tone, group boundaries and direct tasks. Prior assistant replies are synthetic Source records. Relationship projections use synthetic events marked as verified.

Compare the target versions and `corpus_sha256` before comparing `passed` with `total`. The runner checks topic selection or absence, warm invitations without probing, no verbatim plan in the cue, no proactive sends and no model calls. Reports contain only versions, digests, case names and decision signals. Model compliance, real delivery and verifier accuracy are outside its scope.

## 跨月计划和偏好变化 / Calendar plans and changes in preference

```sh
python -m benchmarks.long_memory --repo "$BASE" > calendar-before.json
python -m benchmarks.long_memory > calendar-after.json
```

使用同一个评测器运行两个检出，按语料摘要和用例 ID 配对。140 个对话检查覆盖七个主题、跨月、重启、拒绝和多轮转场，另有 64 个偏好检查。按场景族分出 138 个开发样本和 66 个复核样本。两组共用模板和同一作者，不代表独立盲测。这里仅检查插件决策，不评估生成回复。

Run the same evaluator against both checkouts and pair by corpus digest and case ID. The suite has 140 conversation checks across seven topics and 64 preference checks. Scenario families are split into 138 development and 66 review examples. These template-based checks share an author and measure plugin decisions only. They do not establish blind model performance.

## 高频私聊与进展 / Dense conversations and progress

```sh
for suite in dense_history life_goals life_progress memory_evolution; do
    python -m benchmarks."$suite" --repo "$BASE" > "$suite-before.json"
    python -m benchmarks."$suite" > "$suite-after.json"
done
python -m benchmarks.long_dialogue --dry-run
python -m benchmarks.long_dialogue --repo "$BASE" --base-url "$LOCAL_URL" --model "$MODEL" > story-before.json
python -m benchmarks.long_dialogue --base-url "$LOCAL_URL" --model "$MODEL" > story-after.json
```

四组离线检查分别包含 159、128、135、84 个模板场景。高频组统计末轮接收和注入耗时，含插件与临时 SQLite 开销，不含建库或模型推理。8192 条是时间窗口内含本次输入和助手回复的总数，超过上限时预期放弃。用同一检出下的评测器和同一语料对照，逐项核对 ID、正确率、退步及时间，不能以新功能的覆盖率推断所有用户体验。

长对话另测十组，每组 26 轮，跨 30 个模拟日。每次请求回放同组真实生成的最近 8 或最多 25 对消息，末轮读取到 51 条记录。程序决策、末轮话题或阶段、倾听意图、收尾和全程提示泄漏分别核对。使用本机回环模型，建议关闭推理输出。干跑使用固定回复，不给模型得分。规则依赖关键词，不代表真人偏好或独立盲测。报告不保存对话正文。

The four offline suites contain 159, 128, 135 and 84 template cases. Dense timing covers final-turn plugin ingestion and injection, including temporary SQLite but excluding setup and inference. The total window includes the latest input and assistant messages. More than 8192 records must suppress the cue. Use one evaluator, matched IDs and the same corpus across both checkouts.

The separate local model replay spans 30 simulated days in ten 26-turn conversations. It retains the last 8 or up to 25 generated user/assistant pairs per story and reaches 51 records before the final answer. It checks program decisions, final stage or listening behavior, closure and prompt marker leakage. Disable reasoning output. Dry runs use fixed replies with no model score. These keyword checks neither measure human preference nor constitute an independent blind test. Reports omit transcripts.

目标对话的末轮还要提到坚持状态。两组目标样本未提供作品、题材或坚持时长，评分会用关键词排查这几类额外断言。该检查无法识别所有编造内容，比较时须保持评分脚本摘要一致。

The final goal reply must recall the reported effort. The two goal fixtures specify no work, subject matter or duration. Keyword checks flag some unsupported details and cannot detect every fabrication. Compare only runs with matching evaluator hashes.

单独运行 `python -m benchmarks.life_goals --breaks`，可用 `--repo` 选择待测版本。128 个补充场景覆盖 8 种目标，其中 48 个需要承接，80 个应当克制。原有目标测试集保持独立。测试只核对私聊提示，不生成模型回复。

Run `python -m benchmarks.life_goals --breaks` with an optional `--repo` to check 128 additional pause and restart cases across eight goals. The separate suite expects 48 cues and 80 abstentions. It checks private prompt injection without generating model responses.

运行 `python -m benchmarks.life_goals --milestones`，可用 `--repo` 对比版本。8 种目标共 128 个场景，48 个应承接，80 个应克制。覆盖跨月重启、60 条插话、将来计划、转述、重复开始和撤回。这里只评估提示，不评判模型回答。

Run `python -m benchmarks.life_goals --milestones` with an optional `--repo` to compare revisions. The 128 cases cover eight goals with 48 expected cues and 80 abstentions, including restart across a month, 60 intervening turns, future plans, reported speech, competing starts and withdrawal. This suite evaluates prompts only.

运行 `python -m benchmarks.life_goals --mixed-starts`，可用 `--repo` 对比版本。128 个场景中，40 个应能承接目标，88 个应当克制。续聊提示不得复述起步时的感受。该测试不生成模型回复。

Run `python -m benchmarks.life_goals --mixed-starts` with an optional `--repo` to compare revisions. The 128 cases expect 40 goal cues and 88 abstentions. Cues must omit the initial feeling. This suite does not generate model replies.

## 准备阶段的续聊措辞 / Preparation follow-ups

```sh
python -m benchmarks.preparation_dialogue --repo "$BASE" --base-url "$LOCAL_URL" --model "$MODEL"
python -m benchmarks.preparation_dialogue --base-url "$LOCAL_URL" --model "$MODEL"
```

使用同一台本地模型、相同的评测器摘要和关闭思考输出的配置。七个话题各重放上周和上个月两个窗口，每例插入 96 条日常消息并重启插件。只评测末轮生成。grounded 检查话题、准备、过去时间词和少量风险词。每个窗口内，先将话题替换为同一标记并去掉标点和空白，再统计与前面回答整句相同的次数 repeated 和前四个字符相同的次数 same_opening。末轮无回复时中止，不把缺失输出算成措辞变化。报告不输出对话。这是用词检查，不能证明用户更喜欢某种表达。

Use the same loopback model, evaluator digest and disabled reasoning output for both runs. Each of seven topics is replayed across a week and a month with 96 intervening messages and a plugin restart. Only the final turn uses inference. The grounded check looks for the topic, preparation, a past reference and a few risk markers. Within each window, the evaluator masks the topic, removes punctuation and whitespace, and counts later matches of the entire answer (repeated) or its first four characters (same_opening). Missing replies abort the run. Reports omit transcripts. These lexical checks do not measure human preference.
