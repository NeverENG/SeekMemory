import { useRef, useState } from "react"
import { KeyRound } from "lucide-react"
import { Button, Input } from "@/ui"
import type { ManagementClient } from "../model"

export function OwnerBinding({
  bind,
  onBound,
}: {
  bind: NonNullable<ManagementClient["bindOwner"]>
  onBound: (reloadRequired: boolean) => void
}) {
  const [code, setCode] = useState("")
  const [confirmed, setConfirmed] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState("")
  const pending = useRef(false)
  const ready = confirmed && /^[0-9]{8}$/.test(code)

  async function submit() {
    if (!ready || pending.current) return
    pending.current = true
    setBusy(true)
    setError("")
    setCode("")
    setConfirmed(false)
    try {
      const result = await bind(code)
      onBound(result.reloadRequired)
    } catch {
      pending.current = false
      setBusy(false)
      setError(
        "未能确认绑定。请刷新页面核对状态，若仍未绑定，请重新领取绑定码。"
      )
    }
  }

  return (
    <section
      aria-label="首次绑定主人"
      className="surface-panel space-y-4 p-5 sm:p-6"
    >
      <h2 className="flex items-center gap-2 text-lg font-semibold">
        <KeyRound className="size-5 text-primary" aria-hidden />
        连接主人私聊
      </h2>
      <ol className="list-decimal space-y-1 pl-5 text-sm leading-6 text-muted-foreground">
        <li>用你自己的账号私聊机器人，发送「绑定主人」。</li>
        <li>在 5 分钟内填写收到的绑定码。不要使用他人转发的码。</li>
      </ol>
      <form
        autoComplete="off"
        className="space-y-3"
        onSubmit={(event) => {
          event.preventDefault()
          void submit()
        }}
      >
        <label htmlFor="owner-code" className="block text-sm font-medium">
          8 位数字绑定码
        </label>
        <Input
          id="owner-code"
          type="password"
          autoComplete="off"
          inputMode="numeric"
          required
          pattern="[0-9]{8}"
          disabled={busy}
          className="max-w-xs tracking-widest"
          value={code}
          onChange={(event) => {
            setCode(event.target.value.trim())
            setConfirmed(false)
            setError("")
          }}
        />
        <label className="flex items-start gap-2 text-sm leading-5">
          <input
            type="checkbox"
            className="mt-0.5 size-4 shrink-0 accent-primary"
            checked={confirmed}
            disabled={busy}
            required
            onChange={(event) => setConfirmed(event.target.checked)}
          />
          我确认绑定码来自本人的私聊，并将该账号设为主人。
        </label>
        {error && (
          <p role="alert" className="text-sm text-destructive">
            {error}
          </p>
        )}
        <Button type="submit" disabled={busy || !ready}>
          {busy ? "正在绑定…" : "确认绑定主人"}
        </Button>
      </form>
    </section>
  )
}
