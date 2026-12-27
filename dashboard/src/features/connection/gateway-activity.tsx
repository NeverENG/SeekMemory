import { useEffect, useRef, useState } from "react"
import { GatewayCommand } from "./gateway-command"
import { Activity, ArrowUpRight, ChevronDown } from "lucide-react"
import { Button, DetailDrawer } from "@/ui"
import {
  gatewayGuidance,
  observeActivity,
  type ActivityWindow,
  type GatewayActivity,
} from "./model"

function pendingCount(value: number | null) {
  return value === null ? "未知" : `${value} 条`
}

export function GatewayStatus({
  read,
}: {
  read: () => Promise<GatewayActivity>
}) {
  const [data, setData] = useState<GatewayActivity | null>(null)
  const recovery = useRef<HTMLDetailsElement>(null)
  const retry = useRef<HTMLButtonElement>(null)
  const [error, setError] = useState(false)
  const [open, setOpen] = useState(false)
  const [observation, setObservation] = useState<ActivityWindow | null>(null)
  const changeOpen = (next: boolean) => {
    setObservation(null)
    setOpen(next)
  }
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
          if (open)
            setObservation((previous) => observeActivity(previous, next))
          if (open && recovery.current?.contains(document.activeElement))
            retry.current?.focus()
          setData(next)
          setError(false)
        }
      } catch {
        if (active) {
          setObservation(null)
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
        onClick={() => changeOpen(!open)}
      >
        <Activity className={problem ? "text-destructive" : "text-primary"} />
        {label}
        <ChevronDown />
      </Button>
      <DetailDrawer
        open={open}
        onOpenChange={changeOpen}
        title="网关连接详情"
        description="本机网关队列和 DSH 活动"
      >
        <section className="p-6">
          <h2 className="text-xl font-semibold">本机网关 · DeepSeek Harness</h2>
          {data && (
            <p className="mt-1 text-xs leading-5 wrap-anywhere text-muted-foreground">
              运行中网关版本 · {data.appVersion ?? "未知"}
            </p>
          )}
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
            {observation &&
              (observation.newErrors > 0 ||
                (observation.newHostErrors ?? 0) > 0) && (
                <div className="mt-3 space-y-1 border-t pt-3 text-sm leading-6 tabular-nums">
                  <p className="font-semibold text-destructive">
                    本轮检测到异常
                  </p>
                  <p>DSH HTTP 失败 {observation.newErrors} 次</p>
                  <p>
                    宿主上报错误{" "}
                    {observation.newHostErrors === null
                      ? "次数未知"
                      : observation.newHostErrors + " 次"}
                  </p>
                  <p className="text-xs leading-5 text-muted-foreground">
                    后续请求成功也会保留本轮记录。请核对宿主日志，再重新计数验证。
                  </p>
                </div>
              )}
            {!problem && data && (
              <div className="mt-3 space-y-1 border-t pt-3 text-sm font-medium wrap-anywhere tabular-nums">
                {observation ? (
                  <>
                    <p>本轮新增捕获请求 {observation.newCaptures} 次</p>
                    <p>本轮 DSH 召回请求成功 {observation.newRecalls} 次</p>
                    <p>本轮 DSH 抽取提交 {observation.newCommits} 次</p>
                    <p>
                      全网关待抽取 {pendingCount(observation.pendingStart)} →{" "}
                      {pendingCount(data.pending)}
                    </p>
                  </>
                ) : (
                  "正在准备本轮计数…"
                )}
              </div>
            )}
          </div>
          {data && !data.ledgerInvalid && (
            <div className="mb-4 flex flex-wrap items-center gap-3">
              <p className="min-w-32 flex-1 text-xs leading-5 text-muted-foreground">
                召回请求包含未命中和重试，不能证明记忆已注入回复。只读诊断不计入。
              </p>
              <Button
                variant="outline"
                size="sm"
                aria-disabled={checking || !observation}
                onClick={() => {
                  if (checking || !observation) return
                  setObservation(null)
                  setAttempt((v) => v + 1)
                }}
              >
                重新计数
              </Button>
            </div>
          )}
          {error && (
            <details
              ref={recovery}
              className="mb-4 rounded-xl border p-4 text-sm"
            >
              <summary className="cursor-pointer font-medium">
                多次失败后如何重新打开
              </summary>
              <p className="mt-3 leading-6">
                在启动菜单选择
                7，或运行下方命令。新页面不会带入未保存的内容，请先保留需要的输入。此操作不修改
                DSH 配置。
              </p>
              <GatewayCommand mode="panel" />
            </details>
          )}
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
                  先退出 DeepSeek
                  Harness。启动器会备份并修改所选配置，链接此目录中的适配器。
                </p>
                <GatewayCommand mode={data.dshSetup} />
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
              ref={retry}
              aria-disabled={checking}
              onClick={() => {
                if (!checking) setAttempt((v) => v + 1)
              }}
            >
              重新检查
            </Button>
            {data && (
              <a
                className="console-link text-sm"
                href="#/system?section=diagnose"
                onClick={() => changeOpen(false)}
              >
                打开只读召回诊断 <ArrowUpRight size={15} aria-hidden="true" />
              </a>
            )}
          </div>
          {data && (
            <>
              {!data.ledgerInvalid && (
                <details className="mb-4 rounded-xl border p-4 text-sm">
                  <summary className="cursor-pointer font-medium">
                    宿主抽取设置与计数说明
                  </summary>
                  <div className="mt-3 space-y-2 leading-6 wrap-anywhere text-muted-foreground">
                    <p>
                      DSH 适配器默认关闭自动抽取。请在宿主中核对{" "}
                      <code>extractEnabled</code>、<code>llmProvider</code> 和{" "}
                      <code>llmModel</code>。启用后模型调用可能收费。
                    </p>
                    <p>
                      启用后，空闲时约每分钟检查一次，失败后会延长间隔。刷新面板不会触发抽取。
                    </p>
                    <p>
                      仅统计 DSH
                      成功提交的抽取请求。一次提交可能写入零条记忆。待抽取条数对比本轮开始和当前的全网关快照，也会受其他宿主影响。
                    </p>
                  </div>
                </details>
              )}
              <dl className="grid grid-cols-2 gap-3 sm:grid-cols-4">
                {Object.entries({
                  待抽取: data.pending,
                  网关队列: data.depth + " / " + data.max,
                  请求: row?.requests,
                  "HTTP 失败": row?.errors,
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
              {row && (
                <p className="mt-4 text-xs leading-5 text-muted-foreground">
                  {row.host_errors === undefined
                    ? "宿主上报错误次数未知。"
                    : `宿主上报错误 ${row.host_errors} 次，与 HTTP 失败分开统计。`}
                </p>
              )}
              <p className="mt-2 text-xs leading-5 text-muted-foreground">
                表中请求从网关启动起累计。打开详情、重新计数或恢复连接后，从首次读取开始新一轮统计。捕获可能包含助手回复和重试，不能据此确认某条消息已写入记忆。
              </p>
            </>
          )}
        </section>
      </DetailDrawer>
    </div>
  )
}
