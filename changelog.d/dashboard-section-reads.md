### 中文

- 系统页面按需加载，避免在诊断、日志、轨迹和任务页面重复读取记忆列表。暂停生命周期日志后，活动任务不再触发额外日志请求。

### English

- System pages load only the data they need. Diagnostics, logs, traces and tasks skip the memory list. Active tasks no longer trigger extra log requests while logs are paused.
