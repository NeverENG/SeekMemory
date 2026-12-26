import { z } from "zod"

const count = z.number().int().nonnegative()
const activity = z.object({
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

async function localRequest(
  endpoint: string,
  bearer: string,
  signal: AbortSignal
) {
  const result = await fetch("/api/" + endpoint, {
    method: endpoint === "launch" ? "POST" : "GET",
    headers: { Authorization: "Bearer " + bearer },
    credentials: "omit",
    cache: "no-store",
    redirect: "error",
    referrerPolicy: "no-referrer",
    mode: "same-origin",
    signal,
  })
  if (!result.ok) throw new Error("请从启动器重新打开 Dashboard")
  return result.json() as Promise<unknown>
}

export async function exchangeTicket(ticket: string) {
  const response = await localRequest(
    "launch",
    ticket,
    AbortSignal.timeout(8000)
  )
  return z.object({ token: z.string().min(32) }).parse(response).token
}

export function gatewayReader(token: string, signal: AbortSignal) {
  return async () =>
    activity.parse(
      await localRequest(
        "activity",
        token,
        AbortSignal.any([signal, AbortSignal.timeout(5000)])
      )
    )
}
