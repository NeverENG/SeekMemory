import { useState } from "react"
import { SetupProgress } from "@/ui/setup-progress"
import {
  gatewaySetupProgress,
  type ActivityWindow,
  type GatewayActivity,
} from "./model"

export function GatewaySetup({
  data,
  observation,
}: {
  data: GatewayActivity
  observation: ActivityWindow
}) {
  const [model, setModel] = useState(false)
  const progress = gatewaySetupProgress(data, observation, model)
  return (
    <section className="mt-4 space-y-3" aria-label="DSH 接入向导">
      <h3 className="font-semibold">DSH 接入向导</h3>
      <label className="flex items-center gap-2 text-sm">
        <input
          type="checkbox"
          checked={model}
          onChange={(e) => setModel(e.currentTarget.checked)}
        />
        我已在 DSH 配置对话模型
      </label>
      <GatewayConfirmation
        key={String(model && progress.tested)}
        model={model}
        progress={progress}
      />
    </section>
  )
}

function GatewayConfirmation({
  model,
  progress,
}: {
  model: boolean
  progress: ReturnType<typeof gatewaySetupProgress>
}) {
  const { linked, captured, recalled, tested, advice } = progress
  const [received, setReceived] = useState(false)
  const ready = linked && model && tested
  const confirmation = received
    ? "本轮接入验证完成。是否命中记忆请查看召回诊断。"
    : "请在 DSH 确认本轮对话回复。请求计数无法证明收到回复。"
  return (
    <>
      <SetupProgress
        steps={[
          ["网关", true],
          ["适配器", linked],
          ["模型配置", model],
          ["消息捕获", captured],
          ["召回请求", recalled],
          ["收到回复", ready && received],
        ]}
      />
      {ready && (
        <label className="flex items-center gap-2 text-sm">
          <input
            type="checkbox"
            checked={received}
            onChange={(e) => setReceived(e.currentTarget.checked)}
          />
          我已在 DSH 收到本轮对话回复
        </label>
      )}
      <p role="status" className="text-sm leading-6 wrap-anywhere">
        {ready ? confirmation : advice}
      </p>
    </>
  )
}
