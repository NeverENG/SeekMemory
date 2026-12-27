import { z } from "zod"
import type { ApiSchemas } from "../../contracts/api.ts"
import type { MemoryRecord } from "./model.ts"

const code = z.string().regex(/^[0-9a-f]{12}$/)
const count = z.number().int().nonnegative()
const targets = z
  .array(
    z.strictObject({
      code,
      id: z.string().min(1),
      revision: z.number().int().positive(),
    })
  )
  .max(48)

const issue = z.strictObject({
  kind: z.enum(["duplicate", "conflict", "evidence"]),
  reason: z.string().min(1),
  advice: z.string().min(1),
  codes: z.union([
    z.tuple([]),
    z.tuple([code]),
    z.tuple([code, code]),
    z.tuple([code, code, code]),
    z.tuple([code, code, code, code]),
  ]),
})
export const qualitySchema = z.strictObject({
  checked: count.max(120),
  limited: z.boolean(),
  duplicate: count,
  conflict: count,
  evidence: count,
  issues: z.array(issue).max(12),
  targets,
}) satisfies z.ZodType<ApiSchemas["MemoryQuality"]>

export type QualityReport = z.infer<typeof qualitySchema>

const point = z.strictObject({
  date: z.iso.date(),
  event: z.enum(["statement", "expiry"]),
  code: code.nullable(),
})
const lifecycleIssue = z
  .strictObject({
    kind: z.enum(["expired", "preference", "conflict", "similar"]),
    reason: z.string().min(1),
    advice: z.string().min(1),
    timeline: z.union([
      z.tuple([point, point]),
      z.tuple([point, point, point]),
      z.tuple([point, point, point, point]),
    ]),
  })
  .refine(({ kind, timeline }) =>
    timeline.every(
      (entry, i) =>
        (i === 0 || entry.date >= (timeline[i - 1]?.date ?? "")) &&
        (kind === "expired"
          ? entry.code === null
          : entry.event === "statement" && entry.code !== null)
    )
  )
export const lifecycleSchema = z.strictObject({
  checked: count.max(120),
  limited: z.boolean(),
  expired: count,
  preference: count,
  conflict: count,
  similar: count,
  issues: z.array(lifecycleIssue).max(12),
  targets,
}) satisfies z.ZodType<ApiSchemas["MemoryLifecycle"]>

export type LifecycleReport = z.infer<typeof lifecycleSchema>

export function reviewTargets(
  report: QualityReport | LifecycleReport,
  records: readonly MemoryRecord[]
) {
  const visible = new Map(records.map((row) => [row.id, row]))
  const linked = new Map<string, MemoryRecord>()
  const seen = new Set<string>()
  for (const target of report.targets) {
    if (seen.has(target.code)) {
      linked.delete(target.code)
      continue
    }
    seen.add(target.code)
    const row = visible.get(target.id)
    if (
      row?.state === "active" &&
      row.scope === "private" &&
      row.category === "fact" &&
      row.versions[0].revision === target.revision
    )
      linked.set(target.code, row)
  }
  return linked
}

export type Finding = QualityReport["issues"][number]

export function previewCommand(
  item: Finding,
  links: ReadonlyMap<string, MemoryRecord>,
  keep: string
): string | null {
  const codes: string[] = item.codes
  if (item.kind === "evidence" || codes.length < 2 || !codes.includes(keep))
    return null
  const rows = codes.map((key) => links.get(key))
  if (
    rows.some((row) => !row || row.session !== rows[0]?.session) ||
    new Set(rows.map((row) => row?.id)).size !== rows.length
  )
    return null
  const verb = item.kind === "duplicate" ? "预览去重" : "预览裁决"
  const order = [keep, ...codes.filter((key) => key !== keep)]
  return [verb, ...order.map((key) => "#" + key)].join(" ")
}
