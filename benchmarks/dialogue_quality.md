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

对基线与候选分别追加 `--holdout`，单独运行 10 例新措辞、时机和拒绝场景。上下文检查加入 `--dry-run`。主集用于改进提示，留出集单独报告。每版全跑共 60 次模型请求。

Append `--holdout` for 10 additional cases, including five positive continuations. Report these separately from the 20 prompt development cases. Each full evaluation makes 60 model requests per version.
