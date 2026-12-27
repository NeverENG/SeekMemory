import { ChevronRight, History } from "lucide-react"
import type { MemoryRecord } from "../model"
import { reviewTargets, type LifecycleReport } from "../quality"

const labels = {
  expired: "已过期",
  preference: "偏好变化",
  conflict: "说法变化",
  similar: "内容相近",
}

export function LifecycleReview({
  report,
  records,
  onInspect,
}: {
  report: LifecycleReport
  records: readonly MemoryRecord[]
  onInspect: (id: string) => void
}) {
  const targets = reviewTargets(report, records)
  return (
    <details className="surface-panel group px-4 sm:px-5">
      <summary className="flex cursor-pointer list-none flex-wrap items-center gap-x-4 gap-y-2 py-4 text-sm">
        <span className="flex items-center gap-2 font-semibold">
          <History aria-hidden className="size-4 text-primary" /> 记忆变迁
        </span>
        <span className="text-muted-foreground">
          主人私聊 · 已检查 {report.checked} 条事实
        </span>
        <span className="ml-auto flex items-center gap-2">
          {report.issues.length} 条时间线
          <ChevronRight aria-hidden className="size-4 group-open:rotate-90" />
        </span>
      </summary>
      <div className="border-t pb-4 text-sm">
        <div className="flex flex-wrap gap-x-5 gap-y-1 py-3 tabular-nums">
          {(["preference", "conflict", "similar", "expired"] as const).map(
            (kind) => (
              <span key={kind}>
                {labels[kind]} · {report[kind]}
              </span>
            )
          )}
        </div>
        <p className="text-xs leading-5 text-muted-foreground">
          发言日按北京时间显示，有效期按宿主本地日期判断。请结合原话判断，系统不会自动覆盖旧记忆。
          {report.limited &&
            "本次最多检查 120 条，展示 12 条时间线，每条最多 4 个节点。"}
        </p>
        <ol className="divide-y">
          {report.issues.map((issue, index) => (
            <li key={index} className="space-y-3 py-4">
              <p>
                <strong className="mr-3">{labels[issue.kind]}</strong>
                {issue.reason}
              </p>
              <ol className="ml-1 border-l pl-4">
                {issue.timeline.map(({ date, code, event }, i) => {
                  const row =
                    code && issue.kind !== "expired"
                      ? targets.get(code)
                      : undefined
                  return (
                    <li key={i} className="relative py-1">
                      <span
                        className="absolute top-2.5 -left-[1.3rem] size-2 rounded-full bg-primary"
                        aria-hidden
                      />
                      <time
                        className="text-xs text-muted-foreground tabular-nums"
                        dateTime={date}
                      >
                        {date} ·{" "}
                        {event === "expiry" ? "有效期截止" : "本人陈述"}
                      </time>
                      {row ? (
                        <button
                          type="button"
                          onClick={() => onInspect(row.id)}
                          className="mt-1 flex w-full items-center justify-between gap-3 rounded-lg bg-muted/50 px-3 py-2 text-left hover:bg-muted"
                        >
                          <span className="min-w-0 wrap-anywhere">
                            {row.title}
                          </span>
                          <span className="shrink-0 text-primary">
                            核对来源
                          </span>
                        </button>
                      ) : (
                        code && (
                          <p className="text-xs text-muted-foreground">
                            当前版本不可用，请刷新记忆库。
                          </p>
                        )
                      )}
                    </li>
                  )
                })}
              </ol>
              <p className="leading-6 text-muted-foreground">{issue.advice}</p>
            </li>
          ))}
        </ol>
      </div>
    </details>
  )
}
