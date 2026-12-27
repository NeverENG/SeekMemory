import { Check } from "lucide-react"

export function SetupProgress({ steps }: { steps: [string, boolean][] }) {
  const next = steps.findIndex(([, done]) => !done)
  const tone = (current: boolean, done: boolean) => {
    if (current) return "bg-primary text-primary-foreground"
    return done
      ? "bg-primary/10 text-foreground"
      : "bg-muted text-muted-foreground"
  }
  return (
    <ol aria-label="接入进度" className="flex flex-wrap gap-2 text-xs">
      {steps.map(([label, done], i) => (
        <li
          key={label}
          aria-current={i === next ? "step" : undefined}
          className={
            "flex items-center gap-1.5 rounded-lg px-2.5 py-2 " +
            tone(i === next, done)
          }
        >
          {done ? (
            <>
              <Check aria-hidden className="size-3.5" />
              <span className="sr-only">已完成</span>
            </>
          ) : (
            <span aria-hidden>{i + 1}</span>
          )}
          {label}
        </li>
      ))}
    </ol>
  )
}
