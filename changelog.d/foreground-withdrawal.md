### 中文

- 前台任务撤销时只撤回自身的让位请求，避免后台回复因旧排队项再次暂停。其他仍有效的请求会保留。

### English

- Cancelling a queued task now withdraws only its own yield request. Older queued work no longer interrupts a background reply on cancellation, and other active requests remain valid.
