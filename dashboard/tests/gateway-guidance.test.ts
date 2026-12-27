import assert from "node:assert/strict"
import test from "node:test"
import {
  activity,
  observeActivity,
  gatewayGuidance,
  gatewaySetupProgress,
  gatewayCommand,
  extractionPatch,
  memoryProgress,
  type GatewayActivity,
} from "../src/features/connection/model.ts"

const row = {
  requests: 1,
  errors: 0,
  captures: 0,
  recalls: 1,
  extractions: 0,
  deliveries: 0,
  last_status: 200,
  last_seen_at: 123,
  health: "ok",
} as const
const snapshot: GatewayActivity = {
  pending: 0,
  depth: 0,
  max: 8,
  ledgerInvalid: false,
  dsh: row,
}

void test("a reachable gateway without traffic does not prove DSH is connected", () => {
  const idle = gatewayGuidance({ ...snapshot, dsh: null }, false)
  assert.match(idle.title, /尚未验证/)
  assert.match(idle.detail, /发一条消息/)
  assert.doesNotMatch(idle.detail, /选 2/)
  const ok = gatewayGuidance(snapshot, false)
  assert.match(ok.title, /尚未观察到消息捕获/)
  assert.doesNotMatch(ok.detail, /已命中|已保存/)
})

void test("the latest request controls recovery advice, not historical errors", () => {
  const failed = { ...row, errors: 1, health: "error" as const }
  const status = (code: number) =>
    gatewayGuidance(
      { ...snapshot, dsh: { ...failed, last_status: code } },
      false
    )
  assert.match(status(403).detail, /主体/)
  assert.match(status(503).detail, /稍后/)
  assert.match(status(500).title, /500/)
  const recovered = gatewayGuidance(
    { ...snapshot, dsh: { ...row, errors: 1 } },
    false
  )
  assert.equal(recovered.problem, false)
  assert.doesNotMatch(recovered.detail, /主体/)
})

void test("disconnect and ledger failures override pending guidance", () => {
  const pending = { ...snapshot, pending: 3, dsh: { ...row, captures: 2 } }
  assert.match(gatewayGuidance(pending, false).detail, /宿主抽取设置/)
  const ledger = { ...pending, ledgerInvalid: true }
  assert.match(gatewayGuidance(ledger, false).title, /账本/)
  const unavailable = gatewayGuidance(ledger, true)
  assert.match(unavailable.title, /暂时无法读取网关状态/)
  assert.match(unavailable.detail, /保留当前页面/)
  assert.doesNotMatch(unavailable.detail, /刷新|断开连接/)
  assert.equal(gatewayGuidance(null, false).problem, false)
})

void test("idle DSH setup hints never override activity or ledger errors", () => {
  const idle = { ...snapshot, dsh: null }
  for (const [setup, hint] of [
    ["none", /当前环境未发现/],
    ["single", /1 个配置/],
    ["multiple", /多个配置/],
    ["linked", /适配器链接/],
    ["unknown", /无法确认/],
    ["future", /发一条消息/],
  ] as const) {
    const data = activity.parse({ ...idle, dshSetup: setup })
    const guidance = gatewayGuidance(data, false)
    assert.match(guidance.detail, hint)
    assert.match(guidance.title, /尚未验证/)
    assert.match(
      gatewayGuidance({ ...data, ledgerInvalid: true }, false).title,
      /账本/
    )
    assert.match(
      gatewayGuidance({ ...data, dsh: row }, false).title,
      /尚未观察到消息捕获/
    )
  }
})

void test("background requests and host error reports do not verify capture", () => {
  for (const fields of [
    { recalls: 0, last_status: 204 },
    { deliveries: 1 },
    { host_errors: 1 },
    { extractions: 1 },
  ]) {
    const parsed = activity.parse({ ...snapshot, dsh: { ...row, ...fields } })
    assert.equal(parsed.dsh?.host_errors, fields.host_errors)
    const result = gatewayGuidance(parsed, false)
    assert.match(result.label, /待验证/)
    assert.match(result.detail, /发一条消息/)
  }
  const captured = gatewayGuidance(
    { ...snapshot, dsh: { ...row, captures: 2, host_errors: 1 } },
    false
  )
  assert.doesNotMatch(captured.label, /待验证/)
  assert.equal(captured.problem, false)
  assert.doesNotMatch(captured.detail, /命中成功|已保存|已写入/)
})

void test("capture windows start fresh, preserve retries and reset on counter rollback", () => {
  const sample = (captures: number, requests = captures + 1) => ({
    ...snapshot,
    dsh: { ...row, captures, requests },
  })
  const start = observeActivity(null, sample(8))
  const retry = observeActivity(start, sample(8))
  const updated = observeActivity(retry, sample(10))
  assert.equal(updated?.newCaptures, 2)
  assert.equal(updated?.captures, 10)
  assert.equal(observeActivity(updated, sample(9))?.newCaptures, 0)
  assert.equal(observeActivity(updated, sample(10, 10))?.newCaptures, 0)
  assert.equal(
    observeActivity(updated, { ...snapshot, ledgerInvalid: true }),
    null
  )
  assert.equal(observeActivity(null, sample(10))?.newCaptures, 0)
  const idle = observeActivity(null, { ...snapshot, dsh: null })
  assert.equal(observeActivity(idle, sample(1))?.newCaptures, 1)
})

void test("DSH commits and global pending counts move independently", () => {
  const sample = (extractions: number, pending: number | null) => ({
    ...snapshot,
    pending,
    dsh: { ...row, requests: 21, captures: 6, extractions },
  })
  const initial = observeActivity(null, sample(3, 4))
  const drain = observeActivity(initial, sample(3, 2))
  assert.equal(drain?.pendingStart, 4)
  assert.equal(drain?.newCommits, 0)
  const growing = observeActivity(drain, sample(5, 7))
  assert.equal(growing?.newCommits, 2)
  assert.equal(growing?.pendingStart, 4)
  const rollback = observeActivity(growing, sample(4, 8))
  assert.equal(rollback?.newCommits, 0)
  assert.equal(rollback?.pendingStart, 8)
  const unknown = observeActivity(null, sample(3, null))
  assert.equal(observeActivity(unknown, sample(5, 0))?.pendingStart, null)
  assert.equal(observeActivity(initial, sample(4, null))?.pendingStart, 4)
  const idle = observeActivity(null, { ...snapshot, dsh: null })
  assert.equal(observeActivity(idle, sample(1, 3))?.newCommits, 1)
})

void test("恢复命令只打开面板，接入按配置数量提示参数", () => {
  for (const windows of [false, true]) {
    const prefix = windows
      ? "python scripts/start_gateway.py"
      : "/bin/sh start-gateway.command"
    assert.equal(gatewayCommand("panel", windows), prefix + " --panel")
    assert.equal(gatewayCommand("status", windows), prefix + " --status")
    assert.equal(gatewayCommand("multiple", windows), null)
    for (const name of [
      "",
      " ",
      "web ",
      "-abc",
      "_abc",
      "配置名",
      "a/b",
      "a.b",
      "web&echo",
      "a;b",
      "a\nb",
      "a\n",
      "a%PATH%",
      "a$HOME",
    ]) {
      assert.equal(gatewayCommand("multiple", windows, name), null)
    }
    assert.equal(
      gatewayCommand("single", windows),
      prefix + " --launch --connect-dsh"
    )
    assert.equal(
      gatewayCommand("multiple", windows, "2_dev-Test"),
      prefix + " --launch --connect-dsh 2_dev-Test"
    )
  }
})

void test("召回只统计本轮成功请求，独立回退时所有增量重新开始", () => {
  const sample = (recalls: number, captures: number, pending: number) => ({
    ...snapshot,
    pending,
    dsh: { ...row, requests: 60, recalls, captures, extractions: captures },
  })
  const start = observeActivity(null, sample(20, 5, 4))
  assert.equal(start?.newRecalls, 0)
  const captured = observeActivity(start, sample(20, 6, 2))
  assert.equal(captured?.newRecalls, 0)
  const next = observeActivity(captured, sample(22, 6, 2))
  assert.equal(next?.newRecalls, 2)
  assert.deepEqual(observeActivity(next, sample(22, 6, 2)), next)
  const rollback = observeActivity(next, sample(21, 6, 1))
  assert.equal(rollback?.newRecalls, 0)
  assert.equal(rollback?.newCaptures, 0)
  assert.equal(rollback?.newCommits, 0)
  assert.equal(rollback?.pendingStart, 1)
  const idle = observeActivity(null, { ...snapshot, dsh: null })
  assert.equal(observeActivity(idle, sample(1, 0, 0))?.newRecalls, 1)
})

void test("本轮 HTTP 失败和宿主上报分开计数，后续成功不掩盖轮询间的失败", () => {
  const sample = (errors: number, hostErrors?: number) => ({
    ...snapshot,
    dsh: {
      ...row,
      requests: 40,
      errors,
      ...(hostErrors === undefined ? {} : { host_errors: hostErrors }),
    },
  })
  const initial = observeActivity(null, sample(8, 5))
  assert.equal(initial?.newErrors, 0)
  assert.equal(initial?.newHostErrors, 0)
  const recovered = observeActivity(initial, sample(9, 5))
  assert.equal(recovered?.newErrors, 1)
  assert.equal(recovered?.newHostErrors, 0)
  const report = observeActivity(recovered, sample(9, 7))
  assert.equal(report?.newHostErrors, 2)
  assert.equal(report?.newErrors, 1)
  assert.deepEqual(observeActivity(report, sample(9, 7)), report)
  for (const rollback of [sample(8, 7), sample(9, 6)]) {
    assert.deepEqual(
      observeActivity(report, rollback),
      observeActivity(null, rollback)
    )
  }
  const idle = observeActivity(null, { ...snapshot, dsh: null })
  assert.equal(observeActivity(idle, sample(0, 1))?.newHostErrors, 1)
  const missing = observeActivity(report, sample(10))
  assert.equal(missing?.newErrors, 2)
  assert.equal(missing?.newHostErrors, null)
  assert.equal(observeActivity(missing, sample(11, 8))?.newHostErrors, null)
  assert.equal(observeActivity(null, sample(11))?.newHostErrors, null)
})

void test("显示运行中网关版本，旧网关和异常版本仍能读取活动", () => {
  const appVersion = "1.2.3-rc.1"
  assert.equal(
    activity.parse({ ...snapshot, appVersion }).appVersion,
    appVersion
  )
  for (const value of [
    undefined,
    null,
    "unknown",
    1,
    "v0.1",
    "1.2.3\npath",
    "1.2.3-" + "x".repeat(80),
  ]) {
    const parsed = activity.parse({ ...snapshot, appVersion: value })
    assert.equal(parsed.appVersion, undefined)
    assert.deepEqual(parsed.dsh, row)
  }
})

void test("配置仅生成模型字段，拒绝空值、密钥和多行输入", () => {
  assert.equal(
    extractionPatch(" local ", "team/m:1"),
    '    extractEnabled: true\n    llmProvider: "local"\n    llmModel: "team/m:1"'
  )
  for (const bad of [
    "",
    "sk-example",
    "a\nb",
    "\tbad",
    "x #comment",
    "https://example.org",
  ]) {
    assert.equal(extractionPatch(bad, "m"), null)
    assert.equal(extractionPatch("p", bad), null)
  }
})
void test("本轮状态不将历史提交或积压下降推断成记忆写入", () => {
  const before = observeActivity(null, {
    ...snapshot,
    pending: 3,
    dsh: { ...row, extractions: 4 },
  })
  const after = observeActivity(before, {
    ...snapshot,
    dsh: { ...row, extractions: 4, captures: 1 },
  })
  assert.match(memoryProgress(before), /等待/)
  assert.match(memoryProgress(after), /已捕获/)
  const done = observeActivity(after, {
    ...snapshot,
    dsh: { ...row, extractions: 5, captures: 1 },
  })
  assert.match(memoryProgress(done), /已提交/)
  assert.match(memoryProgress(observeActivity(done, snapshot)), /等待/)
})

void test("DSH 首次验证只接受同一轮新增捕获和召回，历史活动和异常均不能通过", () => {
  const data = { ...snapshot, dsh: { ...row, captures: 1, host_errors: 0 } }
  const initial = observeActivity(null, data)
  assert.ok(initial)
  assert.equal(gatewaySetupProgress(data, initial, true).tested, false)
  const current = { ...initial, newCaptures: 1, newRecalls: 1 }
  assert.equal(gatewaySetupProgress(data, current, true).tested, true)
  assert.match(
    gatewaySetupProgress(data, current, false).advice,
    /配置对话模型/
  )
  for (const change of [
    { newCaptures: 0 },
    { newRecalls: 0 },
    { newHostErrors: null },
    { newHostErrors: 1 },
    { newErrors: 1 },
  ]) {
    assert.equal(
      gatewaySetupProgress(data, { ...current, ...change }, true).tested,
      false
    )
  }
})

void test("首次接入区分本轮仅捕获和仅召回，不能用历史请求补齐另一步", () => {
  const data = {
    ...snapshot,
    dsh: { ...row, requests: 10, captures: 4, recalls: 4, host_errors: 0 },
  }
  const initial = observeActivity(null, data)
  assert.ok(initial)
  for (const capture of [true, false]) {
    const next = {
      ...data,
      dsh: {
        ...data.dsh,
        requests: 11,
        captures: capture ? 5 : 4,
        recalls: capture ? 4 : 5,
      },
    }
    const current = observeActivity(initial, next)
    assert.ok(current)
    const result = gatewaySetupProgress(next, current, true)
    assert.equal(result.tested, false)
    assert.equal(result.captured, capture)
    assert.equal(result.recalled, !capture)
    assert.match(result.advice, capture ? /injectRecall/ : /普通文字消息/)
    assert.doesNotMatch(result.advice, /已命中|已保存|验证完成/)
    if (capture) {
      assert.doesNotMatch(
        gatewayGuidance(next, false, current).detail,
        /发一条消息/
      )
      assert.match(gatewayGuidance(next, false, initial).detail, /发一条消息/)
    }
    const reset = gatewaySetupProgress(data, initial, true)
    assert.equal(reset.captured || reset.recalled, false)
  }
})

void test("仅召回且未发现本机链接时引导核对消息捕获，不误判接入成功", () => {
  const next = { ...snapshot, dsh: { ...row, host_errors: 0 } }
  const current = observeActivity(
    observeActivity(null, { ...snapshot, dsh: null }),
    next
  )
  assert.ok(current)
  const result = gatewaySetupProgress(next, current, true)
  assert.equal(result.linked, false)
  assert.equal(result.tested, false)
  assert.match(result.advice, /未观察到捕获/)
})

void test("请求异常或宿主错误计数未知时，不把捕获或召回标为验证通过", () => {
  const initial = observeActivity(null, snapshot)
  assert.ok(initial)
  for (const errors of [
    { newHostErrors: null },
    { newHostErrors: 1 },
    { newHostErrors: 0, newErrors: 1 },
  ]) {
    const current = { ...initial, ...errors, newCaptures: 1, newRecalls: 1 }
    const data = { ...snapshot, dsh: { ...row, captures: 1 } }
    const result = gatewaySetupProgress(data, current, true)
    assert.equal(result.captured, false)
    assert.equal(result.recalled, false)
    assert.equal(result.tested, false)
    assert.match(result.advice, /错误/)
    assert.doesNotMatch(result.advice, /injectRecall/)
  }
})
