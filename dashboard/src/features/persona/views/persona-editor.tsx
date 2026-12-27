import { useCallback, useId, useRef, useState } from "react"
import { Button, DetailDrawer, Input } from "@/ui"
import type { ManagementClient } from "@/features/control/model"
import { useDraftGuard } from "@/features/shell/draft-guard"
import { useResource } from "@/features/shell/use-resource"
import { ResourceState } from "@/features/shell/page-parts"
import {
  editedPayload,
  fieldErrors,
  settingsFromDetail,
  editSettingsSchema,
  type FieldErrors,
  type PersonaSettings,
} from "../settings"
import { PersonaFields } from "./persona-fields"

export function PersonaEditor({
  client,
  id,
  blocked,
  onClose,
  onSaved,
}: {
  client: ManagementClient
  id: string
  blocked: boolean
  onClose: () => void
  onSaved: () => Promise<void>
}) {
  const reasonId = useId()
  const [changes, setChanges] = useState<PersonaSettings | null>(null)
  const [errors, setErrors] = useState<FieldErrors>({})
  const [reason, setReason] = useState("")
  const [error, setError] = useState("")
  const [busy, setBusy] = useState(false)
  const [reviewRequired, setReviewRequired] = useState(false)
  const acting = useRef(false)
  const read = useCallback(async () => {
    const detail = await client.detail(id)
    return { detail, settings: settingsFromDetail(detail) }
  }, [client, id])
  const vm = useResource(read)
  type LoadedPersona = Awaited<ReturnType<typeof read>>
  const [replacement, setReplacement] = useState<LoadedPersona | null>(null)
  const current = replacement ?? vm.data
  const draft = changes ?? current?.settings
  const [styleName, setStyleName] = useState("")
  const [reloading, setReloading] = useState(false)
  const dirty = Boolean(
    reason ||
    styleName ||
    (changes && JSON.stringify(changes) !== JSON.stringify(current?.settings))
  )
  const reload = async () => {
    if (acting.current) return
    acting.current = true
    setReloading(true)
    try {
      const fresh = await read()
      setReplacement(fresh)
      setChanges(null)
      setReason("")
      setStyleName("")
      setErrors({})
      setError("")
      setReviewRequired(false)
    } catch {
      setError("重新加载失败，草稿已保留。请检查连接后重试。")
    } finally {
      acting.current = false
      setReloading(false)
    }
  }
  const { prompt, requestClose, requestReload } = useDraftGuard({
    dirty,
    busy,
    acting,
    reloading,
    onClose,
    onReload: reload,
    subject: "当前草稿和修改原因",
  })
  const save = async () => {
    if (
      !draft ||
      !current ||
      acting.current ||
      blocked ||
      reviewRequired ||
      prompt ||
      styleName.trim()
    )
      return
    const result = editSettingsSchema(current.detail).safeParse(draft)
    setErrors(result.success ? {} : fieldErrors(result.error))
    if (!result.success || !reason.trim()) return
    acting.current = true
    setBusy(true)
    setError("")
    try {
      const { header } = current.detail.artifact
      await client.update({
        id,
        expectedRevision: header.revision,
        payload: editedPayload(current.detail, result.data),
        scope: header.scope,
        state: header.state,
        reason,
        confirmed: true,
      })
      await onSaved()
      onClose()
    } catch (e) {
      setError(
        e instanceof Error
          ? e.message
          : "保存失败，草稿已保留，请检查输入或连接后重试"
      )
      try {
        const latest = await client.detail(id)
        setReviewRequired(
          latest.artifact.header.revision !==
            current.detail.artifact.header.revision
        )
      } catch {
        // Keep the draft editable; the next write still carries its original CAS revision.
      }
    } finally {
      acting.current = false
      setBusy(false)
    }
  }
  return (
    <DetailDrawer
      open
      onOpenChange={(open) => {
        if (!open) requestClose()
      }}
      title="编辑当前人格"
      description="修改当前人格设定并保留历史"
    >
      {prompt}
      <form
        hidden={!!prompt}
        className="space-y-5 p-6"
        onSubmit={(e) => {
          e.preventDefault()
          void save()
        }}
      >
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-xl font-semibold">编辑当前人格</h2>
          {dirty && (
            <span role="status" className="text-xs text-muted-foreground">
              有未保存的修改
            </span>
          )}
        </div>
        <ResourceState
          loading={vm.loading}
          error={vm.error}
          onRetry={vm.reload}
        />
        {!vm.loading && draft && (
          <PersonaFields
            key={current?.detail.artifact.header.revision}
            pendingStyle={{ name: styleName, change: setStyleName }}
            value={draft}
            onChange={setChanges}
            errors={errors}
            disabled={busy || reviewRequired}
          />
        )}
        <label htmlFor={reasonId} className="block space-y-2">
          <span>修改原因</span>
          <Input
            id={reasonId}
            value={reason}
            maxLength={300}
            disabled={busy}
            onChange={(e) => setReason(e.target.value)}
          />
        </label>
        <p className="text-sm text-muted-foreground">
          保存会修改当前人格，并在同一人格上新增版本。历史与来源记录保留。
        </p>
        {error && (
          <p role="alert" className="text-sm text-destructive">
            {error}
          </p>
        )}
        {reviewRequired && (
          <Button
            type="button"
            variant="outline"
            onClick={(event) => {
              requestReload(event.currentTarget)
            }}
          >
            重新加载当前人格并核对（替换草稿）
          </Button>
        )}
        <div className="flex flex-wrap gap-2">
          <Button
            type="submit"
            disabled={
              busy ||
              blocked ||
              reviewRequired ||
              vm.loading ||
              !draft ||
              !!styleName.trim() ||
              !reason.trim()
            }
          >
            {busy ? "保存中…" : "保存当前人格的新版本"}
          </Button>
          <Button
            type="button"
            variant="ghost"
            disabled={busy}
            onClick={requestClose}
          >
            取消
          </Button>
        </div>
      </form>
    </DetailDrawer>
  )
}
