import assert from "node:assert/strict"
import { test } from "node:test"
import { Window } from "happy-dom"
import { act, createElement, type ReactNode } from "react"
import { createServer } from "vite"
import { z } from "zod"
import { mockClient } from "../src/dev/mock-client.ts"
import { loadGraph, loadClient } from "../src/dev/load-fixtures.ts"
import type { ManagementClient } from "../src/features/control/model.ts"
import type {
  ConsoleClient,
  GraphSort,
  GraphSnapshot,
} from "../src/features/shell/model.ts"

void test("graph workspace", async (t) => {
  const dom = new Window({ url: "http://localhost/#/memory" })
  const before = Object.getOwnPropertyDescriptors(globalThis)
  const globals = {
    window: dom,
    document: dom.document,
    navigator: dom.navigator,
    HTMLElement: dom.HTMLElement,
    Element: dom.Element,
    Node: dom.Node,
    requestAnimationFrame: dom.requestAnimationFrame.bind(dom),
    cancelAnimationFrame: dom.cancelAnimationFrame.bind(dom),
    getComputedStyle: dom.getComputedStyle.bind(dom),
    MutationObserver: dom.MutationObserver,
    ResizeObserver: dom.ResizeObserver,
    IS_REACT_ACT_ENVIRONMENT: true,
  }
  for (const [key, value] of Object.entries(globals))
    Object.defineProperty(globalThis, key, { configurable: true, value })
  const vite = await createServer({
    server: { middlewareMode: true, watch: null, hmr: false },
    appType: "custom",
  })
  const { createRoot } = await import("react-dom/client")
  const node = document.createElement("div")
  document.body.append(node)
  const root = createRoot(node)
  const { MemoryMap } = z
    .object({
      MemoryMap: z.custom<
        (props: {
          client: ConsoleClient
          initialNode: string
          onInspect: (id: string) => void
          readDetail: typeof mockClient.detail
        }) => ReactNode
      >((value) => typeof value === "function"),
    })
    .parse(
      await vite.ssrLoadModule(
        "/src/features/memory-graph/views/memory-map.tsx"
      )
    )
  assert.ok(mockClient.console)
  const calls: GraphSort[] = []
  const pending: Array<(value: GraphSnapshot) => void> = []
  const client: ConsoleClient = {
    ...mockClient.console,
    graph: (sort = "weight") => {
      calls.push(sort)
      return new Promise((resolve) => pending.push(resolve))
    },
  }
  const snapshot = {
    ...loadGraph(),
    limit: 120,
    nodes: loadGraph().nodes.slice(0, 120),
    edges: [],
  }
  const inspected: string[] = []
  const detailReads: string[] = []
  const loadedClient = loadClient(mockClient)
  const readDetail = async (id: string) => {
    detailReads.push(id)
    return loadedClient.detail(id)
  }
  const render = async (port: ConsoleClient, key = "sorting") => {
    await act(async () =>
      root.render(
        createElement(MemoryMap, {
          key,
          client: port,
          initialNode: "",
          onInspect: (id: string) => inspected.push(id),
          readDetail,
        })
      )
    )
  }
  const change = async (label: string, value: string) => {
    const select = dom.document.querySelector(`select[aria-label="${label}"]`)
    assert.ok(select instanceof dom.HTMLSelectElement)
    await act(async () => {
      select.value = value
      select.dispatchEvent(new dom.Event("change", { bubbles: true }))
    })
  }
  const keydown = async (key: string, shiftKey = false) => {
    const picker = dom.document.querySelector('[role="listbox"]')
    assert.ok(picker instanceof dom.HTMLElement)
    await act(async () => {
      picker.dispatchEvent(
        new dom.KeyboardEvent("keydown", {
          key,
          shiftKey,
          bubbles: true,
          cancelable: true,
        })
      )
    })
  }
  try {
    await t.test(
      "switches server sorting, keeps local counts, and handles empty/error states",
      async () => {
        await render(client)
        assert.deepEqual(calls, ["weight"])
        await act(async () => pending[0]?.(snapshot))
        const count = dom.document.querySelector(
          'select[aria-label="星图记忆数量上限"]'
        )
        assert.ok(count instanceof dom.HTMLSelectElement)
        assert.equal(count.value, "80")
        for (const value of ["40", "120", "80"])
          await change("星图记忆数量上限", value)
        assert.deepEqual(calls, ["weight"])
        await change("星图排序", "recent")
        assert.deepEqual(calls, ["weight", "recent"])
        assert.match(dom.document.body.textContent ?? "", /正在读取/)
        // Replacing the port while a request is pending must discard its late response.
        await render({
          ...client,
          graph: async () => ({
            nodes: [],
            edges: [],
            limit: 120,
            total: 1000,
          }),
        })
        await act(async () => pending[1]?.(snapshot))
        assert.match(dom.document.body.textContent ?? "", /暂无可展示的记忆/)
        await render({
          ...client,
          graph: async () => {
            throw new Error("测试读取失败")
          },
        })
        assert.match(
          dom.document.querySelector('[role="alert"]')?.textContent ?? "",
          /测试读取失败/
        )
      }
    )
    await t.test(
      "keyboard navigation previews masked labels and Enter opens details and audit",
      async () => {
        const keyboardPort = {
          ...client,
          graph: async () => ({ ...snapshot, edges: loadGraph().edges }),
        }
        detailReads.length = 0
        await render(keyboardPort, "keyboard")
        const picker = dom.document.querySelector('[role="listbox"]')
        assert.ok(picker instanceof dom.HTMLElement)
        await act(async () => picker.focus())
        await keydown("ArrowDown")
        const active = dom.document.getElementById(
          picker.getAttribute("aria-activedescendant") ?? ""
        )
        assert.match(active?.textContent ?? "", /性能预览记忆 1/)
        assert.deepEqual(detailReads, [])
        await keydown("Enter")
        assert.deepEqual(detailReads, ["load-1"])
        assert.match(
          dom.document.querySelector('[aria-label="选中记忆详情"]')
            ?.textContent ?? "",
          /性能预览记忆 1。/
        )
        const audit = [...dom.document.querySelectorAll("button")].find(
          (button) => button.textContent === "编辑与审计"
        )
        assert.ok(audit)
        await act(async () => audit.click())
        assert.deepEqual(inspected, ["load-1"])
        const related = [...dom.document.querySelectorAll("button")].find(
          (button) => button.textContent === "只看关联记忆"
        )
        assert.ok(related)
        await act(async () => related.click())
        assert.match(dom.document.body.textContent ?? "", /退出关联视图/)
        const exit = [...dom.document.querySelectorAll("button")].find(
          (button) => button.textContent === "退出关联视图"
        )
        assert.ok(exit)
        await act(async () => exit.click())
        await keydown("End")
        await keydown("Enter")
        // The last visible node is protected: keyboard selection must not read its body.
        assert.deepEqual(detailReads, ["load-1"])
        assert.match(
          dom.document.querySelector('[aria-label="选中记忆详情"]')
            ?.textContent ?? "",
          /内容受保护/
        )
        await keydown("Escape")
        assert.equal(
          dom.document.querySelector('[aria-label="选中记忆详情"]'),
          null
        )
        await keydown("Home")
        await keydown("ArrowLeft")
        const last = dom.document.getElementById(
          picker.getAttribute("aria-activedescendant") ?? ""
        )
        assert.match(last?.textContent ?? "", /性能预览记忆 79/)
        await keydown("ArrowRight")
        await keydown("ArrowRight", true)
        await keydown("Enter")
        assert.deepEqual(detailReads, ["load-1", "load-0"])
      }
    )
    await t.test(
      "node routes open targets at positions 80, 81 and 120 without exceeding the display cap",
      async () => {
        const { ConsoleWorkspace } = z
          .object({
            ConsoleWorkspace: z.custom<
              (props: { client: ManagementClient }) => ReactNode
            >((value) => typeof value === "function"),
          })
          .parse(
            await vite.ssrLoadModule(
              "/src/features/shell/console-workspace.tsx"
            )
          )
        assert.ok(loadedClient.console)
        const ranked = await loadedClient.console.graph()
        const routeClient: ManagementClient = {
          ...loadedClient,
          detail: readDetail,
        }
        for (const position of [79, 80, 119]) {
          const target = ranked.nodes[position]
          assert.ok(target)
          await act(async () => {
            dom.location.hash = `/memory?node=${encodeURIComponent(target.id)}`
            dom.dispatchEvent(new dom.HashChangeEvent("hashchange"))
            root.render(
              createElement(ConsoleWorkspace, { client: routeClient })
            )
          })
          const options = [...dom.document.querySelectorAll('[role="option"]')]
          assert.equal(options.length, 80)
          assert.match(
            dom.document.querySelector('[aria-label="选中记忆详情"]')
              ?.textContent ?? "",
            new RegExp(target.label)
          )
          assert.match(
            options.find(
              (option) => option.getAttribute("aria-selected") === "true"
            )?.textContent ?? "",
            new RegExp(target.label)
          )
          const limit = dom.document.querySelector(
            'select[aria-label="星图记忆数量上限"]'
          )
          assert.ok(limit instanceof dom.HTMLSelectElement)
          assert.equal(limit.value, "80")
          await keydown("Escape")
          await keydown("End")
          await keydown("Enter")
          const lastNode = position >= 80 ? target : ranked.nodes[79]
          assert.ok(lastNode)
          assert.match(
            dom.document.querySelector('[aria-label="选中记忆详情"]')
              ?.textContent ?? "",
            new RegExp(lastNode.label)
          )
          await change("星图记忆数量上限", "40")
          assert.equal(
            dom.document.querySelectorAll('[role="option"]').length,
            40
          )
          assert.equal(
            dom.document.querySelector('[aria-label="选中记忆详情"]'),
            null
          )
        }
      }
    )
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
