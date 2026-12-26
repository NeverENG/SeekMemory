import {
  useContext,
  useEffect,
  useLayoutEffect,
  useId,
  useRef,
  useState,
  type RefObject,
} from "react"
import { Button } from "@/ui"
import { RouteGuard, type RouteChange } from "./routing"

export function useDraftGuard({
  dirty,
  busy,
  acting,
  reloading,
  onClose,
  onReload,
  subject,
}: {
  dirty: boolean
  busy: boolean
  acting: RefObject<boolean>
  reloading: boolean
  onClose: () => void
  onReload: () => Promise<void>
  subject: string
}) {
  const promptId = useId()
  const [confirm, setConfirm] = useState<
    "close" | "reload" | RouteChange | null
  >(null)
  const keep = useRef<HTMLButtonElement>(null)
  const previousFocus = useRef<HTMLElement | null>(null)
  useEffect(() => {
    if (!dirty) return
    const warn = (event: BeforeUnloadEvent) => {
      event.preventDefault()
    }
    window.addEventListener("beforeunload", warn)
    return () => window.removeEventListener("beforeunload", warn)
  }, [dirty])
  useEffect(() => {
    if (confirm) keep.current?.focus()
    else previousFocus.current?.focus()
  }, [confirm])
  const guard = useContext(RouteGuard)
  useLayoutEffect(() => {
    if (!guard || !(dirty || busy || reloading)) return
    return guard((change) => {
      if (!change) {
        setConfirm((value) => (typeof value === "object" ? null : value))
        return
      }
      if (acting.current || busy || reloading) {
        change.stay()
        return
      }
      if (!confirm && document.activeElement instanceof HTMLElement)
        previousFocus.current = document.activeElement
      setConfirm(change)
    })
  }, [guard, dirty, busy, reloading, confirm, acting])
  const stay = () => {
    if (acting.current || busy || reloading) return
    if (confirm && typeof confirm === "object") confirm.stay()
    setConfirm(null)
  }
  const discard = () => {
    if (acting.current || busy || reloading) return
    if (confirm && typeof confirm === "object" && !confirm.leave()) return
    onClose()
  }
  const requestClose = () => {
    if (acting.current || busy || reloading) return
    if (confirm) {
      stay()
      return
    }
    if (!dirty) {
      onClose()
      return
    }
    if (document.activeElement instanceof HTMLElement)
      previousFocus.current = document.activeElement
    setConfirm("close")
  }

  const requestReload = (button: HTMLElement) => {
    previousFocus.current = button
    setConfirm("reload")
  }
  const reload = async () => {
    try {
      await onReload()
    } finally {
      setConfirm(null)
    }
  }
  const prompt = confirm && (
    <section className="space-y-4 p-6" aria-label="确认放弃草稿">
      <h2 id={promptId} className="text-xl font-semibold">
        放弃未保存的修改？
      </h2>
      <p className="text-sm leading-6 text-muted-foreground">
        {confirm === "reload"
          ? `重新加载成功后，最新版本将替换${subject}。`
          : `关闭后，${subject}将无法恢复。已保存的版本不受影响。`}
      </p>
      <div className="flex flex-wrap gap-2">
        <Button
          ref={keep}
          aria-describedby={promptId}
          type="button"
          variant="outline"
          disabled={reloading}
          onClick={stay}
        >
          保留草稿
        </Button>
        {confirm === "reload" ? (
          <Button
            type="button"
            variant="destructive"
            disabled={reloading}
            onClick={() => void reload()}
          >
            {reloading ? "正在重新加载…" : "放弃并重新加载"}
          </Button>
        ) : (
          <Button type="button" variant="destructive" onClick={discard}>
            {confirm === "close" ? "放弃并关闭" : "放弃并离开"}
          </Button>
        )}
      </div>
    </section>
  )
  return { prompt, requestClose, requestReload }
}
