import { useEffect, useRef } from "react"
import { VersionList } from "./version-list"
import {
  scopeLabels,
  scopeDescriptions,
} from "@/features/memory/views/presentation"
import { useDraftGuard } from "@/features/shell/draft-guard"
import {
  Button,
  DetailDrawer,
  Input,
  JsonView,
  Select,
  Tabs,
  Textarea,
} from "@/ui"
import type { ManagementClient } from "../model"
import { useEditor } from "../use-editor"

const stateLabels = { active: "有效", forgotten: "已遗忘", merged: "已合并" }

const subjectLabels: Record<string, string> = {
  owner: "主人",
  speaker: "说话人",
  self: "机器人自身",
  world: "外部事实",
  relation: "关系",
  third_party: "第三方",
}

export function ArtifactEditor({
  client,
  id,
  close,
  onSaved,
}: {
  client: ManagementClient
  id: string | null
  close: () => void
  onSaved: () => Promise<void>
}) {
  const vm = useEditor(client, id, onSaved)
  const { prompt, requestClose, requestReload } = useDraftGuard({
    dirty: vm.dirty,
    busy: vm.saving,
    acting: vm.acting,
    reloading: vm.reloading,
    onClose: close,
    onReload: vm.reload,
    subject: "修订草稿",
  })
  const payloadField = useRef<HTMLTextAreaElement>(null)
  useEffect(() => {
    if (vm.loadCount) payloadField.current?.focus()
  }, [vm.loadCount])
  const header = vm.detail?.artifact.header
  const plain = vm.body !== null
  const busy = vm.saving || vm.reloading
  return (
    <DetailDrawer
      open={id !== null}
      onOpenChange={(open) => {
        if (!open) requestClose()
      }}
      title="编辑与审计"
      description="修订内容、范围与状态；查看版本、来源和账本"
    >
      {prompt}
      <div hidden={!!prompt} className="space-y-4 p-6">
        <div className="flex items-center justify-between">
          <h2 className="text-xl font-semibold">编辑与审计</h2>
          <Button
            variant="ghost"
            disabled={busy}
            onClick={(event) => {
              if (vm.dirty) requestReload(event.currentTarget)
              else void vm.reload()
            }}
          >
            重新加载
          </Button>
        </div>
        {vm.dirty && (
          <p className="text-sm text-muted-foreground">修订草稿尚未保存</p>
        )}
        <p className="font-mono text-xs wrap-anywhere text-muted-foreground">
          {id}
        </p>
        {vm.attribution && (
          <section className="space-y-3 rounded-xl border bg-secondary/40 p-4">
            <h3 className="font-semibold">主体与时间</h3>
            <dl className="grid grid-cols-2 gap-4 text-xs">
              {[
                ["记忆主体 ID", vm.attribution.subjectId],
                ["说话人标记", vm.attribution.saidBy],
                [
                  "主体类型",
                  subjectLabels[vm.attribution.subjectKind ?? ""] ??
                    vm.attribution.subjectKind,
                ],
                ["事件 / 创建时间", vm.attribution.created],
                ["有效期开始", vm.attribution.validFrom],
                ["有效期结束", vm.attribution.validTo],
              ].map(([label, value]) => (
                <div key={label} className="min-w-0 space-y-1">
                  <dt className="text-muted-foreground">{label}</dt>
                  <dd className="wrap-anywhere">{value || "未记录"}</dd>
                </div>
              ))}
            </dl>
            <p className="text-xs leading-5 text-muted-foreground">
              说话人不一定是记忆主体。新版抽取优先记录事件时间，旧记忆可能仅有创建时间；此处保留原始时间，不补推缺失信息。
              修改内容不会自动重算主体 ID 或时间。
            </p>
          </section>
        )}
        {vm.error && (
          <p
            role="alert"
            className="rounded-lg border border-destructive/40 p-3 text-sm text-destructive"
          >
            {vm.error}
          </p>
        )}
        {vm.notice && (
          <p role="status" className="text-sm text-primary">
            {vm.notice}
          </p>
        )}
        {!vm.detail && !vm.error && <p role="status">正在加载详情…</p>}
      </div>
      {vm.detail && (
        <fieldset hidden={!!prompt} disabled={busy} className="min-w-0">
          <Tabs
            key={vm.loadCount}
            defaultValue="edit"
            items={[
              {
                value: "edit",
                label: "修订",
                content: (
                  <div className="space-y-5 p-6">
                    <p className="text-sm text-muted-foreground">
                      {vm.detail.artifact.header.family} · 当前 v
                      {vm.detail.artifact.header.revision}
                      。保存会新增版本，不覆盖历史。
                    </p>
                    {vm.fromRevision !== null && (
                      <p role="status" className="text-sm text-primary">
                        已载入 v{vm.fromRevision}{" "}
                        的内容，尚未保存。请核对可见范围与状态。
                      </p>
                    )}
                    <div className="space-y-2">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <label
                          htmlFor="artifact-payload"
                          className="text-sm font-medium"
                        >
                          {plain ? "记忆正文" : "记忆内容（JSON）"}
                        </label>
                        {vm.supportsBody && (
                          <Button
                            type="button"
                            variant="outline"
                            disabled={!vm.canToggle}
                            onClick={vm.toggleMode}
                          >
                            {plain ? "高级 JSON" : "返回正文"}
                          </Button>
                        )}
                      </div>
                      {vm.supportsBody && !vm.canToggle && !vm.payloadError && (
                        <p
                          role="status"
                          className="text-xs leading-5 text-muted-foreground"
                        >
                          其他字段也有改动，请在高级模式核对并保存，或还原这些字段后返回正文。
                        </p>
                      )}
                      <Textarea
                        ref={payloadField}
                        id="artifact-payload"
                        aria-label={plain ? "记忆正文" : "记忆内容 JSON"}
                        aria-invalid={!!vm.payloadError}
                        aria-describedby={
                          vm.payloadError ? "artifact-payload-error" : undefined
                        }
                        className={
                          plain ? "text-sm leading-6" : "font-mono text-xs"
                        }
                        rows={plain ? 5 : 12}
                        value={vm.body ?? vm.payload}
                        onChange={(event) =>
                          (plain ? vm.setBody : vm.setPayload)(
                            event.target.value
                          )
                        }
                      />
                    </div>
                    {vm.payloadError && (
                      <p
                        role="status"
                        id="artifact-payload-error"
                        className="text-sm text-destructive"
                      >
                        {vm.payloadError}
                      </p>
                    )}
                    <div className="flex flex-wrap gap-3">
                      <Select
                        label="可见范围"
                        value={vm.scope}
                        onValueChange={vm.setScope}
                        options={[
                          { value: "private", label: "私有 private" },
                          { value: "shared", label: "共享 shared" },
                          { value: "shadow", label: "影子 shadow" },
                        ]}
                      />
                      <Select
                        label="记忆状态"
                        value={vm.state}
                        onValueChange={vm.setState}
                        options={
                          vm.detail.artifact.header.state === "merged"
                            ? [{ value: "merged", label: "已合并（保留）" }]
                            : [
                                { value: "active", label: "有效 / 恢复" },
                                { value: "forgotten", label: "遗忘" },
                              ]
                        }
                      />
                    </div>
                    <label
                      htmlFor="artifact-reason"
                      className="block space-y-2 text-sm"
                    >
                      <span>修改原因</span>
                      <Input
                        id="artifact-reason"
                        value={vm.reason}
                        maxLength={300}
                        onChange={(event) => vm.setReason(event.target.value)}
                        placeholder="说明内容修订、遗忘或恢复的原因"
                      />
                    </label>
                    {header && (
                      <div
                        id="artifact-review"
                        role="status"
                        className={
                          vm.scope === "shared"
                            ? "space-y-2 rounded-xl border border-primary/40 bg-primary/5 p-3 text-sm"
                            : "space-y-2 rounded-xl border bg-muted/30 p-3 text-sm"
                        }
                      >
                        <div className="flex flex-wrap gap-x-5 gap-y-1 font-medium">
                          <span>
                            范围 {scopeLabels[header.scope]}
                            {vm.scope !== header.scope &&
                              " → " + scopeLabels[vm.scope]}
                          </span>
                          <span>
                            状态 {stateLabels[header.state]}
                            {vm.state !== header.state &&
                              " → " + stateLabels[vm.state]}
                          </span>
                        </div>
                        <p className="text-xs leading-5">
                          {scopeDescriptions[vm.scope]}
                        </p>
                      </div>
                    )}
                    <label className="flex items-start gap-2 text-sm">
                      <input
                        type="checkbox"
                        checked={vm.confirmed}
                        disabled={!vm.canConfirm}
                        aria-describedby="artifact-review"
                        onChange={(event) =>
                          vm.setConfirmed(event.target.checked)
                        }
                      />
                      <span>确认本次内容、状态与可见范围的修改</span>
                    </label>
                    <Button
                      disabled={busy || !vm.confirmed || !vm.canConfirm}
                      onClick={() => {
                        void vm.save()
                      }}
                    >
                      {vm.saving ? "保存中…" : "保存新修订"}
                    </Button>
                  </div>
                ),
              },
              {
                value: "history",
                label: "版本与来源",
                content: (
                  <div className="space-y-4 p-6">
                    <VersionList
                      key={vm.detailRequest}
                      detail={vm.detail}
                      draft={vm.payload}
                      onLoad={vm.loadVersion}
                    />
                    <h3 className="font-semibold">不可变来源证据</h3>
                    <JsonView value={vm.detail.sources} />
                    <h3 className="font-semibold">当前头部与 lineage</h3>
                    <JsonView value={vm.detail.artifact.header} />
                  </div>
                ),
              },
              {
                value: "ledger",
                label: "变更账本",
                content: (
                  <div className="space-y-4 p-6">
                    <p className="text-sm text-muted-foreground">
                      账本只显示实际写入的记录；历史版本存在不代表每次旧写入都记录过账本。
                    </p>
                    <JsonView value={vm.detail.ledger} />
                  </div>
                ),
              },
            ]}
          />
        </fieldset>
      )}
    </DetailDrawer>
  )
}
