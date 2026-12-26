import { useEffect, useState } from "react"
import { Activity, ArrowUpRight, ChevronDown } from "lucide-react"
import { Button, DetailDrawer } from "@/ui"
import { gatewayGuidance, type GatewayActivity } from "./model"

export function GatewayStatus({
  read,
}: {
  read: () => Promise<GatewayActivity>
}) {
  const [data, setData] = useState<GatewayActivity | null>(null)
  const [error, setError] = useState(false)
  const [open, setOpen] = useState(false)
  const [attempt, setAttempt] = useState(0)
  const [checking, setChecking] = useState(false)

  useEffect(() => {
    let active = true
    let timer: ReturnType<typeof setTimeout>
    async function update() {
      setChecking(true)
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
        if (active) {
          setChecking(false)
          timer = setTimeout(() => void update(), open ? 3000 : 15000)
        }
      }
    }
    void update()
    return () => {
      active = false
      clearTimeout(timer)
    }
  }, [read, open, attempt])

  const row = data?.dsh
  const { label, title, detail, problem } = gatewayGuidance(data, error)
  return (
    <div className="relative">
      <Button
        variant="ghost"
        size="sm"
        aria-expanded={open}
        aria-haspopup="dialog"
        onClick={() => setOpen(!open)}
      >
        <Activity className={problem ? "text-destructive" : "text-primary"} />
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
          <div className="my-4 rounded-xl border bg-muted/30 p-4" role="status">
            <h3
              className={
                problem ? "font-semibold text-destructive" : "font-semibold"
              }
            >
              {title}
            </h3>
            <p className="mt-2 text-sm leading-6 text-muted-foreground">
              {detail}
            </p>
          </div>
          {!row &&
            !problem &&
            (data?.dshSetup === "single" || data?.dshSetup === "multiple") && (
              <details
                key={data.dshSetup}
                className="mb-4 rounded-xl border p-4 text-sm"
              >
                <summary className="cursor-pointer font-medium">
                  如何接入 DSH 配置
                </summary>
                <p className="mt-3 leading-6">
                  退出宿主后，在仓库根目录运行。启动器会备份并修改所选配置，链接当前源码。
                </p>
                <code className="my-3 block rounded-lg bg-muted p-3 text-xs wrap-anywhere select-all">
                  python scripts/start_gateway.py{" "}
                  <span className="whitespace-nowrap">--launch</span>{" "}
                  <span className="whitespace-nowrap">--connect-dsh</span>
                  {data.dshSetup === "multiple" && " 配置名"}
                </code>
                <p className="text-xs leading-5 text-muted-foreground">
                  {data.dshSetup === "multiple" &&
                    "请将“配置名”替换为宿主正在使用的名称。"}
                  使用自定义数据目录时，请附上原来的{" "}
                  <code className="whitespace-nowrap">--data-dir</code> 参数。
                </p>
              </details>
            )}
          <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
            <span className="text-xs text-muted-foreground">
              {row
                ? "最近请求 " +
                  new Date(row.last_seen_at * 1000).toLocaleString() +
                  " · HTTP " +
                  row.last_status
                : "每 3 秒自动检查"}
            </span>
            <Button
              size="sm"
              variant="outline"
              aria-disabled={checking}
              onClick={() => {
                if (!checking) setAttempt((v) => v + 1)
              }}
            >
              重新检查
            </Button>
          </div>
          {data && (
            <>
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
                请求统计从本次启动起累计，召回包含未命中请求。
              </p>
              <a
                className="console-link mt-4"
                href="#/system?section=diagnose"
                onClick={() => setOpen(false)}
              >
                打开只读召回诊断 <ArrowUpRight size={15} aria-hidden="true" />
              </a>
            </>
          )}
        </section>
      </DetailDrawer>
    </div>
  )
}
