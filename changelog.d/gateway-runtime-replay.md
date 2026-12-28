### 中文

- Gateway 忽略近期已接收事件的重投，拒绝冲突内容。送达确认需要会话和运行编号，确认已读还需携带匹配的用户消息编号。未支持的错误审计返回 501。

### English

- Gateway suppresses recent event retries and rejects conflicting content. Delivery callbacks require session and run IDs, and read acknowledgements also need the matching user Source ID. Unsupported error recording returns 501.
