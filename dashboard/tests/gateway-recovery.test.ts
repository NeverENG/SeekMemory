import assert from "node:assert/strict"
import test from "node:test"
import { gatewayReader } from "../src/infrastructure/gateway.ts"

void test("only a live activity request rejected with 401 ends the integrated session", async (t) => {
  const controller = new AbortController()
  let expired = 0
  let status = 503
  t.mock.method(globalThis, "fetch", async () => new Response(null, { status }))
  const read = gatewayReader("test", controller.signal, () => {
    expired++
  })
  await assert.rejects(read())
  assert.equal(expired, 0)
  status = 401
  await assert.rejects(read())
  assert.equal(expired, 1)
  controller.abort()
  await assert.rejects(read())
  assert.equal(expired, 1)
})

void test("unreadable activity preserves the session for a successful retry", async (t) => {
  const controller = new AbortController()
  const valid = {
    pending: 0,
    depth: 0,
    max: 8,
    ledgerInvalid: false,
    dsh: null,
  }
  const responses = [
    new Response("invalid"),
    Response.json({}),
    Response.json(valid),
  ]
  const read = gatewayReader("test", controller.signal, () =>
    assert.fail("session expired")
  )
  t.mock.method(globalThis, "fetch", async () => responses.shift())
  await assert.rejects(read())
  await assert.rejects(read())
  assert.deepEqual(await read(), valid)
})
