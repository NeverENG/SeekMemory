import assert from "node:assert/strict"
import { test } from "node:test"
import { mockClient } from "../src/dev/mock-client.ts"
import { managementClient } from "../src/infrastructure/management-client.ts"
import {
  previewCommand,
  qualitySchema,
  lifecycleSchema,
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

void test("变迁按时间展示，过期节点不能跳转，单项异常不阻断体检", async () => {
  const issued = { date: "2026-01-03", event: "statement", code: null }
  const ended = { date: "2026-01-31", event: "expiry", code: null }
  const expired = {
    kind: "expired",
    reason: "有效期已过",
    advice: "请核对时间",
    timeline: [issued, ended],
  }
  const baseReport = {
    checked: 1,
    limited: false,
    preference: 0,
    expired: 1,
    similar: 0,
    conflict: 0,
    targets: [],
    issues: [expired],
  }
  let lifecycle: unknown = baseReport
  const client = managementClient(async () => ({
    async apiGet() {
      return { records: [row], quality, lifecycle }
    },
    async apiPost() {
      return assert.fail("变迁只读")
    },
  }))
  assert.ok(typeof client.library === "function")
  assert.deepEqual((await client.library()).lifecycle, baseReport)
  for (const timeline of [
    [ended, issued],
    [issued],
    [issued, { ...ended, code }],
    [issued, { ...ended, date: "2026-02-30" }],
  ]) {
    lifecycle = { ...baseReport, issues: [{ ...expired, timeline }] }
    assert.deepEqual(await client.library(), { records: [row], quality })
  }
  const report = lifecycleSchema.parse({
    ...baseReport,
    expired: 0,
    preference: 1,
    targets: [target],
    issues: [
      {
        ...expired,
        kind: "preference",
        timeline: [
          { ...issued, code },
          { ...issued, code: "123456abc123", date: "2026-01-05" },
        ],
      },
    ],
  })
  assert.equal(reviewTargets(report, [row]).get(code), row)
  assert.equal(reviewTargets(report, []).size, 0)
})
