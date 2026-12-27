### 中文

- Gateway 拒绝空的 --data-dir，避免误用当前目录。用户主目录无法解析时，自检返回可操作的提示，保留 JSON 格式且不回显路径。

### English

- Gateway rejects a blank --data-dir to avoid using the working directory. Home expansion failures now produce actionable diagnostics without exposing paths or breaking JSON output.
