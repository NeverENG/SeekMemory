import { useEffect, useState } from "react"
import { Button } from "@/ui"
import { SetupProgress } from "@/ui/setup-progress"
import type { RuntimeStatus } from "../model"

const retrySeconds = 15

export function AstrBotSetup({
  status,
  onRefresh,
  busy,
  reload,
}: {
  status: RuntimeStatus
  onRefresh: (() => Promise<void>) | undefined
  busy: boolean
  reload: boolean
}) {
  const configured = !!status.companion || !!status.config["owner_umo"]
  const [open, setOpen] = useState(!configured)
  const [reading, setReading] = useState(false)
  const [now, setNow] = useState(() => Date.now() / 1000)
  useEffect(() => {
    const deadlines = [
      status.ownerCheck,
      ...(status.platformChecks ?? []),
    ].flatMap((row) =>
      row && row.lastAttempt + 300 > now ? [row.lastAttempt + 300] : []
    )
    const check = status.ownerCheck
    if (check && !check.confirmed && check.lastAttempt + retrySeconds > now)
      deadlines.push(check.lastAttempt + retrySeconds)
    if (!deadlines.length) return
    const timer = setTimeout(
      () => setNow(Date.now() / 1000),
      Math.max(0, Math.min(...deadlines) * 1000 - Date.now())
    )
    return () => clearTimeout(timer)
  }, [status, now])
  const ok = (name: string) =>
    status.checks.some((c) => c.name === name && c.ok)
  const environment = status.ready && ["engine", "ledger", "journal"].every(ok)
  const provider = ok("provider")
  const bound = !!status.companion && !reload
  const owner =
    bound && status.ownerCheck && status.ownerCheck.lastAttempt + 300 > now
      ? status.ownerCheck
      : null
  const rows = status.platformChecks?.filter(
    (row) => row.lastAttempt + 300 > now
  )
  const verified = !!owner && owner.confirmed > 0
  const complete = environment && provider && bound && verified
  const steps: [string, boolean][] = [
    ["环境", environment],
    ["模型配置", provider],
    ["主人绑定", bound],
    ["私聊收发", verified],
    ["完成", complete],
  ]
  const stage = steps.find(([, done]) => !done)?.[0] ?? "已完成"
  let advice =
    "从主人私聊发送「收发验收」或 /sm_check。5 分钟内在原私聊回复「确认收到」加空格和回执中的 6 位数字，再刷新验收。"
  if (!environment)
    advice =
      "请先在页面下方检查引擎、账本和日志。账本异常时请先备份，再排查插件启动日志。"
  else if (!provider)
    advice = configured
      ? "请在 AstrBot 为主人私聊配置可用的对话模型，保存后刷新验收。"
      : "在 AstrBot 的模型配置中选择默认对话模型，保存后刷新验收。"
  else if (reload)
    advice = "请在 AstrBot 重载插件后重新打开管理页，继续验证主人私聊。"
  else if (!bound)
    advice = status.config["owner_umo"]
      ? "主人私聊暂时不可用，请核对插件中的主人配置和访问权限。"
      : "请先在 AstrBot 接入聊天平台并启用插件，再按下方提示绑定自己的私聊。"
  else if (verified)
    advice =
      "接入完成。主人已在" +
      owner.name +
      "私聊确认收到。试试发送「查看陪伴状态」。"
  else if (!rows) advice = "暂时无法读取收发验收，请检查插件版本并刷新。"
  else if (owner) {
    const retry =
      owner.lastAttempt + retrySeconds > now
        ? "同一私聊 15 秒内不会重复发码。"
        : "没收到或连续输错 3 次，可重新发送 /sm_check。只用最新回执。"
    advice = owner.accepted
      ? `SDK 已正常返回，尚未确认送达。在 ${owner.name} 私聊复制回执最后一行，原样回复后刷新验收。${retry}`
      : `未记录 SDK 正常返回。请检查平台连接和发送权限。${retry}`
  }
  return (
    <details
      className="surface-panel p-5 sm:p-6"
      open={open}
      onToggle={(event) => setOpen(event.currentTarget.open)}
    >
      <summary className="cursor-pointer font-semibold">
        AstrBot 接入向导 · {stage}
      </summary>
      <div className="mt-4 space-y-3">
        <SetupProgress steps={steps} />
        <div className="flex flex-wrap items-center justify-between gap-3">
          <p
            className="min-w-0 flex-1 basis-72 text-sm leading-6"
            role="status"
          >
            {advice}
          </p>
          {onRefresh && (
            <Button
              size="sm"
              variant="outline"
              disabled={busy || reading}
              onClick={() => {
                setReading(true)
                void onRefresh().finally(() => setReading(false))
              }}
            >
              {reading ? "正在刷新…" : "刷新验收"}
            </Button>
          )}
        </div>
        <p className="text-xs leading-5 text-muted-foreground">
          {configured ? "检查主人私聊模型配置" : "检查默认模型配置"}
          ，不发起模型请求。收发结果只保留 5 分钟，过期可再次验收，无需重装。
        </p>
        {!!rows?.length && (
          <section className="space-y-2 border-t pt-3 text-xs">
            <h3 className="font-medium">
              近 5 分钟 · 各平台汇总（含其他私聊，不代替主人确认）
            </h3>
            {rows.map((row) => (
              <div
                key={row.name}
                className="flex flex-wrap gap-x-4 gap-y-1 tabular-nums"
              >
                <strong>{row.name}</strong>
                <span>尝试 {row.attempted}</span>
                <span>SDK 返回 {row.accepted}</span>
                <span>确认收到 {row.confirmed}</span>
              </div>
            ))}
          </section>
        )}
      </div>
    </details>
  )
}
