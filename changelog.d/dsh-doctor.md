### 中文
- DSH 新增只读诊断命令 `npm run doctor`，显示本机 Gateway 连接、待抽取量、平台活动与排查提示。适配器通过固定回环连接提交 DSH 统计标签，兼容旧版内核，不改变插件配置。

### English
- DSH adds a read-only `npm run doctor` check for local Gateway connectivity, pending extraction, platform activity and troubleshooting. The adapter labels requests over direct loopback connections, remains compatible with older kernels and keeps existing settings.
