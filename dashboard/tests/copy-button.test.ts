import assert from "node:assert/strict"
import test from "node:test"
import { Window } from "happy-dom"
import { act, createElement, type ReactNode } from "react"
import { createServer } from "vite"
import { z } from "zod"
type CopyComponent = (props: {
  text: string
  label: string
  success: string
  failure: string
  onManualCopy: () => void
}) => ReactNode

void test("复制只写入点击时的完整值，旧请求失败不改变新条目或抢焦点", async () => {
  const dom = new Window()
  const before = Object.getOwnPropertyDescriptors(globalThis)
  const writes: string[] = []
  let reject: () => void = () => assert.fail("no pending copy")
  Object.defineProperty(dom.navigator, "clipboard", {
    value: {
      async writeText(value: string) {
        writes.push(value)
        if (writes.length === 1)
          await new Promise<void>((_, fail) => {
            reject = () => fail(new Error("denied"))
          })
        if (writes.length === 2) throw new Error("denied")
      },
    },
  })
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
    const { CopyButton } = z
      .object({
        CopyButton: z.custom<CopyComponent>((v) => typeof v === "function"),
      })
      .parse(await vite.ssrLoadModule("/src/ui/copy-button.tsx"))
    let manual = 0
    const render = async (text: string) => {
      await act(async () =>
        root.render(
          createElement(CopyButton, {
            text,
            label: "copy",
            success: "done",
            failure: "failed",
            onManualCopy: () => {
              manual++
            },
          })
        )
      )
      const button = node.querySelector("button")
      assert.ok(button)
      button.focus()
      return button
    }
    const id = "Test-" + "x".repeat(200)
    const first = await render(id)
    assert.equal(writes.length, 0)
    await act(async () => {
      first.click()
      first.click()
    })
    assert.deepEqual(writes, [id])
    const second = await render("next")
    await act(async () => reject())
    assert.equal(manual, 0)
    assert.equal(node.querySelector("[role=status]")?.textContent, "")
    await act(async () => second.click())
    assert.equal(manual, 1)
    assert.match(node.textContent ?? "", /failed/)
    await act(async () => second.click())
    assert.match(node.textContent ?? "", /done/)
    assert.deepEqual(writes, [id, "next", "next"])
  } finally {
    await act(async () => root.unmount())
    await vite.close()
    await dom.happyDOM.close()
    for (const key of Object.keys(globals)) {
      const original = before[key]
      if (original) Object.defineProperty(globalThis, key, original)
      else Reflect.deleteProperty(globalThis, key)
    }
  }
})
