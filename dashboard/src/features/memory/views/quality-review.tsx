import { useId, useState } from "react"
import { CopyButton } from "@/ui/copy-button"
import { memoryDateFormat } from "./presentation"
import { ChevronRight, ClipboardCheck } from "lucide-react"
import type { MemoryRecord } from "../model"
import {
  previewCommand,
  reviewTargets,
  type Finding,
  type QualityReport,
} from "../quality"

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
              {item.kind !== "evidence" && item.codes.length > 0 && (
                <ReviewChoices
                  key={[item.kind, ...item.codes].join(":")}
                  item={item}
                  links={links}
                  onInspect={onInspect}
                />
              )}
            </li>
          ))}
        </ol>
      </div>
    </details>
  )
}

function ReviewChoices({
  item,
  links,
  onInspect,
}: {
  item: Finding
  links: ReadonlyMap<string, MemoryRecord>
  onInspect: (id: string) => void
}) {
  const name = useId()
  const [keep, setKeep] = useState("")
  const command = previewCommand(item, links, keep)
  const ready = Boolean(previewCommand(item, links, item.codes[0] ?? ""))
  return (
    <fieldset className="min-w-0 space-y-2">
      <legend className="text-xs leading-5 text-muted-foreground">
        {ready
          ? "核对后选择要保留的一条，生成主人私聊预览指令。"
          : "无法匹配整组版本，请刷新记忆库后再试。"}
      </legend>
      {item.codes.map((key) => {
        const row = links.get(key)
        if (!row) return null
        return (
          <div
            key={key}
            className="flex items-center gap-3 rounded-lg bg-muted/50 px-3"
          >
            <label
              htmlFor={name + key}
              aria-label={`保留 ${row.title}，编号末四位 ${key.slice(-4)}`}
              className="flex min-w-0 flex-1 cursor-pointer items-center gap-3 py-2"
            >
              <input
                type="radio"
                id={name + key}
                name={name}
                checked={keep === key}
                disabled={!ready}
                className="size-4 shrink-0 accent-primary"
                onChange={() => setKeep(key)}
              />
              <span className="min-w-0">
                <span className="sr-only">保留</span>
                <span className="block wrap-anywhere">{row.title}</span>
                <span className="text-xs text-muted-foreground">
                  {memoryDateFormat.format(new Date(row.updatedAt))} · 版本{" "}
                  {row.versions[0].revision} · #{key.slice(-4)}
                </span>
              </span>
            </label>
            <button
              type="button"
              onClick={() => onInspect(row.id)}
              className="shrink-0 py-3 text-primary hover:underline"
            >
              核对来源
            </button>
          </div>
        )
      })}
      {command && (
        <div className="space-y-2 rounded-lg border p-3">
          <p className="text-xs leading-5">
            首项保留，其余 {item.codes.length - 1}{" "}
            条待遗忘。将指令发到主人私聊，逐条核实并确认后才会生效。
          </p>
          <code className="block text-xs leading-5 break-words select-all">
            {command}
          </code>
          <CopyButton
            text={command}
            label="复制预览指令"
            success="已复制，请在主人私聊中发送。"
            failure="复制失败，请手动选择上方指令。"
          />
        </div>
      )}
    </fieldset>
  )
}
