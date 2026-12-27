### 中文

- 已配置自动抽取的 DSH 在成功捕获最终回复后，会将空闲检查提前至约 2 秒后。连续回复合并检查，保留失败退避。默认仍关闭，启用后可能增加模型调用次数。

### English

- With automatic extraction configured, DSH checks for work about two seconds after capturing a final reply when idle. Nearby replies share a check and failure backoff is preserved. Extraction stays off by default. Enabling it may increase model calls.
