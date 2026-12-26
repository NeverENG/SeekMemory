import { useCallback, useEffect, useRef, useState } from "react"
import { httpClient, consoleBaseUrl } from "./infrastructure/http-client"
import { exchangeTicket, gatewayReader } from "./infrastructure/gateway"
import { ConnectionForm } from "./features/connection/connection-form"
import {
  GatewayRecovery,
  type RecoveryReason,
} from "./features/connection/gateway-recovery"
import { GatewayStatus } from "./features/connection/gateway-activity"
import type { RuntimeStatus } from "./features/control/model"
import { ConsoleWorkspace } from "./features/shell/console-workspace"
import { Button } from "./ui"

export function StandaloneApp({ defaultUrl }: { defaultUrl: string }) {
  const [session, setSession] = useState<{
    client: ReturnType<typeof httpClient>
    initialStatus: RuntimeStatus
    controller: AbortController
    url: string
    activity?: ReturnType<typeof gatewayReader>
  } | null>(null)
  const [notice, setNotice] = useState("")
  const [opening, setOpening] = useState(() =>
    window.location.hash.startsWith("#launch=")
  )
  const [recovery, setRecovery] = useState<RecoveryReason | null>(() =>
    window.location.search === "?gateway=1" ? "refresh" : null
  )
  const [manualFrom, setManualFrom] = useState<RecoveryReason | null>(null)
  const started = useRef(false)
  const connect = useCallback(
    async (url: string, token: string, integrated = false) => {
      const controller = new AbortController()
      const onUnauthorized = () => {
        controller.abort()
        setSession(null)
        if (integrated) setRecovery("expired")
        else setNotice("管理员令牌无效或已更换，请重新连接。")
      }
      const client = httpClient(url, token, {
        integrated,
        signal: controller.signal,
        onUnauthorized,
      })
      try {
        const initialStatus = await client.status()
        setManualFrom(null)
        setNotice("")
        setSession({
          client,
          initialStatus,
          controller,
          url: consoleBaseUrl(url).href,
          ...(integrated
            ? {
                activity: gatewayReader(
                  token,
                  controller.signal,
                  onUnauthorized
                ),
              }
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
    // Keep only a non-secret entry hint across hash navigation and refresh.
    window.history.replaceState(
      null,
      "",
      window.location.pathname + "?gateway=1"
    )
    void exchangeTicket(ticket)
      .then((token) =>
        connect(new URL("/api/", window.location.origin).href, token, true)
      )
      .catch(() =>
        setRecovery((previous) =>
          previous === "expired" ? previous : "failed"
        )
      )
      .finally(() => setOpening(false))
  }, [opening, connect])
  const disconnect = () => {
    if (session?.activity) setRecovery("disconnected")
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
  if (!session && recovery)
    return (
      <GatewayRecovery
        reason={recovery}
        onManual={() => {
          window.history.replaceState(null, "", window.location.pathname)
          setNotice("")
          setManualFrom(recovery)
          setRecovery(null)
        }}
      />
    )
  if (!session)
    return (
      <ConnectionForm
        defaultUrl={manualFrom ? "" : defaultUrl}
        notice={notice}
        onConnect={connect}
        onReturn={
          manualFrom
            ? () => {
                window.history.replaceState(
                  null,
                  "",
                  window.location.pathname + "?gateway=1"
                )
                setNotice("")
                setRecovery(manualFrom)
                setManualFrom(null)
              }
            : undefined
        }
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
      <ConsoleWorkspace
        client={session.client}
        initialStatus={session.initialStatus}
      />
    </div>
  )
}
