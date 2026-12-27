import assert from "node:assert/strict"
import { test } from "node:test"
import { mockClient } from "../src/dev/mock-client.ts"
import { managementClient } from "../src/infrastructure/management-client.ts"
import {
  previewCommand,
  qualitySchema,
  reviewTargets,
} from "../src/features/memory/quality.ts"

const base = (await mockClient.records())[0]
assert.ok(base)
const row = {
  ...base,
  category: "fact",
  scope: "private",
  state: "active",
} as const
const code = "ab0011223344"
const target = { id: row.id, code, revision: row.versions[0].revision }
const quality = qualitySchema.parse({
  checked: 2,
  limited: false,
  duplicate: 1,
  evidence: 0,
  conflict: 0,
  targets: [target],
  issues: [
    {
      kind: "duplicate",
      reason: "内容相同",
      advice: "核对来源",
      codes: [code],
    },
  ],
})

void test("体检仅跳转到当前可见的私聊事实版本", () => {
  assert.equal(reviewTargets(quality, [row]).get(code), row)
  assert.equal(reviewTargets(quality, []).size, 0)
  for (const change of [
    { scope: "shadow" },
    { category: "secret" },
    { state: "forgotten" },
  ] as const) {
    assert.equal(reviewTargets(quality, [{ ...row, ...change }]).size, 0)
  }
  const newer = { ...target, revision: target.revision + 1 }
  for (const targets of [[newer], [target, newer], [newer, target]]) {
    assert.equal(reviewTargets({ ...quality, targets }, [row]).size, 0)
  }
})

void test("同一次读取返回列表和体检，旧宿主与无效体检保留列表", async () => {
  let calls = 0
  let payload: unknown = quality
  const client = managementClient(async () => ({
    async apiGet(path, query) {
      calls++
      assert.equal(path, "manage/records")
      assert.equal(query, undefined)
      return { records: [row], quality: payload }
    },
    async apiPost() {
      return assert.fail("只读检查不提交变更")
    },
  }))
  assert.ok(typeof client.library === "function")
  assert.deepEqual(await client.library(), { records: [row], quality })
  assert.equal(calls, 1)
  for (const bad of [
    undefined,
    { ...quality, checked: 121 },
    { ...quality, raw: "not allowed" },
    { ...quality, issues: Array(13).fill(quality.issues[0]) },
    { ...quality, targets: [{ ...target, code: "bad" }] },
  ]) {
    payload = bad
    assert.deepEqual(await client.library(), { records: [row] })
  }
})

void test("治理预览必须显式选择保留项，仅复制同组版本编号", () => {
  const second = "a123456789ab"
  const third = "001122334455"
  const links = new Map([
    [code, row],
    [second, { ...row, id: "second" }],
    [third, { ...row, id: "third" }],
  ])
  const item = {
    kind: "duplicate",
    reason: "同文",
    advice: "核实",
    codes: [code, second, third] as [string, string, string],
  } as const
  assert.equal(previewCommand(item, links, ""), null)
  assert.equal(previewCommand(item, links, "unrelated"), null)
  assert.equal(
    previewCommand(item, links, third),
    `预览去重 #${third} #${code} #${second}`
  )
  assert.equal(
    previewCommand({ ...item, kind: "conflict" }, links, second),
    `预览裁决 #${second} #${code} #${third}`
  )
  assert.equal(
    previewCommand({ ...item, kind: "evidence" }, links, second),
    null
  )
  for (const replacement of [row, { ...row, id: "new", session: "other" }]) {
    links.set(second, replacement)
    assert.equal(previewCommand(item, links, code), null)
  }
  links.delete(second)
  assert.equal(previewCommand(item, links, code), null)
})
