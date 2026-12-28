### 中文
- 修复私聊取消指令在入缓冲前失效的问题。运行时门控开启后，Telegram 和 QQ 官 Bot 私聊可按平台回执记录完整流式回复。缺少可核对回执的适配器优先使用普通发送。无需迁移数据或调整配置。

### English
- Fixed a private cancellation race before buffering. With runtime gating enabled, Telegram and QQ Official private streams use platform receipts to record complete replies. Adapters without verifiable receipts request ordinary delivery. No migration or configuration changes are required.
