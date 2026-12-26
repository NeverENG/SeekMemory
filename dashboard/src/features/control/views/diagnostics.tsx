import { useRef, useState } from "react"
import { Badge, Button, Input, JsonView, Textarea } from "@/ui"
import {
  lookupCandidate,
  type Diagnostic,
  type ManagementClient,
} from "../model"
import { useDiagnostics } from "../use-diagnostics"

const disclosureLabels: Record<string, string> = {
  full: "全文",
  paraphrase: "改述",
  hint: "提示",
  silence: "静默",
}

function disclosureLabel(level: string) {
  return Object.hasOwn(disclosureLabels, level)
    ? disclosureLabels[level]
    : "未知级别"
}

const candidateLabels = {
  eligible: "通过候选检查",
  excluded: "本次排除",
  unlisted: "本次候选池未列出",
  conflict: "候选记录冲突，请核对原始数据",
}

function CandidateCheck({ result }: { result: Diagnostic }) {
  const [id, setId] = useState("")
  const [match, setMatch] = useState<ReturnType<typeof lookupCandidate>>(null)
  return (
    <section className="surface-panel min-w-0 space-y-3 p-4 sm:p-5">
      <h2 className="text-lg font-semibold">按记忆 ID 核对</h2>
      <p className="text-sm text-muted-foreground">
        通过候选检查 {result.visible.length} 条 · 本次排除{" "}
        {result.excluded.length} 条
      </p>
      <form
        className="flex flex-wrap items-center gap-2"
        autoComplete="off"
        onSubmit={(event) => {
          event.preventDefault()
          setMatch(lookupCandidate(result, id))
        }}
      >
        <Input
          type="search"
          aria-label="完整记忆 ID"
          placeholder="输入完整记忆 ID"
          autoCapitalize="none"
          spellCheck={false}
          className="min-w-0 grow basis-48"
          value={id}
          onChange={(event) => {
            setId(event.target.value)
            setMatch(null)
          }}
        />
        <Button type="submit" variant="outline" disabled={!id.trim()}>
          在本次结果中查找
        </Button>
      </form>
      <div role="status">
        {match && (
          <div className="space-y-1 rounded-lg bg-muted/40 p-3 text-sm leading-6">
            <p>候选资格 · {candidateLabels[match.candidate]}</p>
            <p>
              披露判定 ·{" "}
              {match.level === null
                ? "无逐条记录"
                : disclosureLabel(match.level)}
            </p>
            {match.candidate === "unlisted" && (
              <p>请核对 ID 和大小写。仅凭本次结果无法判断记忆是否存在。</p>
            )}
          </div>
        )}
      </div>
      <p className="text-xs leading-5 text-muted-foreground">
        从记忆详情复制 ID
        即可在本页核对。候选检查包括可见范围和指定交付条件。通过检查仍可能未被选中或注入。
      </p>
    </section>
  )
}

function RawDiagnostic({ result }: { result: Diagnostic }) {
  const [open, setOpen] = useState(false)
  return (
    <details
      className="surface-panel min-w-0 p-4 sm:p-5"
      onToggle={(event) => setOpen(event.currentTarget.open)}
    >
      <summary className="cursor-pointer font-medium">
        查看决策指标与候选 ID 原始数据
      </summary>
      {open && (
        <div className="mt-4 space-y-4">
          <h3>决策指标</h3>
          <JsonView value={result.info} />
          <div className="grid gap-4 md:grid-cols-2">
            <section className="min-w-0 space-y-2">
              <h3>通过候选检查 · {result.visible.length}</h3>
              <JsonView value={result.visible} />
            </section>
            <section className="min-w-0 space-y-2">
              <h3>本次排除 · {result.excluded.length}</h3>
              <JsonView value={result.excluded} />
            </section>
          </div>
        </div>
      )}
    </details>
  )
}

export function Diagnostics({ client }: { client: ManagementClient }) {
  const message = useRef<HTMLTextAreaElement>(null)
  const session = useRef<HTMLInputElement>(null)
  const {
    clear,
    fillDsh,
    valid,
    query,
    setQuery,
    umo,
    setUmo,
    speaker,
    setSpeaker,
    result,
    attempt,
    disclosure,
    error,
    retryable,
    busy,
    diagnose,
  } = useDiagnostics(client)
  const action = retryable ? "重试只读诊断" : "运行只读诊断"
  return (
    <section className="mx-auto w-full max-w-5xl space-y-6 p-5 sm:p-8">
      <div className="workspace-intro">
        <h1 className="text-2xl font-semibold">召回诊断</h1>
        <p className="mt-2 text-sm text-muted-foreground">
          只读预演，不调用模型或修改记忆。
        </p>
      </div>
      <form
        className="surface-panel space-y-4 p-4 sm:p-6"
        autoComplete="off"
        onSubmit={(event) => {
          event.preventDefault()
          void diagnose()
        }}
      >
        <div className="rounded-xl bg-muted/40 p-4 text-sm">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="font-semibold">单用户 DSH 填写说明</h2>
            {!umo && !speaker && (
              <Button
                type="button"
                size="sm"
                variant="outline"
                onClick={() => {
                  fillDsh()
                  message.current?.focus()
                }}
              >
                填入 DSH 默认编号
              </Button>
            )}
          </div>
          <p className="mt-2 text-xs leading-5 text-muted-foreground">
            固定主体模式下，两项编号都填写实际的 subjectKey。默认编号{" "}
            <code>loopback:default</code>{" "}
            按非私聊预演，宿主的私聊标记、条数和字数限制可能改变结果。
          </p>
        </div>
        <label htmlFor="diagnostic-umo" className="block space-y-2 text-sm">
          <span>会话 UMO</span>
          <Input
            ref={session}
            required
            id="diagnostic-umo"
            value={umo}
            maxLength={500}
            onChange={(event) => setUmo(event.target.value)}
            placeholder="完整会话标识"
          />
        </label>
        <label htmlFor="diagnostic-speaker" className="block space-y-2 text-sm">
          <span>说话人 ID</span>
          <Input
            required
            id="diagnostic-speaker"
            value={speaker}
            maxLength={200}
            onChange={(event) => setSpeaker(event.target.value)}
            placeholder="群聊中请填写实际说话人 ID"
          />
        </label>
        <label htmlFor="diagnostic-query" className="block space-y-2 text-sm">
          <span>查询消息</span>
          <Textarea
            ref={message}
            required
            id="diagnostic-query"
            value={query}
            maxLength={4000}
            rows={4}
            onChange={(event) => setQuery(event.target.value)}
          />
        </label>
        <div className="flex flex-wrap gap-2">
          <Button
            type="submit"
            disabled={!valid}
            aria-disabled={busy || !valid}
          >
            {busy ? "诊断中…" : action}
          </Button>
          <Button
            type="button"
            variant="outline"
            disabled={!umo && !query && !speaker}
            onClick={() => {
              clear()
              session.current?.focus()
            }}
          >
            清空
          </Button>
        </div>
      </form>
      {error && (
        <p role="alert" className="text-destructive">
          {error}
        </p>
      )}
      {result && (
        <div key={attempt} className="space-y-5">
          {result.info["mock"] === true && (
            <Badge variant="outline">
              Mock 匹配与披露示意 · 不代表真实召回规则
            </Badge>
          )}
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
            {(
              [
                ["召回模式", result.info["mode"] ?? "—"],
                ["检索选中", result.info["picked"] ?? "—"],
                ["常驻条目", result.info["pinned"] ?? "—"],
                ["注入字符", result.info["chars"] ?? result.block.length],
              ] as const
            ).map(([label, value]) => (
              <div key={label} className="surface-panel p-4">
                <p className="text-xs text-muted-foreground">{label}</p>
                <p className="mt-2 text-xl font-semibold">
                  {typeof value === "string" || typeof value === "number"
                    ? value
                    : "—"}
                </p>
              </div>
            ))}
          </div>
          <h2 className="text-lg font-semibold">预计注入内容</h2>
          <p className="rounded-xl border bg-primary/5 p-6 text-sm leading-7 wrap-anywhere whitespace-pre-wrap">
            {result.block || "本次不会注入记忆"}
          </p>
          <CandidateCheck result={result} />
          <section className="surface-panel space-y-3 p-5">
            <h2 className="text-lg font-semibold">逐条披露结果</h2>
            <p className="text-xs leading-6 text-muted-foreground">
              仅展示检索选中记忆的披露判定，不包含所有常驻或指定交付条目。全文许可仍受最终组装与字数预算限制；静默表示该条未进入披露后的选中集合。
            </p>
            {disclosure.length === 0 && (
              <p className="text-sm text-muted-foreground">
                本次没有逐条披露记录。
              </p>
            )}
            <ul className="divide-y">
              {disclosure.map(({ id, level }) => (
                <li
                  key={id}
                  className="flex items-start justify-between gap-3 py-3"
                >
                  <code className="min-w-0 text-xs wrap-anywhere">{id}</code>
                  <Badge variant="outline">{disclosureLabel(level)}</Badge>
                </li>
              ))}
            </ul>
          </section>
          <RawDiagnostic result={result} />
        </div>
      )}
    </section>
  )
}
