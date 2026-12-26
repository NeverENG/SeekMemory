import { useState } from "react"
import { Copy } from "lucide-react"
import { Button } from "@/ui"
import { gatewayCommand, type GatewayMode } from "./model"

export function GatewayCommand({ mode }: { mode: GatewayMode }) {
  const [windows, setWindows] = useState(false)
  const command = gatewayCommand(mode, windows)
  return (
    <div className="mt-3 space-y-3">
      <p className="text-sm leading-6 text-muted-foreground">
        在包含 start-gateway.command 的解压目录或仓库根目录运行。需要 Python
        3.10 或更新版本。
      </p>
      <label className="flex flex-wrap items-center gap-2 text-sm">
        网关系统
        <select
          className="rounded-md border bg-background px-2 py-1.5 text-foreground"
          value={windows ? "windows" : "unix"}
          onChange={(event) => setWindows(event.target.value === "windows")}
        >
          <option value="unix">macOS / Linux</option>
          <option value="windows">Windows</option>
        </select>
      </label>
      <code className="block rounded-lg bg-muted p-3 text-xs wrap-anywhere select-all">
        {command.split(" ").map((part, index) => (
          <span key={part}>
            {index > 0 && " "}
            <span className="inline-block max-w-full">{part}</span>
          </span>
        ))}
      </code>
      <p className="text-xs leading-5 text-muted-foreground">
        {mode === "multiple" && "请将“配置名”替换为宿主正在使用的名称。"}
        使用自定义数据目录时，请附上原来的{" "}
        <code className="whitespace-nowrap">--data-dir</code> 参数。
      </p>
      <CopyCommand key={command} command={command} />
    </div>
  )
}

function CopyCommand({ command }: { command: string }) {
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
    <>
      <Button
        type="button"
        size="sm"
        variant="outline"
        aria-disabled={copy === "pending"}
        onClick={() => void copyCommand()}
      >
        <Copy aria-hidden="true" />
        复制启动命令
      </Button>
      <p role="status" className="mt-2 text-xs leading-5 text-muted-foreground">
        {copy === "done" && "已复制，请核对参数后运行。"}
        {copy === "failed" && "无法自动复制，请手动选择上方命令并复制。"}
      </p>
    </>
  )
}
