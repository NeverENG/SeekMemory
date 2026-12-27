import { z } from "zod"
import type { ApiSchemas } from "../../contracts/api.ts"
import type { MemoryRecord } from "./model.ts"

const code = z.string().regex(/^[0-9a-f]{12}$/)
const count = z.number().int().nonnegative()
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
  targets: z
    .array(
      z.strictObject({
        code,
        id: z.string().min(1),
        revision: z.number().int().positive(),
      })
    )
    .max(48),
}) satisfies z.ZodType<ApiSchemas["MemoryQuality"]>

export type QualityReport = z.infer<typeof qualitySchema>

export function reviewTargets(
  report: QualityReport,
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
