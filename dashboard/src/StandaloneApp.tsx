import { useCallback, useEffect, useRef, useState } from "react"
import { httpClient, consoleBaseUrl } from "./infrastructure/http-client"
import { exchangeTicket, gatewayReader } from "./infrastructure/gateway"
import { ConnectionForm } from "./features/connection/connection-form"
import { GatewayStatus } from "./features/connection/gateway-activity"
import { ConsoleWorkspace } from "./features/shell/console-workspace"
import { Button } from "./ui"

export function StandaloneApp({ defaultUrl }: { defaultUrl: string }) {
  const [session, setSession] = useState<{
    client: ReturnType<typeof httpClient>
    controller: AbortController
    url: string
    activity?: ReturnType<typeof gatewayReader>
  } | null>(null)
  const [notice, setNotice] = useState("")
  const [opening, setOpening] = useState(() =>
    window.location.hash.startsWith("#launch=")
  )
  const started = useRef(false)
  const connect = useCallback(
    async (url: string, token: string, integrated = false) => {
      const controller = new AbortController()
      const client = httpClient(url, token, {
        signal: controller.signal,
        onUnauthorized: () => {
          controller.abort()
          setSession(null)
          setNotice("管理员令牌无效或已更换，请重新连接。")
        },
      })
      try {
        await client.status()
        setNotice("")
        setSession({
          client,
          controller,
          url: consoleBaseUrl(url).href,
          ...(integrated
            ? { activity: gatewayReader(token, controller.signal) }
            : {}),
        })
      } catch (error) {
        controller.abort()
        throw error
      }
    },
    []
  )
  useEffect(() => {
    if (!opening || started.current) return
    started.current = true
    const ticket = window.location.hash.slice("#launch=".length)
    window.history.replaceState(null, "", window.location.pathname)
    void exchangeTicket(ticket)
      .then((token) =>
        connect(new URL("/api/", window.location.origin).href, token, true)
      )
      .catch(() => setNotice("自动连接已失效，请从启动器重新打开管理界面。"))
      .finally(() => setOpening(false))
  }, [opening, connect])
  const disconnect = () => {
    session?.controller.abort()
    setSession(null)
    setNotice("")
  }
  if (opening)
    return (
      <p role="status" className="p-8">
        正在连接本机网关…
      </p>
    )
  if (!session)
    return (
      <ConnectionForm
        defaultUrl={defaultUrl}
        notice={notice}
        onConnect={connect}
      />
    )
  return (
    <div className="standalone-console flex min-h-dvh flex-col">
      <div className="sticky top-0 z-40 flex h-12 shrink-0 items-center justify-between gap-3 border-b bg-background px-5 text-sm text-muted-foreground">
        {session.activity ? (
          <GatewayStatus read={session.activity} />
        ) : (
          <span className="min-w-0 truncate" title={session.url}>
            已连接 · {session.url}
          </span>
        )}
        <Button variant="ghost" size="sm" onClick={disconnect}>
          断开连接
        </Button>
      </div>
      <ConsoleWorkspace client={session.client} />
    </div>
  )
}
