### 中文
- 修复私聊分段输入未进入缓冲时，延迟回复误答上一条消息并把新消息标为已读的问题。重启或缓存淘汰后无法确认的分段等待会静默到期，已约定的提醒不受影响。无需迁移数据或修改配置。

### English
- Deferred private replies no longer answer an older message and mark an uncaptured fragment as read. An unverified multipart wait expires silently after a restart or cache eviction. Queued reminders are unaffected. No data migration or configuration changes are required.
