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
