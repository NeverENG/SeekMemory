import { updateSchema } from "./model.ts"

function objectPayload(text: unknown) {
  if (typeof text !== "string") return null
  try {
    const value: unknown = JSON.parse(text)
    const result = updateSchema.shape.payload.safeParse(value)
    return result.success ? result.data : null
  } catch {
    return null
  }
}

function comparable(value: unknown) {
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
  const original = comparable(objectPayload(draft))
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
    const value = objectPayload(content)
    if (!value || typeof content !== "string")
      return { reason: "版本内容缺失或格式无效，无法载入" }
    if (comparable(value) === original) return { reason: "与修订草稿内容相同" }
    return { revision, payload: content, preview: value }
  }
}
