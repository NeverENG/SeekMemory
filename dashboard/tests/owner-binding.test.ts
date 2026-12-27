import assert from "node:assert/strict"
import { test } from "node:test"
import { Window } from "happy-dom"
import { act, createElement, type ReactNode } from "react"
import { createServer } from "vite"
import { z } from "zod"
import { mockClient } from "../src/dev/mock-client.ts"
import type {
  ManagementClient,
  RuntimeStatus,
} from "../src/features/control/model.ts"
import { astrbotClient } from "../src/infrastructure/astrbot-client.ts"

void test("主人绑定仅在未配置的 AstrBot 提示，先确认再提交，失败后清空绑定码", async () => {
  const dom = new Window({ url: "http://127.0.0.1/" })
  const before = Object.getOwnPropertyDescriptors(globalThis)
  const globals = {
    window: dom,
    document: dom.document,
    navigator: dom.navigator,
    HTMLElement: dom.HTMLElement,
    IS_REACT_ACT_ENVIRONMENT: true,
  }
  for (const [key, value] of Object.entries(globals))
    Object.defineProperty(globalThis, key, { configurable: true, value })
  const vite = await createServer({
    server: { middlewareMode: true, watch: null },
    appType: "custom",
  })
  const { createRoot } = await import("react-dom/client")
  const node = document.createElement("div")
  document.body.append(node)
  const root = createRoot(node)
  try {
    type Props = {
      status: RuntimeStatus
      busy: boolean
      client: ManagementClient
      onAction: () => void
      onRefresh: () => Promise<void>
    }
    const { RuntimePanel } = z
      .object({
        RuntimePanel: z.custom<(props: Props) => ReactNode>(
          (value) => typeof value === "function"
        ),
      })
      .parse(
        await vite.ssrLoadModule(
          "/src/features/control/views/runtime-panel.tsx"
        )
      )
    const base = await mockClient.status()
    const { companion, ...empty } = base
    assert.ok(companion)
    const status = {
      ...empty,
      config: {},
      persona: null,
      ownerBindingAvailable: true,
    }
    let refreshes = 0
    const attempts: string[] = []
    const client: ManagementClient = {
      ...mockClient,
      async bindOwner(code) {
        attempts.push(code)
        if (attempts.length === 1) throw new Error(code)
        return { bound: true, reloadRequired: false }
      },
    }
    const render = (current: RuntimeStatus) =>
      act(async () =>
        root.render(
          createElement(RuntimePanel, {
            status: current,
            busy: false,
            client,
            onAction: () => assert.fail(),
            onRefresh: async () => {
              refreshes++
            },
          })
        )
      )
    await render({ ...status, capabilities: { maintenanceTasks: false } })
    assert.equal(node.querySelector("#owner-code"), null)
    await render({ ...status, config: { owner_umo: "already-set" } })
    assert.equal(node.querySelector("#owner-code"), null)
    await render({ ...status, ownerBindingAvailable: false })
    assert.equal(node.querySelector("#owner-code"), null)
    await render(status)
    const field = node.querySelector<HTMLInputElement>("#owner-code")
    const check = node.querySelector<HTMLInputElement>('input[type="checkbox"]')
    const submit = node.querySelector<HTMLButtonElement>(
      'button[type="submit"]'
    )
    assert.ok(field && check && submit)
    assert.equal(field.type, "password")
    assert.equal(field.autocomplete, "off")
    const change = (code: string) =>
      act(async () => {
        Object.getOwnPropertyDescriptor(
          dom.HTMLInputElement.prototype,
          "value"
        )?.set?.call(field, code)
        dom.document
          .getElementById("owner-code")
          ?.dispatchEvent(new dom.Event("input", { bubbles: true }))
      })
    await change("01234567")
    assert.equal(submit.disabled, true)
    await act(async () => check.click())
    assert.equal(submit.disabled, false)
    await act(async () => submit.click())
    assert.deepEqual(attempts, ["01234567"])
    assert.equal(field.value, "")
    assert.equal(check.checked, false)
    assert.doesNotMatch(node.textContent ?? "", /01234567/)
    assert.match(
      node.querySelector('[role="alert"]')?.textContent ?? "",
      /重新领取/
    )
    await change("12345678")
    await act(async () => check.click())
    await act(async () => submit.click())
    assert.equal(refreshes, 1)
    assert.match(node.textContent ?? "", /已绑定主人/)
    assert.equal(node.querySelector("#owner-code"), null)
    assert.equal(dom.localStorage.length, 0)
    assert.equal(dom.sessionStorage.length, 0)
    await assert.rejects(astrbotClient.bindOwner("1234567"), /8 位/)
  } finally {
    await act(async () => root.unmount())
    await vite.close()
    await dom.happyDOM.close()
    for (const key of Object.keys(globals)) {
      const descriptor = before[key]
      if (descriptor) Object.defineProperty(globalThis, key, descriptor)
      else Reflect.deleteProperty(globalThis, key)
    }
  }
})
