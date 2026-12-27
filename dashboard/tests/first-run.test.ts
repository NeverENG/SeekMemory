import assert from "node:assert/strict"
import { resolve } from "node:path"
import { test } from "node:test"
import { createElement, type ReactNode } from "react"
import { renderToStaticMarkup } from "react-dom/server"
import { createServer } from "vite"
import { z } from "zod"
import { mockClient } from "../src/dev/mock-client.ts"
import {
  type RuntimeStatus,
  type ManagementClient,
} from "../src/features/control/model.ts"

void test("首次接入 · 运行页验收场景", async (t) => {
  const vite = await createServer({
    root: resolve(process.env["FIRST_RUN_DASHBOARD"] ?? "."),
    server: { middlewareMode: true, watch: null, hmr: false },
    appType: "custom",
  })
  t.after(() => vite.close())
  type Props = {
    status: RuntimeStatus
    busy: boolean
    client: ManagementClient
    onAction: () => void
  }
  const { RuntimePanel } = z
    .object({
      RuntimePanel: z.custom<(props: Props) => ReactNode>(
        (v) => typeof v === "function"
      ),
    })
    .parse(
      await vite.ssrLoadModule("/src/features/control/views/runtime-panel.tsx")
    )
  const { statusSchema } = z
    .object({ statusSchema: z.instanceof(z.ZodObject) })
    .parse(await vite.ssrLoadModule("/src/features/control/model.ts"))
  const { companion, ...empty } = await mockClient.status()
  assert.ok(companion)
  const status = { ...empty, companion, platformChecks: [] }
  const ownerCheck = {
    name: "Telegram",
    attempted: 1,
    accepted: 1,
    confirmed: 1,
    lastAttempt: Date.now() / 1000,
  } as const
  const render = (current: RuntimeStatus) =>
    renderToStaticMarkup(
      createElement(RuntimePanel, {
        status: current,
        busy: false,
        client: { ...mockClient, bindOwner: async () => assert.fail() },
        onAction: () => assert.fail(),
      })
    )
  const failure = (name: string) => ({
    ...status,
    ownerCheck,
    checks: status.checks.map((c) => ({ ...c, ok: c.name !== name })),
  })
  const unbound = { ...empty, config: {}, ownerBindingAvailable: true }
  const cases: [string, RuntimeStatus, RegExp, RegExp?][] = [
    ["引擎未启动", { ...unbound, ready: false }, /检查引擎/, /8 位数字绑定码/],
    ["账本不通过", failure("ledger"), /账本异常/, /接入完成/],
    ["日志不通过", failure("journal"), /检查引擎/, /接入完成/],
    ["缺少模型", failure("provider"), /为主人私聊配置/, /接入完成/],
    ["首次绑定", unbound, /8 位数字绑定码/, /接入完成/],
    ["绑定后发起验收", status, /收发验收/, /接入完成/],
    [
      "仅有其他用户确认",
      { ...status, platformChecks: [ownerCheck] },
      /不代替主人确认/,
      /接入完成/,
    ],
    [
      "发送失败",
      { ...status, ownerCheck: { ...ownerCheck, accepted: 0, confirmed: 0 } },
      /检查平台连接/,
      /接入完成/,
    ],
    [
      "SDK 返回不代表送达",
      { ...status, ownerCheck: { ...ownerCheck, confirmed: 0 } },
      /尚未确认送达/,
      /接入完成/,
    ],
    ["主人确认", { ...status, ownerCheck }, /接入完成/, /8 位数字绑定码/],
    [
      "确认过期",
      {
        ...status,
        ownerCheck: { ...ownerCheck, lastAttempt: Date.now() / 1000 - 301 },
      },
      /收发验收/,
      /接入完成/,
    ],
    [
      "旧插件缺少统计",
      { ...empty, companion },
      /暂时无法读取收发验收/,
      /接入完成/,
    ],
    [
      "独立控制台",
      { ...unbound, capabilities: { maintenanceTasks: false } },
      /独立控制台/,
      /AstrBot/,
    ],
  ]
  for (const [name, current, expected, absent] of cases) {
    await t.test(name, () => {
      const html = render(current)
      assert.ok(expected.test(html), String(expected))
      if (absent) assert.ok(!absent.test(html), String(absent))
    })
  }
  for (const name of ["QQ 官方机器人", "Telegram", "微信"] as const) {
    await t.test(name + " · 回执重试遵守 15 秒间隔", (clock) => {
      const now = 1800000000000
      clock.mock.timers.enable({ apis: ["Date"], now })
      const pending = {
        ...ownerCheck,
        name,
        lastAttempt: now / 1000,
        confirmed: 0,
      }
      const current = { ...status, ownerCheck: pending }
      const failed = { ...status, ownerCheck: { ...pending, accepted: 0 } }
      clock.mock.timers.tick(14999)
      for (const value of [current, failed]) {
        assert.match(render(value), /15 秒内不会重复发码/)
        assert.doesNotMatch(render(value), /可重新发送/)
      }
      assert.match(render(current), new RegExp(name + " 私聊.*最后一行"))
      clock.mock.timers.tick(1)
      for (const value of [current, failed]) {
        assert.match(render(value), /可重新发送.*sm_check/)
        assert.doesNotMatch(render(value), /15 秒内不会重复发码/)
      }
      assert.match(render(current), /只用最新回执/)
      clock.mock.timers.tick(285000)
      assert.doesNotMatch(render(current), /尚未确认送达|只用最新回执/)
      assert.match(render(current), /收发验收/)
    })
  }
  await t.test("折叠标题反映当前步骤", () => {
    assert.match(render(unbound), /AstrBot 接入向导 · 主人绑定/)
    assert.match(render(status), /AstrBot 接入向导 · 私聊收发/)
    assert.match(render({ ...status, ownerCheck }), /AstrBot 接入向导 · 已完成/)
  })
  await t.test("平台字段仅接收支持的平台和正尝试计数", () => {
    const parsed = statusSchema.parse({ ...status, ownerCheck })
    assert.deepEqual(parsed["ownerCheck"], ownerCheck)
    for (const change of [
      { attempted: 0 },
      { name: "internal-id" },
      { userId: "internal-id" },
    ])
      assert.equal(
        statusSchema.safeParse({
          ...status,
          platformChecks: [{ ...ownerCheck, ...change }],
        }).success,
        false
      )
  })
})
