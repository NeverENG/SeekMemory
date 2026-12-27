import { z } from "zod"

const count = z.number().int().nonnegative()
export const activity = z.object({
  pending: count.nullable(),
  depth: count,
  max: count,
  ledgerInvalid: z.boolean(),
  appVersion: z
    .string()
    .max(64)
    .regex(/^[0-9]+\.[0-9]+\.[0-9]+(?:-[0-9A-Za-z.-]+)?$/)
    .optional()
    .catch(undefined),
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

export type ActivityWindow = {
  requests: number
  errors: number
  hostErrors: number | null
  newErrors: number
  newHostErrors: number | null
  captures: number
  recalls: number
  newRecalls: number
  extractions: number
  newCaptures: number
  newCommits: number
  pendingStart: number | null
}

// Only snapshots fetched while the drawer is open belong to this observation.
// The gateway-wide pending gauge can fall without any DSH commit.
export function observeActivity(
  previous: ActivityWindow | null,
  data: GatewayActivity
): ActivityWindow | null {
  if (data.ledgerInvalid) return null
  const {
    requests = 0,
    errors = 0,
    captures = 0,
    recalls = 0,
    extractions = 0,
  } = data.dsh ?? {}
  // An idle gateway has no reports. Older active gateways may omit this field.
  const hostErrors = data.dsh ? (data.dsh.host_errors ?? null) : 0
  const reset =
    !previous ||
    errors < previous.errors ||
    (hostErrors !== null &&
      previous.hostErrors !== null &&
      hostErrors < previous.hostErrors) ||
    captures < previous.captures ||
    recalls < previous.recalls ||
    requests < previous.requests ||
    extractions < previous.extractions
  // A partial observation cannot establish the total for this window.
  let newHostErrors: number | null = null
  if (hostErrors !== null) {
    if (reset) newHostErrors = 0
    else if (previous.hostErrors !== null && previous.newHostErrors !== null)
      newHostErrors =
        previous.newHostErrors + (hostErrors - previous.hostErrors)
  }
  return {
    requests,
    errors,
    hostErrors,
    newErrors: reset ? 0 : previous.newErrors + (errors - previous.errors),
    newHostErrors,
    captures,
    extractions,
    recalls,
    newRecalls: reset ? 0 : previous.newRecalls + (recalls - previous.recalls),
    newCaptures: reset
      ? 0
      : previous.newCaptures + (captures - previous.captures),
    newCommits: reset
      ? 0
      : previous.newCommits + (extractions - previous.extractions),
    pendingStart: reset ? data.pending : previous.pendingStart,
  }
}

export function gatewaySetupProgress(
  data: GatewayActivity,
  observation: ActivityWindow,
  model: boolean
) {
  const linked = data.dshSetup === "linked" || !!data.dsh?.captures
  const error =
    observation.newErrors > 0 ||
    (observation.newHostErrors ?? 0) > 0 ||
    data.dsh?.health === "error"
  const verifiable = !error && observation.newHostErrors !== null
  const captured = verifiable && observation.newCaptures > 0
  const recalled = verifiable && observation.newRecalls > 0
  const tested = captured && recalled
  let advice = "请先按下方提示接入 DSH 适配器。"
  if (error) advice = "请先排查请求或宿主错误，再重新计数。"
  else if (linked && !model)
    advice = "请在 DeepSeek Harness 中配置对话模型。网关无法代为检测模型。"
  else if (observation.newHostErrors === null)
    advice = "无法核对宿主错误次数，请更新网关后重新计数。"
  else if (captured && !recalled)
    advice =
      "本轮已有捕获，尚未观察到召回。若只需捕获，可停在这一步。若对话结束后仍无召回，请检查适配器是否启用了 injectRecall。"
  else if (recalled && !captured)
    advice =
      "本轮已观察到召回，尚未观察到捕获。请在 DSH 中发一条普通文字消息。若捕获仍为零，请检查宿主日志中的捕获错误。"
  else if (linked && !tested)
    advice =
      "保持详情打开，在 DSH 中发一句「你好」，等待本轮捕获和召回请求都增加。"
  return { linked, captured, recalled, tested, advice }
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
      return "发现当前网关的适配器链接。请重启对应的 DeepSeek Harness 并发一条消息，等待下方捕获次数增加。若仍无活动，请核对运行目录与适配器加载状态。"
    case "unknown":
      return "无法确认本机安装状态。请检查 DSH_HOME、配置目录权限和已有适配器，避免覆盖自定义安装。可在宿主中发一条消息验证连接。"
    default:
      return "本次启动后暂无 DSH 活动。请在 DeepSeek Harness 中发一条消息。若仍无活动，请确认宿主已加载适配器。首次接入时请退出宿主，用启动器接入后再打开宿主。"
  }
}

/** Gateway reachability, latest DSH request and global backlog are separate signals. */
export function gatewayGuidance(
  data: GatewayActivity | null,
  error: boolean,
  observation?: ActivityWindow | null
) {
  if (error)
    return {
      label: "状态读取失败",
      title: "暂时无法读取网关状态",
      detail:
        "请保留当前页面，等待自动重试或点击「重新检查」。若多次失败，请确认网关仍在运行。",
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
  let detail = "在宿主中发一条消息，观察本轮捕获请求是否增加。"
  if (data.pending)
    detail = "网关仍有待抽取消息。请查看下方的宿主抽取设置说明。"
  else if (observation?.newCaptures)
    detail = "本轮已观察到捕获请求。计数包含助手回复和重试。"
  return { label, title: "DSH 最近一次请求成功", problem: false, detail }
}

export type GatewayMode = "panel" | "single" | "multiple"

export function gatewayCommand(
  mode: GatewayMode | "status",
  windows: boolean,
  profile = ""
) {
  const prefix = windows
    ? "python scripts/start_gateway.py"
    : "/bin/sh start-gateway.command"
  if (mode === "panel") return prefix + " --panel"
  if (mode === "status") return prefix + " --status"
  const connect = prefix + " --launch --connect-dsh"
  if (mode === "single") return connect
  // Match PROFILE_NAME in gateway_manager.py. Never fall back to auto-selection.
  return /^[A-Za-z0-9][A-Za-z0-9_-]*$/.test(profile)
    ? connect + " " + profile
    : null
}

export function extractionPatch(provider: string, model: string) {
  const ids = [provider, model]
  if (
    ids.some(
      (id) =>
        /[^A-Za-z0-9_.:/@ +\u4e00-\u9fff-]/u.test(id) ||
        !id.trim() ||
        id.trim().length > 128 ||
        /^(sk-|https?:)|\s/iu.test(id.trim())
    )
  )
    return null
  return [
    "    extractEnabled: true",
    "    llmProvider: " + JSON.stringify(provider.trim()),
    "    llmModel: " + JSON.stringify(model.trim()),
  ].join("\n")
}

export function memoryProgress(window: ActivityWindow | null) {
  if (window?.newCommits) return "本轮已提交 · 请核对记忆库"
  if (window?.newCaptures) return "已捕获 · 本轮尚未提交"
  return "等待本轮消息或抽取提交"
}
