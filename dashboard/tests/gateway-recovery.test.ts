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
