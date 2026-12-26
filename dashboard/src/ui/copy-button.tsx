import { useRef, useState } from "react"
import { Copy } from "lucide-react"
import { Button } from "./index"

interface CopyProps {
  text: string
  label: string
  success: string
  failure: string
  onManualCopy?: () => void
}

export function CopyButton(props: CopyProps) {
  return <CopyAction key={props.text} {...props} />
}

function CopyAction({
  text,
  label,
  success,
  failure,
  onManualCopy,
}: CopyProps) {
  const pending = useRef(false)
  const [state, setState] = useState<"idle" | "pending" | "done" | "failed">(
    "idle"
  )
  const copy = async (button: HTMLButtonElement) => {
    if (pending.current) return
    pending.current = true
    setState("pending")
    try {
      await navigator.clipboard.writeText(text)
      setState("done")
    } catch {
      setState("failed")
      // A permission prompt can outlive the original drawer or keyboard focus.
      if (button.isConnected && document.activeElement === button)
        onManualCopy?.()
    } finally {
      pending.current = false
    }
  }
  return (
    <>
      <Button
        type="button"
        size="sm"
        variant="outline"
        aria-disabled={state === "pending"}
        onClick={(event) => void copy(event.currentTarget)}
      >
        <Copy aria-hidden="true" />
        {label}
      </Button>
      <p
        role="status"
        className="mt-2 text-xs leading-5 text-muted-foreground empty:hidden"
      >
        {state === "pending" && "正在复制…"}
        {state === "done" && success}
        {state === "failed" && failure}
      </p>
    </>
  )
}
