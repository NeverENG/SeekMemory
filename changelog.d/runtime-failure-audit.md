### 中文

- 修复待补写的审计错误掩盖延迟回复和主动关心失败原因的问题。发送中途收到新消息时，旧发送的失败时间按结束时间记录。

### English

- Preserved the original deferred or proactive reply error while audit writes await retry. Superseded sends now record failure at completion.
