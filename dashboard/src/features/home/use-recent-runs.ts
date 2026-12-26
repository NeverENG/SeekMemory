import { useEffect, useRef, useState } from "react"
import type { ManagementClient } from "../control/model.ts"
import type { TraceSnapshot } from "../control/trace-model.ts"

type Feed = {
  owner: ManagementClient
  runs: TraceSnapshot["runs"] | null
  updated: Date | null
  error: string
}

export function useRecentRuns(client: ManagementClient, visible = true) {
  const snapshot = !!client.traceSource
  const [feed, setFeed] = useState<Feed | null>(null)
  const [paused, setPaused] = useState(false)
  const [attempt, setAttempt] = useState(0)
  const [retrying, setRetrying] = useState(false)
  const pending = useRef<{
    owner: ManagementClient
    done: Promise<void>
  } | null>(null)

  const stopped = !snapshot && (paused || !visible)
  useEffect(() => {
    if (stopped) return
    let disposed = false
    let timer: ReturnType<typeof setTimeout> | undefined
    async function read() {
      try {
        const data = await client.traces()
        if (!disposed)
          setFeed({
            owner: client,
            runs: data.runs.slice(0, 50),
            updated: new Date(),
            error: "",
          })
      } catch {
        if (!disposed)
          setFeed((previous) => ({
            owner: client,
            runs: previous?.owner === client ? previous.runs : null,
            updated: previous?.owner === client ? previous.updated : null,
            error: "暂时无法读取运行轨迹",
          }))
      } finally {
        if (!disposed) {
          setRetrying(false)
          if (!snapshot) timer = setTimeout(poll, 15000)
        }
      }
    }
    function poll() {
      if (disposed) return
      pending.current = { owner: client, done: read() }
    }
    // Wait for the superseded request without letting it update this view.
    const last = pending.current
    const ready = last?.owner === client ? last.done : Promise.resolve()
    void ready.then(poll)
    return () => {
      disposed = true
      clearTimeout(timer)
    }
  }, [client, snapshot, stopped, attempt])

  const current = feed?.owner === client ? feed : null
  return {
    runs: current?.runs ?? null,
    updated: current?.updated ?? null,
    error: current?.error ?? "",
    paused: !snapshot && paused,
    retrying: retrying && !stopped,
    setPaused,
    snapshot,
    retry: () => {
      setRetrying(true)
      setPaused(false)
      setAttempt((n) => n + 1)
    },
  }
}
