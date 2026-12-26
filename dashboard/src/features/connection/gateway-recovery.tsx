import { useRef, useEffect } from "react"
import { Monitor } from "lucide-react"
import { Button } from "@/ui"

import { GatewayCommand } from "./gateway-command"

const messages = {
  unavailable:
    "已通过本机网关验证。请稍后重试，无需刷新页面。若多次失败，可用下方方式重新打开。",
  refresh: "刷新后需要从启动器重新打开管理界面。",
  failed: "自动连接失败。启动链接只能使用一次，有效期为 45 秒。",
  expired: "本次管理会话已失效，请重新打开管理界面。",
  disconnected: "已断开连接。关闭此页面不会停止网关。",
}

export type RecoveryReason = keyof typeof messages

export function GatewayRecovery({
  reason,
  onManual,
  onRetry,
}: {
  reason: RecoveryReason
  onRetry: () => void
  onManual: () => void
}) {
  const title = useRef<HTMLHeadingElement>(null)
  useEffect(() => {
    title.current?.focus()
  }, [])
  return (
    <main className="flex min-h-dvh items-center justify-center bg-background p-5 text-foreground">
      <section className="surface-panel w-full max-w-md min-w-0 space-y-6 p-6 sm:p-9">
        <div>
          <p className="text-sm text-muted-foreground">SeekMemory · 本机网关</p>
          <h1
            ref={title}
            tabIndex={-1}
            className="mt-2 text-2xl font-semibold outline-none"
          >
            {reason === "unavailable" ? "网关状态暂不可用" : "重新打开管理界面"}
          </h1>
          <p
            role="status"
            className="mt-3 text-sm leading-6 text-muted-foreground"
          >
            {messages[reason]}
          </p>
        </div>
        {reason === "unavailable" && (
          <Button className="w-full" onClick={onRetry}>
            重试读取状态
          </Button>
        )}
        <div className="rounded-xl border bg-muted/30 p-4">
          <h2 className="flex items-center gap-2 font-semibold">
            <Monitor className="size-4 text-primary" aria-hidden="true" />
            在启动菜单选择 7
          </h2>
          <p className="mt-2 text-sm leading-6">
            使用默认数据目录时，在 macOS 上双击网关目录中的{" "}
            <code className="inline-block max-w-full text-xs break-all">
              start-gateway.command
            </code>
            ，选择“打开 Dashboard 管理界面”。
          </p>
        </div>
        <details className="text-sm">
          <summary className="cursor-pointer font-medium">
            使用终端或自定义目录打开
          </summary>
          <GatewayCommand mode="panel" />
        </details>
        <p className="text-xs leading-5 text-muted-foreground">
          两种方式都保留现有 DSH 配置，无需填写令牌。
        </p>
        <Button variant="outline" className="w-full" onClick={onManual}>
          手动连接其他控制台
        </Button>
      </section>
    </main>
  )
}
