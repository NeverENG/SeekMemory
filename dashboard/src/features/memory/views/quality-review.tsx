import { ChevronRight, ClipboardCheck } from "lucide-react"
import type { MemoryRecord } from "../model"
import { reviewTargets, type QualityReport } from "../quality"

const labels = {
  conflict: "可能冲突",
  duplicate: "疑似重复",
  evidence: "证据不足",
}

export function QualityReview({
  report,
  records,
  onInspect,
}: {
  report: QualityReport
  records: readonly MemoryRecord[]
  onInspect: (id: string) => void
}) {
  const links = reviewTargets(report, records)
  const total = report.duplicate + report.conflict + report.evidence
  return (
    <details className="surface-panel group px-4 sm:px-5">
      <summary className="flex cursor-pointer list-none flex-wrap items-center gap-x-4 gap-y-2 py-4 text-sm">
        <span className="flex items-center gap-2 font-semibold">
          <ClipboardCheck className="size-4 text-primary" aria-hidden />
          记忆体检
        </span>
        <span className="text-muted-foreground">
          主人私聊 · 已检查 {report.checked} 条事实
        </span>
        <span className="ml-auto flex items-center gap-2">
          {total ? `${total} 项待核对` : "本次未发现疑点"}
          <ChevronRight aria-hidden className="size-4 group-open:rotate-90" />
        </span>
      </summary>
      <div className="border-t pb-4 text-sm">
        <div className="flex flex-wrap gap-x-5 gap-y-1 py-3 tabular-nums">
          {(["conflict", "duplicate", "evidence"] as const).map((kind) => (
            <span key={kind}>
              {labels[kind]} · {report[kind]}
            </span>
          ))}
        </div>
        <p className="text-xs leading-5 text-muted-foreground">
          仅检查已绑定主人私聊中的有效事实。请先核对来源和版本，体检不会自动改写或删除记忆。
          {report.limited &&
            "本次检查或展示已达上限，最多检查 120 条，列出 12 组。"}
        </p>
        <ol className="divide-y">
          {report.issues.map((item, index) => (
            <li key={index} className="mt-2 space-y-2 pt-3">
              <p>
                <strong className="mr-3">{labels[item.kind]}</strong>
                {item.reason}
              </p>
              <p className="leading-6 text-muted-foreground">{item.advice}</p>
              {item.kind !== "evidence" &&
                item.codes.map((key) => {
                  const row = links.get(key)
                  return row ? (
                    <button
                      type="button"
                      key={key}
                      onClick={() => onInspect(row.id)}
                      className="flex w-full items-center gap-3 rounded-lg bg-muted/50 px-3 py-2 text-left hover:bg-muted"
                    >
                      <span className="min-w-0 flex-1 truncate">
                        {row.title}
                      </span>
                      <span className="text-xs text-muted-foreground">
                        版本 {row.versions[0].revision}
                      </span>
                      <span className="text-primary">核对来源</span>
                    </button>
                  ) : (
                    <p key={key} className="text-xs text-muted-foreground">
                      当前列表未找到匹配版本，请清除筛选或刷新。
                    </p>
                  )
                })}
            </li>
          ))}
        </ol>
      </div>
    </details>
  )
}
