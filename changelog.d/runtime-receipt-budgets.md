### 中文
- 限制进程内回执索引的临时磁盘和故障积压。满载时暂停新的后台派发，保留已接收的回执与待补写任务。无需修改数据库或配置。

### English
- Bounded temporary disk usage and overflow for process-local receipt indexes. Background dispatch pauses under pressure while preserving accepted receipts and pending writes. No database or configuration changes are required.
