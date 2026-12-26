import { z } from "zod"

const count = z.number().int().nonnegative()
export const activity = z.object({
  pending: count.nullable(),
  depth: count,
  max: count,
  ledgerInvalid: z.boolean(),
  dshSetup: z
    .enum(["none", "single", "multiple", "linked", "unknown"])
    .optional()
    .catch(undefined),
  dsh: z
    .object({
      requests: count,
      errors: count,
      host_errors: count.optional(),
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

export type CaptureWindow = {
  start: number
  captures: number
  requests: number
}

// Only snapshots fetched while the drawer is open belong to this observation.
export function observeCaptures(
  previous: CaptureWindow | null,
  data: GatewayActivity
): CaptureWindow | null {
  if (data.ledgerInvalid) return null
  const captures = data.dsh?.captures ?? 0
  const requests = data.dsh?.requests ?? 0
  const reset =
    !previous || captures < previous.captures || requests < previous.requests
  return { start: reset ? captures : previous.start, captures, requests }
}

function setupAdvice(setup: GatewayActivity["dshSetup"]) {
  switch (setup) {
    case "none":
      return "网关当前环境未发现 DSH 配置。请先启动一次 DeepSeek Harness，再点击「重新检查」。若已有配置，请核对网关使用的 DSH_HOME。"
    case "single":
      return "发现 1 个配置，未找到适配器链接。请先退出 DeepSeek Harness，按下方说明接入，再重启宿主发一条消息。若接入失败，请查看启动器提示。"
    case "multiple":
      return "发现多个配置。请确认正在使用的配置，在宿主中发一条消息。若需要接入，请先退出宿主，再用启动器明确指定配置名称。"
    case "linked":
      return "发现当前适配器的源码链接。请重启对应的 DeepSeek Harness 并发一条消息，等待下方捕获次数增加。若仍无活动，请核对运行目录与适配器加载状态。"
    case "unknown":
      return "无法确认本机安装状态。请检查 DSH_HOME、配置目录权限和已有适配器，避免覆盖自定义安装。可在宿主中发一条消息验证连接。"
    default:
      return "本次启动后暂无 DSH 活动。请在 DeepSeek Harness 中发一条消息。若仍无活动，请确认宿主已加载适配器。首次接入时请退出宿主，用启动器接入后再打开宿主。"
  }
}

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
      label: "网关在线 · 待验证",
      title: "网关在线，尚未验证 DSH 接入",
      detail: setupAdvice(data.dshSetup),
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
  if (!row.captures)
    return {
      label: "网关在线 · 待验证",
      title: "已收到 DSH 请求，尚未观察到消息捕获",
      detail:
        "后台检查也会产生请求。请在 DeepSeek Harness 中发一条消息，观察捕获次数是否增加。若仍为零，请核对宿主是否已加载适配器。",
      problem: false,
    }
  return {
    label,
    title: "DSH 最近一次请求成功",
    problem: false,
    detail: data.pending
      ? "网关还有待抽取的消息。若数量持续不降，请检查宿主是否已启用自动抽取并配置模型。"
      : "在宿主中发一条消息，观察本轮捕获请求是否增加。",
  }
}
