import { comparable, parsePayload, versionChoice } from "./version-choice.ts"
import { useCallback, useEffect, useMemo, useRef, useState } from "react"
import {
  updateSchema,
  selectAttribution,
  type ArtifactDetail,
  type ManagementClient,
  type UpdateCommand,
} from "./model.ts"

export function useEditor(
  client: ManagementClient,
  id: string | null,
  onSaved: () => Promise<void>
) {
  const [loaded, setLoaded] = useState<{
    detail: ArtifactDetail
    original: string
    request: number
  } | null>(null)
  const detail = loaded?.detail ?? null
  const [fromRevision, setFromRevision] = useState<number | null>(null)
  const [loadCount, setLoadCount] = useState(0)
  const [payload, setPayload] = useState("")
  const [scope, setScope] = useState<UpdateCommand["scope"]>("private")
  const [state, setState] = useState<UpdateCommand["state"]>("active")
  const [reason, setReason] = useState("")
  const [confirmed, setConfirmed] = useState(false)
  const [error, setError] = useState("")
  const [notice, setNotice] = useState("")
  const [saving, setSaving] = useState(false)
  const [reloading, setReloading] = useState(false)
  const acting = useRef(false)
  const gate = useRef({ generation: 0 })
  const parsed = useMemo(() => parsePayload(payload), [payload])
  const [advanced, setAdvanced] = useState(false)
  const original = detail?.artifact.payload
  const supportsBody =
    detail?.artifact.header.family === "memory" &&
    typeof original?.["text"] === "string"
  const text = parsed.value?.["text"]
  const payloadError =
    parsed.error ||
    (supportsBody && (typeof text !== "string" || !text.trim())
      ? "记忆正文（text）必须是非空文本。"
      : "")
  const canToggle = useMemo(
    () =>
      supportsBody &&
      typeof text === "string" &&
      comparable({ ...original, text: null }) ===
        comparable({ ...parsed.value, text: null }),
    [original, parsed.value, supportsBody, text]
  )
  const body = !advanced && canToggle && typeof text === "string" ? text : null
  const changePayload = edit(payload, setPayload)
  const canConfirm =
    !!detail &&
    !payloadError &&
    !!parsed.value &&
    !!reason.trim() &&
    reason.trim().length <= 300
  function edit<T>(current: T, set: (value: T) => void) {
    return (next: T) => {
      if (acting.current || current === next) return
      setConfirmed(false)
      set(next)
    }
  }
  const dirty =
    !!detail &&
    (payload !== loaded?.original ||
      scope !== detail.artifact.header.scope ||
      state !== detail.artifact.header.state ||
      reason !== "" ||
      confirmed)
  const read = useCallback(async () => {
    if (!id) return
    const request = ++gate.current.generation
    try {
      const data = await client.detail(id)
      if (gate.current.generation !== request) return
      setError("")
      setConfirmed(false)
      setReason("")
      setFromRevision(null)
      const original = JSON.stringify(data.artifact.payload, null, 2)
      setAdvanced(false)
      setLoaded({ detail: data, original, request })
      setPayload(original)
      setScope(data.artifact.header.scope)
      setState(data.artifact.header.state)
    } catch (failure) {
      if (gate.current.generation === request)
        setError(failure instanceof Error ? failure.message : "详情读取失败")
    }
  }, [client, id])
  useEffect(() => {
    const current = gate.current
    const initial = current.generation
    void Promise.resolve().then(() => {
      if (current.generation === initial) void read()
    })
    return () => {
      current.generation++
    }
  }, [read])
  const reload = async () => {
    if (acting.current) return
    acting.current = true
    setReloading(true)
    try {
      await read()
    } finally {
      acting.current = false
      setReloading(false)
    }
  }
  const loadVersion = (index: number) => {
    const version = detail?.versions[index]
    if (!detail || !version || acting.current) return
    const choice = versionChoice(
      detail.artifact.header.revision,
      payload
    )(version)
    if (choice.payload === undefined) return
    setAdvanced(true)
    setPayload(choice.payload)
    setFromRevision(choice.revision)
    setConfirmed(false)
    setNotice("")
    setLoadCount((count) => count + 1)
  }
  const save = async () => {
    if (
      acting.current ||
      !detail ||
      !id ||
      !confirmed ||
      !canConfirm ||
      !parsed.value
    )
      return
    acting.current = true
    setSaving(true)
    setError("")
    setNotice("")
    try {
      const command = updateSchema.parse({
        id,
        expectedRevision: detail.artifact.header.revision,
        payload: parsed.value,
        scope,
        state,
        reason,
        confirmed,
      })
      await client.update(command)
      // A committed revision must never be offered for resubmission if refresh fails.
      setLoaded(null)
      setConfirmed(false)
      setNotice("已保存为新修订，旧版本保留在历史中。")
      await Promise.all([
        read(),
        Promise.resolve()
          .then(onSaved)
          .catch(() => {
            setNotice("已保存为新修订，列表刷新失败，请稍后刷新。")
          }),
      ])
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : "保存失败")
    } finally {
      acting.current = false
      setSaving(false)
    }
  }
  return {
    detailRequest: loaded?.request,
    loadVersion,
    fromRevision,
    loadCount,
    attribution: detail ? selectAttribution(detail) : null,
    detail,
    payload,
    setPayload: changePayload,
    body,
    supportsBody,
    canToggle,
    toggleMode: () => {
      if (canToggle && !acting.current) setAdvanced(!advanced)
    },
    setBody: (next: string) => {
      if (body !== null && next !== body)
        changePayload(JSON.stringify({ ...parsed.value, text: next }, null, 2))
    },
    scope,
    setScope: edit(scope, setScope),
    state,
    setState: edit(state, setState),
    reason,
    setReason: edit(reason, setReason),
    confirmed,
    setConfirmed: (checked: boolean) => {
      if (!acting.current) setConfirmed(checked && canConfirm)
    },
    canConfirm,
    payloadError: detail ? payloadError : "",
    error,
    notice: dirty ? "" : notice,
    saving,
    save,
    reload,
    dirty,
    acting,
    reloading,
  }
}
