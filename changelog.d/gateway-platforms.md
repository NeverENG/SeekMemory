### 中文
- 本机网关新增需令牌的 `GET /platforms`，按客户端声明的平台汇总本次启动以来的使用量、最近响应和 HTTP 错误。不会据此推断在线状态或个人关系。无需改表或修改配置。

### English
- The authenticated loopback `GET /platforms` endpoint reports usage, last response and HTTP errors by client-declared platform since startup. It does not infer connectivity or individual relationships. No schema or settings changes are needed.
