### 中文
- Gateway 能确认无事件编号的输入和跨越去重窗口的延迟送达。未确认游标满额时先拒绝新输入，确认后再恢复接收。不同会话复用同一运行编号时分别保存助手回复与交付审计。启动时自动替换审计唯一索引，保留原记录。升级前请备份，跨会话重号后无法直接恢复旧的全局唯一约束。

### English
- Gateway accepts delivery confirmations for inputs without event IDs and for delayed replies beyond the deduplication window. When outstanding cursors reach capacity, it rejects new inputs until confirmations free space. Sessions reusing a run ID keep separate replies and audits. Startup replaces the audit uniqueness index and preserves existing records. Back up first, as the old global constraint cannot be restored directly once sessions reuse a run ID.
