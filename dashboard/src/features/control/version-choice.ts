import { updateSchema } from "./model.ts"

export function parsePayload(text: unknown) {
  const invalid = {
    value: null,
    error: "记忆内容必须是 JSON 对象，请检查外层花括号和数值。",
  }
  if (typeof text !== "string") return invalid
  let value: unknown
  try {
    value = JSON.parse(text)
  } catch {
    return { value: null, error: "JSON 格式有误，请检查双引号、逗号和括号。" }
  }
  try {
    const result = updateSchema.shape.payload.safeParse(value)
    return result.success ? { value: result.data, error: "" } : invalid
  } catch {
    return { value: null, error: "无法校验 JSON 对象，请检查嵌套层级。" }
  }
}

export function comparable(value: unknown) {
  return JSON.stringify(value, (_key, item: unknown) =>
    item && typeof item === "object" && !Array.isArray(item)
      ? Object.fromEntries(
          Object.entries(item).sort(([a], [b]) => {
            if (a === b) return 0
            return a < b ? -1 : 1
          })
        )
      : item
  )
}

// Parse the draft once when opening history, even if many revisions are available.
export function versionChoice(current: number, draft: string) {
  const original = comparable(parsePayload(draft).value)
  return (version: Record<string, unknown>) => {
    const revision = version["revision"]
    if (revision === current) return { reason: "当前版本" }
    if (
      typeof revision !== "number" ||
      !Number.isSafeInteger(revision) ||
      revision < 1 ||
      revision > current
    )
      return { reason: "版本号无效，无法载入" }
    const content = version["content"]
    const value = parsePayload(content).value
    if (!value || typeof content !== "string")
      return { reason: "版本内容缺失或格式无效，无法载入" }
    if (comparable(value) === original) return { reason: "与修订草稿内容相同" }
    return { revision, payload: content, preview: value }
  }
}
