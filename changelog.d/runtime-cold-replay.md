### 中文

- 长时间运行时，较早的回执元数据转入自动清理的临时文件，减少内存增长。迟到的重复回调仍可核对。临时目录不可写时保留内存副本并发出告警。

### English

- Older receipt metadata moves to automatically cleaned temporary files to limit memory growth and recognize late duplicate callbacks. If temporary storage is unavailable, the runtime warns and keeps the entries in memory.
