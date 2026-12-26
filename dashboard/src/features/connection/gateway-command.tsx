import { useId, useState } from "react"
import { Copy } from "lucide-react"
import { Button, Input } from "@/ui"
import { gatewayCommand, type GatewayMode } from "./model"

export function GatewayCommand({ mode }: { mode: GatewayMode }) {
  const [windows, setWindows] = useState(false)
  const [profile, setProfile] = useState("")
  const id = useId()
  const status = mode === "multiple" ? gatewayCommand("status", windows) : null
  const command = gatewayCommand(mode, windows, profile)
  return (
    <div className="mt-3 space-y-3">
      <p className="text-sm leading-6 text-muted-foreground">
        在包含 start-gateway.command 的解压目录或仓库根目录运行。需要 Python
        3.10 或更新版本。
        {mode !== "panel" &&
          "诊断和接入需要 Node.js 22.16+，请使用与网关相同的 DSH_HOME。"}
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
      <p className="text-xs leading-5 text-muted-foreground">
        使用自定义数据目录时，请为每条命令附上原来的{" "}
        <code className="whitespace-nowrap">--data-dir</code> 参数。
      </p>
      {status && (
        <>
          <h4 className="font-medium">1. 查看本机配置</h4>
          <CopyCommand key={status} command={status} label="复制状态命令" />
          <p className="text-xs leading-5 text-muted-foreground">
            从终端的 DSH
            列表中找到正在使用的配置。仅接入标为「未接入」的配置，已有其他安装时请先核对。
          </p>
          <label className="block font-medium" htmlFor={id}>
            2. 输入 DSH 配置名
          </label>
          <Input
            id={id}
            value={profile}
            autoComplete="off"
            autoCapitalize="none"
            spellCheck={false}
            onChange={(event) => setProfile(event.target.value)}
            aria-invalid={!!profile && !command}
            aria-describedby={id + "-help"}
          />
          <p
            id={id + "-help"}
            role="status"
            className="text-xs leading-5 text-muted-foreground"
          >
            {profile && !command
              ? "格式有误。请用英文字母或数字开头，后续还可使用短横线和下划线。"
              : "请保留大小写。页面仅检查格式，启动器会核对配置是否存在。"}
          </p>
        </>
      )}
      {command && (
        <CopyCommand
          key={command}
          command={command}
          label={status ? "复制接入命令" : "复制启动命令"}
        />
      )}
    </div>
  )
}

function CopyCommand({ command, label }: { command: string; label: string }) {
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
      <code className="block rounded-lg bg-muted p-3 text-xs wrap-anywhere select-all">
        {command.split(" ").map((part, index) => (
          <span key={index + part}>
            {index > 0 && " "}
            <span className="inline-block max-w-full">{part}</span>
          </span>
        ))}
      </code>
      <Button
        type="button"
        size="sm"
        variant="outline"
        aria-disabled={copy === "pending"}
        onClick={() => void copyCommand()}
      >
        <Copy aria-hidden="true" />
        {label}
      </Button>
      <p role="status" className="mt-2 text-xs leading-5 text-muted-foreground">
        {copy === "done" && "已复制，请核对参数后运行。"}
        {copy === "failed" && "无法自动复制，请手动选择上方命令并复制。"}
      </p>
    </>
  )
}
