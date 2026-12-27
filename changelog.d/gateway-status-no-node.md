### 中文

- 没有安装 Node.js 时，Gateway 的 `--status` 和 `--watch` 可通过 Python 查看连接、鉴权和请求队列。网关尚未启动时，持续查看会等待并自动刷新。

### English

- Gateway `--status` and `--watch` now use Python to report connectivity, authentication and queue activity when Node.js is missing. Live checks continue while the Gateway starts.
