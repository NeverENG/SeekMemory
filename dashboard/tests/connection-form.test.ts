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

void test("console connection handles retries and displays only host-supported recall settings", async () => {
  const dom = new Window({ url: "http://127.0.0.1:8766/" })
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
  type Props = {
    defaultUrl: string
    notice: string
    onConnect: (url: string, token: string) => Promise<void>
  }
  const exported = z
    .object({
      ConnectionForm: z.custom<(props: Props) => ReactNode>(
        (value) => typeof value === "function"
      ),
    })
    .parse(
      await vite.ssrLoadModule("/src/features/connection/connection-form.tsx")
    )
  let rejectConnection: (reason: Error) => void = () =>
    assert.fail("connection not pending")
  let calls = 0
  try {
    await act(async () =>
      root.render(
        createElement(exported.ConnectionForm, {
          defaultUrl: "http://127.0.0.1:8766/api/",
          notice: "",
          onConnect: async (url) => {
            assert.equal(url, "http://127.0.0.1:8766/api/")
            calls++
            return new Promise<void>((_resolve, reject) => {
              rejectConnection = reject
            })
          },
        })
      )
    )
    assert.equal(
      node.querySelector('label[for="console-api"]')?.textContent,
      "API 地址"
    )
    assert.equal(
      node.querySelector('label[for="console-token"]')?.textContent,
      "管理员令牌"
    )
    const password = node.querySelector("#console-token")
    assert.equal(password?.getAttribute("type"), "password")
    assert.equal(password?.getAttribute("autocomplete"), "off")
    const form = dom.document.querySelector("form")
    assert.ok(form)
    await act(async () =>
      form.dispatchEvent(
        new dom.Event("submit", { bubbles: true, cancelable: true })
      )
    )
    assert.equal(calls, 1)
    assert.equal(node.querySelector("button")?.disabled, true)
    assert.equal(
      node.querySelector("#console-api")?.hasAttribute("disabled"),
      true
    )
    await act(async () =>
      form.dispatchEvent(
        new dom.Event("submit", { bubbles: true, cancelable: true })
      )
    )
    assert.equal(calls, 1)
    await act(async () => rejectConnection(new Error("PRIVATE_SENTINEL")))
    assert.match(
      node.querySelector('[role="alert"]')?.textContent ?? "",
      /连接失败/
    )
    assert.ok(!node.textContent?.includes("PRIVATE_SENTINEL"))
    assert.equal(node.querySelector("button")?.disabled, false)
    assert.equal(dom.localStorage.length, 0)
    assert.equal(dom.sessionStorage.length, 0)
    // Gateway recovery is an in-memory detour. A return must not submit
    // the form, replay a launch ticket, or reintroduce the old URL fragment.
    const { StandaloneApp } = z
      .object({
        StandaloneApp: z.custom<(props: { defaultUrl: string }) => ReactNode>(
          (value) => typeof value === "function"
        ),
      })
      .parse(await vite.ssrLoadModule("/src/StandaloneApp.tsx"))
    const button = (text: string) => {
      const found = Array.from(node.querySelectorAll("button")).find(
        (b) => b.textContent === text
      )
      assert.ok(found, text)
      return found
    }
    const renderApp = async (key: string) => {
      await act(async () =>
        root.render(
          createElement(StandaloneApp, {
            key,
            defaultUrl: "http://127.0.0.1:8766/api/",
          })
        )
      )
    }
    const originalFetch = globalThis.fetch
    const requests: string[] = []
    const fixtureToken = "PRIVATE_SENTINEL".repeat(3)
    const codes = [503, 504, 401, 503, 403]
    try {
      globalThis.fetch = async (url, init) => {
        const path = new URL(
          url instanceof Request ? url.url : url,
          dom.location.href
        ).pathname
        requests.push(init?.method + " " + path)
        if (path === "/api/launch")
          return Response.json({ token: fixtureToken })
        return new Response("PRIVATE_SENTINEL", {
          status: codes.shift() ?? 500,
        })
      }
      dom.history.replaceState(null, "", "/#launch=fixture")
      await renderApp("busy")
      assert.equal(dom.location.hash, "")
      assert.equal(document.activeElement, node.querySelector("h1"))
      const retry = button("重试读取状态")
      await act(async () => {
        retry.click()
        retry.click()
      })
      assert.doesNotMatch(node.textContent ?? "", /PRIVATE_SENTINEL/)
      await act(async () => button("重试读取状态").click())
      assert.match(node.textContent ?? "", /会话已失效/)
      assert.doesNotMatch(node.textContent ?? "", /重试读取状态/)
      assert.deepEqual(requests, [
        "POST /api/launch",
        ...Array<string>(3).fill("GET /api/manage/status"),
      ])
      dom.history.replaceState(null, "", "/#launch=fixture2")
      await renderApp("switch")
      button("重试读取状态")
      await act(async () => button("手动连接其他控制台").click())
      await act(async () => button("返回网关启动指引").click())
      assert.doesNotMatch(node.textContent ?? "", /重试读取状态/)
      dom.history.replaceState(null, "", "/#launch=fixture3")
      await renderApp("forbidden")
      assert.doesNotMatch(node.textContent ?? "", /重试读取状态/)
      assert.equal(dom.localStorage.length + dom.sessionStorage.length, 0)
    } finally {
      globalThis.fetch = originalFetch
    }
    dom.history.replaceState(null, "", "/?gateway=1#/home")
    await renderApp("gateway")
    assert.equal(document.activeElement, node.querySelector("h1"))
    await act(async () => button("手动连接其他控制台").click())
    assert.equal(dom.location.search, "")
    assert.equal(document.activeElement, node.querySelector("#console-api"))
    assert.equal(
      node.querySelector<HTMLInputElement>("#console-api")?.value,
      ""
    )
    const back = button("返回网关启动指引")
    assert.equal(back.type, "button")
    await act(async () => back.click())
    assert.equal(dom.location.search, "?gateway=1")
    assert.equal(dom.location.hash, "")
    assert.match(node.textContent ?? "", /刷新后需要/)
    assert.equal(node.querySelector("#console-token"), null)
    await act(async () => button("手动连接其他控制台").click())
    await renderApp("refresh")
    assert.doesNotMatch(node.textContent ?? "", /返回网关启动指引/)
    assert.equal(
      node.querySelector<HTMLInputElement>("#console-api")?.value,
      "http://127.0.0.1:8766/api/"
    )
    assert.ok(node.querySelector("#console-token"))
    type Page = (props: { label: string }) => ReactNode
    const { deferredPage } = z
      .object({
        deferredPage: z.custom<(load: () => Promise<Page>) => Page>(
          (value) => typeof value === "function"
        ),
      })
      .parse(await vite.ssrLoadModule("/src/features/shell/deferred-page.tsx"))
    let attempts = 0
    const Deferred = deferredPage(async () => {
      if (++attempts === 1) throw Error("PRIVATE_SENTINEL")
      return ({ label }) => createElement("h1", null, label)
    })
    assert.equal(attempts, 0)
    await act(async () =>
      root.render(createElement(Deferred, { label: "recovered" }))
    )
    assert.match(node.textContent ?? "", /页面资源加载失败/)
    assert.doesNotMatch(node.textContent ?? "", /PRIVATE_SENTINEL/)
    await act(async () => button("重试").click())
    assert.equal(node.querySelector("h1")?.textContent, "recovered")
    await act(async () =>
      root.render(createElement(Deferred, { label: "updated" }))
    )
    assert.equal(node.querySelector("h1")?.textContent, "updated")
    assert.equal(attempts, 2)
    type RuntimeProps = {
      status: RuntimeStatus
      busy: boolean
      client: ManagementClient
      onAction: () => void
    }
    const runtime = z
      .object({
        RuntimePanel: z.custom<(props: RuntimeProps) => ReactNode>(
          (value) => typeof value === "function"
        ),
      })
      .parse(
        await vite.ssrLoadModule(
          "/src/features/control/views/runtime-panel.tsx"
        )
      )
    const status = await mockClient.status()
    const { HomePage } = z
      .object({
        HomePage: z.custom<
          (props: {
            client: ManagementClient
            status: RuntimeStatus | null
            loading: boolean
          }) => ReactNode
        >((value) => typeof value === "function"),
      })
      .parse(await vite.ssrLoadModule("/src/features/home/views/home-page.tsx"))
    const renderHome = async (
      current: RuntimeStatus | null,
      loading = false
    ) => {
      await act(async () =>
        root.render(
          createElement(HomePage, {
            client: mockClient,
            status: current,
            loading,
          })
        )
      )
    }
    await renderHome(null, true)
    assert.match(node.textContent ?? "", /正在读取当前人格/)
    assert.equal(node.querySelector(".console-hero-action"), null)
    await renderHome(null)
    assert.match(node.textContent ?? "", /重试连接/)
    assert.doesNotMatch(node.textContent ?? "", /第一次人格记录|选择初始人格/)
    await renderHome({ ...status, ready: false, persona: null })
    assert.match(node.textContent ?? "", /尚未就绪/)
    assert.equal(node.querySelector(".console-hero-action"), null)
    await renderHome({ ...status, ready: true, persona: null })
    assert.equal(
      node.querySelector(".console-hero-action")?.textContent,
      "选择初始人格"
    )
    assert.ok(status.persona)
    await renderHome({
      ...status,
      persona: { ...status.persona, text: "", revisions: [] },
    })
    assert.equal(
      node.querySelector(".console-hero-action")?.textContent,
      "打理当前人格"
    )
    assert.doesNotMatch(
      node.textContent ?? "",
      /第一次人格记录|选择一个初始人格/
    )
    await act(async () =>
      root.render(
        createElement(runtime.RuntimePanel, {
          status: {
            ...status,
            persona: null,
            config: {},
            capabilities: { maintenanceTasks: false },
          },
          busy: false,
          client: mockClient,
          onAction: () => assert.fail("unavailable maintenance cannot start"),
        })
      )
    )
    assert.match(node.textContent ?? "", /独立控制台未启用/)
    assert.ok(!node.textContent?.includes("AstrBot"))
    for (const button of node.querySelectorAll("button"))
      assert.equal(button.disabled, true)
    assert.match(node.textContent ?? "", /未提供召回设置/)
    assert.equal(
      node.querySelector('a[href="#/store"]')?.textContent,
      "选择初始人格"
    )
    const renderHost = async (current: RuntimeStatus) => {
      await act(async () =>
        root.render(
          createElement(runtime.RuntimePanel, {
            status: current,
            busy: false,
            client: mockClient,
            onAction: () =>
              assert.fail("reading settings should never trigger maintenance"),
          })
        )
      )
      const panel = node.querySelector('[aria-label="回答时怎样使用记忆"]')
      assert.ok(panel)
      return panel
    }
    const host = {
      ...status,
      persona: null,
      config: { owner_umo: "PRIVATE_SENTINEL", recall_k: 8, budget_chars: 900 },
      budget: {
        injection_chars: 600,
        system_chars: 1600,
        group_context_messages: 20,
        history_messages: 24,
        source_recall_enabled: true,
        source_recall_hours: 12,
        source_recall_max_candidates: 80,
        estimate_tokens: 1375,
      },
    }
    const summary = await renderHost(host)
    assert.match(summary.textContent ?? "", /8 条/)
    assert.match(summary.textContent ?? "", /600 字符/)
    assert.match(summary.textContent ?? "", /900 字符/)
    assert.match(summary.textContent ?? "", /12 小时/)
    assert.match(summary.textContent ?? "", /80 条/)
    assert.ok(!node.textContent?.includes("PRIVATE_SENTINEL"))
    const advanced = summary.querySelector("button")
    assert.ok(advanced)
    await act(async () => advanced.click())
    assert.match(summary.textContent ?? "", /PRIVATE_SENTINEL/)
    await act(async () => advanced.click())
    const off = await renderHost({
      ...host,
      budget: { ...host.budget, source_recall_enabled: false },
    })
    assert.doesNotMatch(off.textContent ?? "", /12 小时|80 条/)
    const missing = await renderHost({
      ...host,
      config: { recall_k: -1, budget_chars: 900 },
      budget: null,
    })
    assert.doesNotMatch(missing.textContent ?? "", /-1 条|600 字符/)
    assert.match(missing.textContent ?? "", /未提供/)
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
