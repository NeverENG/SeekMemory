### 中文

- 延迟回复在发送前遇到临时状态读取失败或旧交付待补写时，若能确认任务未变并保存状态，则保留本次机会，避免恢复后因尝试次数耗尽而漏回。

### English

- Preserved the remaining deferred reply attempt when a transient state check or pending delivery blocks sending, provided the unchanged claim can be verified and saved.
