import { z } from "zod"
import { activity } from "../features/connection/model.ts"

async function localRequest(
  endpoint: string,
  bearer: string,
  signal: AbortSignal,
  onUnauthorized?: () => void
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
  if (result.status === 401 && !signal.aborted) onUnauthorized?.()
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

export function gatewayReader(
  token: string,
  signal: AbortSignal,
  onUnauthorized: () => void
) {
  return async () =>
    activity.parse(
      await localRequest(
        "activity",
        token,
        AbortSignal.any([signal, AbortSignal.timeout(5000)]),
        onUnauthorized
      )
    )
}
