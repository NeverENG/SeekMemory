import { useRef, useState } from "react"
import {
  DiagnosticUnavailable,
  selectDisclosure,
  type Diagnostic,
  type ManagementClient,
} from "./model.ts"

const empty = { query: "", umo: "", speaker: "" }

export function useDiagnostics(client: ManagementClient) {
  const [fields, setFields] = useState(empty)
  const [attempt, setAttempt] = useState(0)
  const [result, setResult] = useState<Diagnostic | null>(null)
  const [error, setError] = useState<Error | null>(null)
  const [busy, setBusy] = useState(false)
  const active = useRef<symbol | null>(null)
  const { query, umo, speaker } = fields
  const valid = Boolean(query.trim() && umo.trim() && speaker.trim())

  function edit(change: Partial<typeof fields>) {
    // Invalidate the request even if the user later restores the original text.
    active.current = null
    setBusy(false)
    setResult(null)
    setError(null)
    setFields((previous) => ({ ...previous, ...change }))
  }

  const diagnose = async () => {
    if (!valid || active.current) return
    const request = Symbol()
    active.current = request
    setAttempt((value) => value + 1)
    setBusy(true)
    setError(null)
    setResult(null)
    try {
      const preview = await client.diagnose({
        query,
        umo,
        speaker,
      })
      if (active.current === request) setResult(preview)
    } catch (failure) {
      if (active.current === request)
        setError(failure instanceof Error ? failure : new Error("诊断失败"))
    } finally {
      if (active.current === request) {
        active.current = null
        setBusy(false)
      }
    }
  }
  return {
    disclosure: result ? selectDisclosure(result) : [],
    ...fields,
    setQuery: (query: string) => edit({ query }),
    setUmo: (umo: string) => edit({ umo }),
    setSpeaker: (speaker: string) => edit({ speaker }),
    clear: () => edit(empty),
    fillDsh: () => {
      if (!umo && !speaker)
        edit({ umo: "loopback:default", speaker: "loopback:default" })
    },
    valid,
    attempt,
    result,
    error: error?.message ?? "",
    retryable: error instanceof DiagnosticUnavailable,
    busy,
    diagnose,
  }
}
