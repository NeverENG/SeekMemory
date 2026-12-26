import assert from "node:assert/strict"
import test from "node:test"
import {
  activity,
  gatewayGuidance,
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
  assert.match(ok.title, /最近一次请求成功/)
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
  assert.match(gatewayGuidance(pending, false).detail, /模型/)
  const ledger = { ...pending, ledgerInvalid: true }
  assert.match(gatewayGuidance(ledger, false).title, /账本/)
  assert.match(gatewayGuidance(ledger, true).title, /连接中断/)
  assert.equal(gatewayGuidance(null, false).problem, false)
})

void test("idle DSH setup hints never override activity or ledger errors", () => {
  const idle = { ...snapshot, dsh: null }
  for (const [setup, hint] of [
    ["none", /当前环境未发现/],
    ["single", /1 个配置/],
    ["multiple", /多个配置/],
    ["linked", /源码链接/],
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
      /请求成功/
    )
  }
})
