import { useId, useState } from "react"
import { Input } from "@/ui"
import { CopyButton } from "@/ui/copy-button"
import { extractionPatch, memoryProgress, type ActivityWindow } from "./model"

export function AutomaticMemory({
  observation,
  close,
}: {
  observation: ActivityWindow | null
  close: () => void
}) {
  const id = useId()
  const [provider, setProvider] = useState("")
  const [model, setModel] = useState("")
  const patch = extractionPatch(provider, model)
  return (
    <section className="mb-4 space-y-3 rounded-xl border p-4 text-sm leading-6 wrap-anywhere">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="font-semibold">自动记忆</h3>
        <a
          className="console-link"
          href="#/system?section=memory"
          onClick={close}
        >
          核对记忆库
        </a>
      </div>
      <p role="status" className="font-medium text-primary">
        {memoryProgress(observation)}
      </p>
      <p className="text-muted-foreground">
        首次接入默认关闭自动抽取。面板只显示请求，无法读取宿主开关。提交可能来自历史积压，也可能写入零条，待抽取数量包含其他宿主。
      </p>
      <details>
        <summary className="cursor-pointer font-medium">
          宿主抽取设置 · 生成模型配置
        </summary>
        <div className="mt-3 space-y-3">
          <p>
            1. 填写 DeepSeek Harness 已配置的服务商和模型
            ID。请勿输入密钥。这里只生成配置，不会保存或调用模型。
          </p>
          <div className="grid gap-3 sm:grid-cols-2">
            <label htmlFor={id + "-provider"}>
              服务商 ID
              <Input
                id={id + "-provider"}
                autoComplete="off"
                spellCheck={false}
                placeholder="例如 deepseek"
                value={provider}
                maxLength={128}
                onChange={(e) => setProvider(e.target.value)}
              />
            </label>
            <label htmlFor={id + "-model"}>
              模型 ID
              <Input
                id={id + "-model"}
                autoComplete="off"
                spellCheck={false}
                placeholder="使用宿主中的模型 ID"
                value={model}
                maxLength={128}
                onChange={(e) => setModel(e.target.value)}
              />
            </label>
          </div>
          <p>
            2. 退出 DSH，备份当前配置的 <code>cordis.patch.yml</code>
            。将以下三项合并到 <code>dsh-seekmemory</code> 的{" "}
            <code>config</code> 下。已有同名项请替换，保留路径和主体设置。
          </p>
          <p>启用后将把待抽取内容交给所选模型，可能收费。</p>
          {patch ? (
            <>
              <pre className="rounded-lg bg-muted p-3 text-xs break-all whitespace-pre-wrap select-all">
                {patch}
              </pre>
              <CopyButton
                text={patch}
                label="复制配置"
                success="已复制，合并到宿主配置后重启 DSH。"
                failure="请手动选择并复制上方配置。"
              />
            </>
          ) : (
            <p className="text-muted-foreground" role="status">
              {provider && model
                ? "请检查 ID，不能包含空白、网址、密钥或特殊符号。"
                : "填好两项后可复制配置。"}
            </p>
          )}
          <p>
            3. 重启
            DSH，点击「重新计数」，发一条测试偏好，等回复后核对提交和记忆库。
          </p>
          <p className="text-xs text-muted-foreground">
            空闲时捕获最终回复后约 2 秒检查，常规轮询约 1
            分钟，失败后延长间隔。刷新不会触发抽取。自动卸载前请先恢复这次修改前的配置。
          </p>
        </div>
      </details>
    </section>
  )
}
