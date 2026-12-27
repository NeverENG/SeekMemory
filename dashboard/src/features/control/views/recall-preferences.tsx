import { useState } from "react"
import { ArrowUpRight, ChevronDown } from "lucide-react"
import { Button, JsonView } from "@/ui"
import type { RuntimeStatus } from "../model"

function count(value: unknown) {
  return typeof value === "number" && Number.isSafeInteger(value) && value >= 0
    ? value
    : null
}

function sourceStatus(budget: RuntimeStatus["budget"]) {
  if (!budget) return "未提供"
  return budget.source_recall_enabled ? "已开启" : "已关闭"
}

export function RecallPreferences({ status }: { status: RuntimeStatus }) {
  const [expanded, setExpanded] = useState(false)
  const { budget, config, persona } = status
  const configured = count(config["budget_chars"])
  const running = budget?.injection_chars
  const limit = count(config["recall_k"])
  const available = !!budget || Object.keys(config).length > 0
  return (
    <section
      className="surface-panel min-w-0 space-y-4 p-5 sm:p-6"
      aria-label="回答时怎样使用记忆"
    >
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 className="text-lg font-semibold">回答时怎样使用记忆</h2>
        <a className="console-link" href={persona ? "#/studio" : "#/store"}>
          {persona ? "调整表达风格与相处边界" : "选择初始人格"}
          <ArrowUpRight size={15} aria-hidden="true" />
        </a>
      </div>
      {available ? (
        <>
          <dl className="grid gap-3 sm:grid-cols-3">
            <div className="rounded-xl bg-muted/40 p-4">
              <dt className="text-xs text-muted-foreground">基础召回条数</dt>
              <dd className="mt-2 font-semibold">
                {limit === null ? "未提供" : limit + " 条"}
              </dd>
            </div>
            <div className="rounded-xl bg-muted/40 p-4">
              <dt className="text-xs text-muted-foreground">
                运行中的记忆预算
              </dt>
              <dd className="mt-2 font-semibold">
                {running === undefined ? "未提供" : running + " 字符"}
              </dd>
              {configured !== null && configured !== running && (
                <dd className="mt-1 text-xs text-muted-foreground">
                  配置值 {configured} 字符
                </dd>
              )}
            </div>
            <div className="rounded-xl bg-muted/40 p-4">
              <dt className="text-xs text-muted-foreground">
                从近期原话补充检索
              </dt>
              <dd className="mt-2 font-semibold">{sourceStatus(budget)}</dd>
              {budget?.source_recall_enabled && (
                <dd className="mt-1 text-xs leading-5 text-muted-foreground">
                  最近 {budget.source_recall_hours} 小时，最多{" "}
                  {budget.source_recall_max_candidates} 条候选
                </dd>
              )}
            </div>
          </dl>
          <p className="text-sm leading-6 text-muted-foreground">
            条数和字符预算决定可参考的记忆范围。实际使用量还受请求限制、相关性和隐私规则影响。
          </p>
          {status.capabilities?.maintenanceTasks !== false && (
            <p className="text-xs leading-5 text-muted-foreground">
              在 AstrBot
              插件配置页调整召回设置。修改字符预算或原话检索设置后，请重载插件并回到这里核对运行值。
            </p>
          )}
          {Object.keys(config).length > 0 && (
            <div>
              <Button
                variant="outline"
                size="sm"
                aria-expanded={expanded}
                onClick={() => setExpanded(!expanded)}
              >
                高级配置（只读）
                <ChevronDown className={expanded ? "rotate-180" : ""} />
              </Button>
              {expanded && (
                <div className="mt-3">
                  <JsonView value={config} />
                </div>
              )}
            </div>
          )}
        </>
      ) : (
        <p className="text-sm leading-6 text-muted-foreground">
          当前宿主未提供召回设置。你可以在人格工作室调整表达风格和相处边界。
        </p>
      )}
    </section>
  )
}
