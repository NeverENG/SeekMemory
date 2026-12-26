import { useState, useRef, useEffect } from "react"
import { Copy, Monitor, Terminal } from "lucide-react"
import { Button } from "@/ui"

const command = "python scripts/start_gateway.py --panel"

const messages = {
  refresh: "刷新后需要从启动器重新打开管理界面。",
  failed: "自动连接失败。启动链接只能使用一次，有效期为 45 秒。",
  expired: "本次管理会话已失效，请重新打开管理界面。",
  disconnected: "已断开连接。关闭此页面不会停止网关。",
}

export type RecoveryReason = keyof typeof messages

export function GatewayRecovery({
  reason,
  onManual,
}: {
  reason: RecoveryReason
  onManual: () => void
}) {
  const title = useRef<HTMLHeadingElement>(null)
  useEffect(() => {
    title.current?.focus()
  }, [])
  const [copy, setCopy] = useState<"idle" | "pending" | "done" | "failed">(
    "idle"
  )
  const copyCommand = async () => {
    if (copy === "pending") return
    setCopy("pending")
    try {
      await navigator.clipboard.writeText(command)
      setCopy("done")
    } catch {
      setCopy("failed")
    }
  }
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
            重新打开管理界面
          </h1>
          <p
            role="status"
            className="mt-3 text-sm leading-6 text-muted-foreground"
          >
            {messages[reason]}
          </p>
        </div>
        <div className="rounded-xl border bg-muted/30 p-4">
          <h2 className="flex items-center gap-2 font-semibold">
            <Monitor className="size-4 text-primary" aria-hidden="true" />
            在启动菜单选择 7
          </h2>
          <p className="mt-2 text-sm leading-6">
            使用默认数据目录时，在 macOS 上双击仓库根目录的{" "}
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
          <p className="mt-3 leading-6 text-muted-foreground">
            在仓库根目录运行以下命令。使用自定义数据目录时，请附上原来的{" "}
            <code className="whitespace-nowrap">--data-dir</code> 参数。
          </p>
          <div className="mt-2 flex items-start gap-2 rounded-lg bg-muted p-3">
            <Terminal className="size-4 shrink-0" aria-hidden="true" />
            <code className="min-w-0 text-xs break-words select-all">
              {command}
            </code>
          </div>
          <Button
            type="button"
            size="sm"
            variant="outline"
            className="mt-3"
            aria-disabled={copy === "pending"}
            onClick={() => void copyCommand()}
          >
            <Copy aria-hidden="true" />
            复制启动命令
          </Button>
          <p
            role="status"
            className="mt-2 text-xs leading-5 text-muted-foreground"
          >
            {copy === "done" &&
              "已复制。自定义目录请补上原来的 --data-dir 参数。"}
            {copy === "failed" && "无法自动复制，请手动选择上方命令并复制。"}
          </p>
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
