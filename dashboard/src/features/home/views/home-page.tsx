import { useEffect, useState } from "react"
import { useRecentRuns } from "../use-recent-runs"
import { ArrowUpRight, Pause, Play } from "lucide-react"
import { Button } from "@/ui"
import avatar from "@/assets/ds-chibi-head.webp"
import type { ManagementClient, RuntimeStatus } from "@/features/control/model"
import { formatDate } from "@/features/shell/page-parts"
export function HomePage({
  client,
  status,
  loading,
}: {
  client: ManagementClient
  status: RuntimeStatus | null
  loading: boolean
}) {
  const available = !loading && status?.ready
  const persona = available ? status.persona : null
  let description = "选择一个初始人格，开始积累记忆。"
  let history = "第一次人格记录，会从这里开始。"
  if (loading) {
    description = "正在读取当前人格…"
    history = "正在读取人格版本…"
  } else if (!available) {
    description = status
      ? "记忆引擎尚未就绪，请稍后点击侧栏的刷新按钮。"
      : "暂时无法读取当前人格，请重试连接。"
    history = "暂时无法查看人格版本。"
  } else if (persona) {
    description = persona.text.trim() || persona.name || "当前人格暂无简介。"
    history = "当前人格暂无版本记录。"
  }
  const [hidden, setHidden] = useState(document.hidden)
  const feed = useRecentRuns(client, !hidden)
  useEffect(() => {
    if (feed.snapshot) return
    const change = () => setHidden(document.hidden)
    change()
    document.addEventListener("visibilitychange", change)
    return () => document.removeEventListener("visibilitychange", change)
  }, [feed.snapshot])

  let caption = "每 15 秒更新"
  if (feed.paused) caption = "已暂停更新"
  if (feed.snapshot) caption = "只读快照"
  if (feed.updated)
    caption += " · 读取于 " + feed.updated.toLocaleTimeString("zh-CN")
  const milestones = [...(persona?.revisions ?? [])]
    .sort((a, b) => b.revision - a.revision)
    .slice(0, 3)
  let retryLabel = feed.paused ? "继续并重试" : "重试"
  if (feed.retrying) retryLabel = "正在重试…"
  return (
    <div className="console-home">
      <section className="persona-stage">
        <img
          src={avatar}
          alt="蓝发 Q 版角色正面趴在桌边，下巴和两只圆手搭着桌沿"
          className="stage-avatar"
        />
        <div className="stage-copy">
          <h1>让记忆，慢慢成为自己。</h1>
          <p className="line-clamp-3" role="status">
            {description}
          </p>
          {available && (
            <a
              className="console-hero-action"
              href={persona ? "#/studio" : "#/store"}
            >
              {persona ? "打理当前人格" : "选择初始人格"}
              <ArrowUpRight size={16} />
            </a>
          )}
        </div>
        {status &&
          !client.traceSource &&
          status.ownerBindingAvailable &&
          !status.companion &&
          !status.config["owner_umo"] && (
            <a
              className="console-link mt-4 min-h-9"
              href="#/system?section=runtime"
            >
              首次接入 AstrBot · 检查配置并绑定主人 <ArrowUpRight size={16} />
            </a>
          )}
      </section>
      <div className="console-home-grid">
        <section className="console-panel event-terminal">
          <div className="console-panel-heading">
            <div>
              <h2>最近运行轨迹</h2>
              <p className="mt-1 text-xs text-muted-foreground">{caption}</p>
            </div>
            {!feed.snapshot && (
              <Button
                variant="ghost"
                size="icon"
                title={feed.paused ? "继续更新轨迹" : "暂停更新轨迹"}
                aria-label={feed.paused ? "继续更新轨迹" : "暂停更新轨迹"}
                onClick={() => feed.setPaused(!feed.paused)}
              >
                {feed.paused ? <Play size={16} /> : <Pause size={16} />}
              </Button>
            )}
          </div>
          <div className="terminal-rows">
            {feed.error && (
              <div
                role="alert"
                className="flex flex-wrap items-center justify-between gap-2 text-sm text-muted-foreground"
              >
                <span>
                  {feed.error}
                  {feed.updated && "，保留上次读取的结果"}
                </span>
                <Button
                  variant="outline"
                  size="sm"
                  disabled={feed.retrying}
                  onClick={feed.retry}
                >
                  {retryLabel}
                </Button>
              </div>
            )}
            {!feed.error && !feed.runs && !feed.paused && (
              <p role="status" className="console-empty">
                正在读取…
              </p>
            )}
            {feed.runs?.length === 0 && (
              <div className="py-8 text-center text-sm leading-6 text-muted-foreground">
                <p>暂无可显示的运行轨迹</p>
                {client.traceSource === "gateway" && (
                  <p className="mt-2">
                    查看 DSH 最近请求和抽取进度，请打开顶部的网关状态。
                  </p>
                )}
                {client.traceSource === "snapshot" && (
                  <p className="mt-2">
                    这里只展示服务加载的历史记录。更换轨迹文件后，请重启独立服务。
                  </p>
                )}
              </div>
            )}
            {feed.runs?.map((run) => (
              <a
                className="terminal-row"
                key={run.id}
                href={`#/system?section=traces&node=${encodeURIComponent(run.id)}`}
              >
                <span className="terminal-dot" />
                <div>
                  <span className="text-xs text-muted-foreground">
                    {formatDate(run.started_at)}
                  </span>
                  <p>
                    {run.delivered
                      ? "一条回复已送达"
                      : `运行${run.status === "error" ? "发生错误" : "已记录"}`}
                  </p>
                  <span className="text-xs text-muted-foreground">
                    {run.event_count} 个步骤
                  </span>
                </div>
                <ArrowUpRight size={14} />
              </a>
            ))}
          </div>
          <a href="#/system?section=traces" className="terminal-footer">
            查看完整运行轨迹 <ArrowUpRight size={14} />
          </a>
        </section>
        <section className="console-panel home-history">
          <div className="console-panel-heading">
            <div>
              <h2>成长的足迹</h2>
            </div>
            <a className="console-link" href="#/persona">
              全部版本 <ArrowUpRight size={14} />
            </a>
          </div>
          <div className="milestone-grid">
            {milestones.map((item) => (
              <a
                href={`#/persona?revision=${item.revision}`}
                key={item.revision}
                className="milestone"
              >
                <span className="text-xs text-muted-foreground">
                  {formatDate(item.at)} · 第 {item.revision} 版
                </span>
                <p className="line-clamp-2">{item.text}</p>
                <span className="text-xs text-muted-foreground">
                  {item.sourceIds.length} 条来源记录
                </span>
              </a>
            ))}
            {!milestones.length && (
              <p className="p-6 text-sm text-muted-foreground">{history}</p>
            )}
          </div>
        </section>
      </div>
    </div>
  )
}
