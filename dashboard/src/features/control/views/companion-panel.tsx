import { Badge } from "@/ui"
import type { RuntimeStatus } from "../model"

const dimensions = [
  ["familiarity", "熟悉度"],
  ["trust", "信任感"],
  ["warmth", "亲切感"],
  ["tension", "紧张度"],
  ["stability", "稳定性"],
  ["confidence", "可信度"],
] as const

const clock = new Intl.DateTimeFormat("zh-CN", {
  month: "2-digit",
  day: "2-digit",
  hour: "2-digit",
  minute: "2-digit",
  timeZone: "Asia/Shanghai",
})

export function CompanionPanel({
  data,
}: {
  data: NonNullable<RuntimeStatus["companion"]>
}) {
  const { relationship, usage, platforms } = data
  const values = relationship.dimensions
  return (
    <section
      className="surface-panel space-y-5 p-5 sm:p-6"
      aria-label="陪伴状态"
    >
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-lg font-semibold">陪伴状态</h2>
          <p className="mt-1 text-xs text-muted-foreground">
            主人私聊 · 发送“查看陪伴状态”也可查询
          </p>
        </div>
        {usage && (
          <div className="text-sm">
            近 7 天活跃 <strong>{usage.activeDays}</strong> 天，收到{" "}
            <strong>{usage.inputCount}</strong> 条消息
            {usage.truncated && (
              <p className="text-xs text-muted-foreground">
                仅统计最近 200 条会话记录
              </p>
            )}
          </div>
        )}
      </div>
      <div className="rounded-xl bg-muted/50 p-4">
        <div className="flex flex-wrap items-center gap-2 text-sm">
          <span className="font-medium">好感度</span>
          {values ? (
            <Badge tone="info">{relationship.label}</Badge>
          ) : (
            <span className="text-muted-foreground">{relationship.label}</span>
          )}
          {relationship.evidenceCount !== null && (
            <span className="text-xs text-muted-foreground">
              依据 {relationship.evidenceCount} 条已核验互动
            </span>
          )}
        </div>
        {values && (
          <dl className="mt-4 grid grid-cols-3 gap-3 text-sm md:grid-cols-6">
            {dimensions.map(([key, label]) => (
              <div key={key}>
                <dt className="text-xs text-muted-foreground">{label}</dt>
                <dd className="mt-1 font-medium">{values[key]}</dd>
              </div>
            ))}
          </dl>
        )}
      </div>
      <div className="space-y-2">
        <h3 className="text-sm font-medium">平台活动</h3>
        <p className="text-xs text-muted-foreground">
          本次启动以来所有会话的汇总，最近输入时间为北京时间。
        </p>
        {platforms.length === 0 && (
          <p className="text-sm text-muted-foreground">尚未收到平台消息</p>
        )}
        {platforms.map((row) => (
          <div
            key={row.name}
            className="flex flex-wrap items-center justify-between gap-2 border-t pt-3 text-sm"
          >
            <div>
              <span className="font-medium">{row.name}</span>
              <span className="ml-3 text-xs text-muted-foreground">
                {clock.format(row.lastSeen * 1000)}
              </span>
            </div>
            <div className="flex flex-wrap items-center gap-3 tabular-nums">
              <span>输入 {row.received}</span>
              <span>管理回复 {row.commands}</span>
              <Badge tone={row.failed ? "warning" : "info"}>
                失败 {row.failed}
              </Badge>
            </div>
          </div>
        ))}
      </div>
    </section>
  )
}
