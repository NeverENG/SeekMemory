import { z } from "zod"

const count = z.number().int().nonnegative()
export const activity = z.object({
  pending: count.nullable(),
  depth: count,
  max: count,
  ledgerInvalid: z.boolean(),
  dsh: z
    .object({
      requests: count,
      errors: count,
      captures: count,
      recalls: count,
      extractions: count,
      deliveries: count,
      last_status: count,
      last_seen_at: z.number().nonnegative().max(8.64e12),
      health: z.enum(["ok", "error"]),
    })
    .nullable(),
})

export type GatewayActivity = z.infer<typeof activity>

/** Gateway reachability, latest DSH request and global backlog are separate signals. */
export function gatewayGuidance(data: GatewayActivity | null, error: boolean) {
  if (error)
    return {
      label: "连接中断",
      title: "管理界面与网关的连接中断",
      detail:
        "请确认网关仍在运行。如果网关已重启，请从启动菜单选 7 重新打开管理界面。",
      problem: true,
    }
  if (!data)
    return {
      label: "正在连接",
      title: "正在检查本机网关",
      detail: "请稍候。",
      problem: false,
    }
  if (data.ledgerInvalid)
    return {
      label: "账本异常",
      title: "账本校验未通过",
      detail: "请先保留备份，检查内核数据后再进行修改。",
      problem: true,
    }
  const label = "网关在线"
  const row = data.dsh
  if (!row)
    return {
      label,
      title: "网关在线，尚未验证 DSH 接入",
      detail:
        "本次启动后暂无 DSH 活动。请在 DeepSeek Harness 中发一条消息。若仍无活动，请确认宿主已加载适配器。首次接入时请退出宿主，用启动器接入后再打开宿主。",
      problem: false,
    }
  if (row.health === "error") {
    let detail = "请检查适配器配置，在宿主中重试后查看最新请求。"
    if (row.last_status === 403)
      detail =
        "请核对单用户主体。适配器的 subjectKey 应与网关的 owner_umo 一致。修正后重启宿主并重试。"
    if (row.last_status === 503)
      detail = "网关可能正在启动或处理积压请求，请稍后在宿主中重试。"
    return {
      label: "DSH 请求失败",
      title: "最近一次请求失败 · HTTP " + row.last_status,
      detail,
      problem: true,
    }
  }
  return {
    label,
    title: "DSH 最近一次请求成功",
    problem: false,
    detail: data.pending
      ? "网关还有待抽取的消息。若数量持续不降，请检查宿主是否已启用自动抽取并配置模型。"
      : "已收到宿主请求。下方可分别查看捕获、抽取提交、召回和交付次数。",
  }
}
