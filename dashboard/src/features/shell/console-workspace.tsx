import { deferredPage } from "./deferred-page"
import { ResourceState } from "./page-parts"
import { useCallback, useLayoutEffect, useRef, useState } from "react"
import { Button } from "@/ui"
import type { ManagementClient, RuntimeStatus } from "@/features/control/model"
import { ArtifactEditor } from "@/features/control/views/artifact-editor"
import { HomePage } from "@/features/home/views/home-page"
import { RouteGuard, useRoute, type Guard } from "./routing"
import { useResource } from "./use-resource"
import { Sidebar } from "./sidebar"
import "./console.css"
import "./console-effects.css"

const ControlWorkspace = deferredPage(() =>
  import("@/features/control/views/control-workspace").then(
    (module) => module.ControlWorkspace
  )
)
const PersonaPage = deferredPage(() =>
  import("@/features/persona/views/persona-page").then(
    (module) => module.PersonaPage
  )
)
const StorePage = deferredPage(() =>
  import("@/features/persona-store/views/store-page").then(
    (module) => module.StorePage
  )
)
const DreamPage = deferredPage(() =>
  import("@/features/dream/views/dream-page").then((module) => module.DreamPage)
)
const ImpressionsPage = deferredPage(() =>
  import("@/features/impressions/views/impressions-page").then(
    (module) => module.ImpressionsPage
  )
)
const MemoryMap = deferredPage(() =>
  import("@/features/memory-graph/views/memory-map").then(
    (module) => module.MemoryMap
  )
)

export function ConsoleWorkspace({
  client,
  initialStatus,
}: {
  client: ManagementClient
  initialStatus?: RuntimeStatus
}) {
  const guard = useRef<Guard | null>(null)
  const register = useCallback((block: Guard) => {
    guard.current = block
    return () => {
      if (guard.current === block) guard.current = null
    }
  }, [])
  const route = useRoute(guard)
  const [collapsed, setCollapsed] = useState(false)
  const readDetail = useCallback((id: string) => client.detail(id), [client])
  const read = useCallback(() => client.status(), [client])
  const status = useResource(read, initialStatus)
  const [selection, select] = useState<{
    id: string
    route: typeof route
  } | null>(null)
  const editor = selection?.route === route ? selection.id : null
  const [generation, setGeneration] = useState(0)
  const [refreshState, setRefreshState] = useState<{
    route: typeof route
    client: ManagementClient
    failed: boolean
  } | null>(null)
  const refreshing =
    refreshState?.route === route &&
    refreshState.client === client &&
    !refreshState.failed
  const refreshFailed =
    refreshState?.route === route &&
    refreshState.client === client &&
    refreshState.failed
  const manual = useRef<symbol | null>(null)
  const interrupt = useCallback(() => {
    if (manual.current) {
      manual.current = null
      setRefreshState(null)
    }
  }, [])
  useLayoutEffect(() => {
    return () => {
      manual.current = null
    }
  }, [route, client])
  const setEditor = (id: string | null) => {
    interrupt()
    select(id === null ? null : { id, route })
  }
  const refresh = async () => {
    if (manual.current || guard.current || editor || status.loading) return
    const request = Symbol()
    manual.current = request
    setRefreshState({ route, client, failed: false })
    const valid = () => manual.current === request && !guard.current
    try {
      if ((await status.refreshIf(valid)) && valid())
        setGeneration((v) => v + 1)
    } catch {
      if (valid()) {
        manual.current = null
        setRefreshState({ route, client, failed: true })
      }
    } finally {
      if (manual.current === request) interrupt()
    }
  }
  const afterSave = async () => {
    interrupt()
    await status.reload()
    setGeneration((v) => v + 1)
  }
  const consoleClient = client.console
  let content
  switch (route.page) {
    case "home":
      content = (
        <HomePage
          client={client}
          status={status.data}
          loading={status.loading}
        />
      )
      break
    case "persona":
    case "studio":
      if (status.loading || status.error) {
        content = (
          <ResourceState
            loading={status.loading}
            error={status.error}
            onRetry={status.reload}
          />
        )
        break
      }
      content = (
        <PersonaPage
          client={client}
          status={status.data}
          revision={route.revision}
          onInspect={setEditor}
          studio={route.page === "studio"}
          onSaved={status.reload}
        />
      )
      break
    case "memory":
      content = consoleClient && (
        <MemoryMap
          client={consoleClient}
          readDetail={readDetail}
          initialNode={route.node}
          onInspect={setEditor}
        />
      )
      break
    case "impressions":
      content = consoleClient && (
        <ImpressionsPage client={consoleClient} onInspect={setEditor} />
      )
      break
    case "dream":
      content = consoleClient && (
        <DreamPage client={consoleClient} status={status.data} />
      )
      break
    case "store":
      content = consoleClient && (
        <StorePage
          client={consoleClient}
          status={status.data}
          readPersona={(id) => client.detail(id)}
          onSaved={status.reload}
        />
      )
      break
    case "traces":
    case "system":
      content = (
        <ControlWorkspace
          client={client}
          initialSection={route.section}
          initialRun={route.node}
        />
      )
      break
  }
  return (
    <RouteGuard.Provider value={register}>
      <div
        className={`console-workspace ${collapsed ? "sidebar-collapsed" : ""}`}
      >
        <Sidebar
          page={route.page}
          section={route.section}
          collapsed={collapsed}
          onToggle={() => setCollapsed(!collapsed)}
          ready={!!status.data?.ready}
          loading={status.loading || refreshing}
          onRefresh={() => {
            void refresh()
          }}
        />
        <div className="console-content">
          {refreshFailed && !status.error && (
            <div role="alert" className="console-status-error">
              刷新失败，已保留当前页面。
              <Button
                size="sm"
                variant="outline"
                onClick={() => void refresh()}
              >
                重试刷新
              </Button>
            </div>
          )}
          {status.error && (
            <div role="alert" className="console-status-error">
              {status.error}
              <Button
                size="sm"
                variant="outline"
                onClick={() => {
                  void status.reload()
                }}
              >
                重试连接
              </Button>
            </div>
          )}
          <main
            onClickCapture={interrupt}
            onChangeCapture={interrupt}
            key={`${route.page}-${route.section ?? ""}-${route.node}-${route.revision}-${generation}`}
          >
            {content || (
              <div className="console-empty">
                当前宿主尚未提供此控制台接口，请更新插件。
              </div>
            )}
          </main>
        </div>
        <ArtifactEditor
          key={editor}
          client={client}
          id={editor}
          close={() => setEditor(null)}
          onSaved={afterSave}
        />
      </div>
    </RouteGuard.Provider>
  )
}
