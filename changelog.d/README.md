# 未发布变更 / Pending changes

每项用户可见改动独立新增一个文件，例如 `recall-impressions.md`。文件名使用小写英文字母、数字和短横线。无需改根目录的 `CHANGELOG.md`。纯重构、测试和内部文档可省略片段。

For each user-visible change, add a separate file such as `recall-impressions.md`. Use lowercase letters, digits and hyphens. Leave the root changelog to release preparation. Internal refactors, tests and documentation may skip fragments.

两种语言的条目数量、顺序和含义须一致，每条独占一行，说明兼容性影响。
Use matching one-line bullets in the same order and mention compatibility impact.

```md
### 中文
- 修复启动时偶发的重复提醒。无需迁移数据或更改配置。

### English
- Fixed duplicate reminders on startup. No data migration or configuration changes are needed.
```

`python scripts/changelog.py --preview` 按文件名排序预览所有待发布内容，包含原有 Unreleased 条目。发布时由 Lead 执行[汇总步骤](../CONTRIBUTING.md#release-packaging)。

Run `python scripts/changelog.py --preview` for a read-only preview in filename order, including existing Unreleased entries. The Lead assembles the changelog during [release preparation](../CONTRIBUTING.md#release-packaging).
