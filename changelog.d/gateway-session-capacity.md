### 中文
- Gateway 现在每个进程最多保留 4096 个运行时会话。满载时创建新会话的输入或无游标交付返回 `503 session_capacity`，已有会话保留未读和游标。可在 `/status` 查看占用，无需迁移数据或调整配置。

### English
- The Gateway now retains up to 4096 runtime sessions per process. At capacity, inputs or cursorless deliveries creating new sessions return `503 session_capacity`. Existing sessions retain unread state and cursors. Check occupancy in `/status`. No migration or configuration changes are required.
