import { useEffect, useState } from "react"
import { Activity, ChevronDown } from "lucide-react"
import { Button, DetailDrawer } from "@/ui"
import type { GatewayActivity } from "../../infrastructure/gateway"

export function GatewayStatus({
  read,
}: {
  read: () => Promise<GatewayActivity>
}) {
  const [data, setData] = useState<GatewayActivity | null>(null)
  const [error, setError] = useState(false)
  const [open, setOpen] = useState(false)

  useEffect(() => {
    let active = true
    let timer: ReturnType<typeof setTimeout>
    async function update() {
      try {
        const next = await read()
        if (active) {
          setData(next)
          setError(false)
        }
      } catch {
        if (active) {
          setData(null)
          setError(true)
        }
      } finally {
        if (active) timer = setTimeout(() => void update(), open ? 3000 : 15000)
      }
    }
    void update()
    return () => {
      active = false
      clearTimeout(timer)
    }
  }, [read, open])

  const row = data?.dsh
  let label = "正在连接"
  if (error) label = "连接中断"
  if (data) label = "网关在线"
  if (row?.health === "error") label = "DSH 请求失败"
  if (data?.ledgerInvalid) label = "账本异常"
  return (
    <div className="relative">
      <Button
        variant="ghost"
        size="sm"
        aria-expanded={open}
        aria-haspopup="dialog"
        onClick={() => setOpen(!open)}
      >
        <Activity
          className={
            error || data?.ledgerInvalid || row?.health === "error"
              ? "text-destructive"
              : "text-primary"
          }
        />
        {label}
        <ChevronDown />
      </Button>
      <DetailDrawer
        open={open}
        onOpenChange={setOpen}
        title="网关连接详情"
        description="本机网关队列和 DSH 活动"
      >
        <section className="p-6">
          <h2 className="text-xl font-semibold">本机网关 · DeepSeek Harness</h2>
          {error && (
            <p role="alert">请检查网关，重启后从启动器重新打开管理界面。</p>
          )}
          {data && (
            <>
              {data.ledgerInvalid && (
                <p role="alert">账本校验未通过，请保留备份并检查数据。</p>
              )}
              <p className="my-3 text-muted-foreground">
                {row
                  ? "最近请求 " +
                    new Date(row.last_seen_at * 1000).toLocaleString() +
                    " · HTTP " +
                    row.last_status
                  : "暂无 DSH 活动。在宿主中发一条消息后查看。"}
              </p>
              <dl className="grid grid-cols-2 gap-3 sm:grid-cols-4">
                {Object.entries({
                  待抽取: data.pending,
                  网关队列: data.depth + " / " + data.max,
                  请求: row?.requests,
                  失败: row?.errors,
                  捕获: row?.captures,
                  抽取提交: row?.extractions,
                  召回: row?.recalls,
                  交付: row?.deliveries,
                }).map(([key, value]) => (
                  <div className="rounded-lg border bg-muted/30 p-3" key={key}>
                    <dt className="text-xs text-muted-foreground">{key}</dt>
                    <dd className="mt-1 text-lg font-semibold tabular-nums">
                      {value ?? "—"}
                    </dd>
                  </div>
                ))}
              </dl>
              <p className="mt-4 text-xs text-muted-foreground">
                本次启动以来 · 每 3 秒更新 · 召回含未命中请求
              </p>
              {!!data.pending && (
                <p className="mt-2">
                  若持续积压，请核对宿主的模型与自动抽取配置。
                </p>
              )}
            </>
          )}
        </section>
      </DetailDrawer>
    </div>
  )
}
