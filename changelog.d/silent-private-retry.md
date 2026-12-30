### 中文
- 修复私聊重试可能回复“这条不用回”本身、误标已读或重复发送的问题。原回复仍会重试，重启后无法核对原游标时保留已读位置。无需迁移数据或修改配置。

### English
- Private retries no longer answer a message marked “这条不用回”, mark it read, or send the same reply again when it arrives during a retry. The original input remains eligible for retry. If its cursor is unavailable after restart, the read position stays unchanged. No migration or configuration changes are required.
