import { createContext, useEffect, useState, type RefObject } from "react"
import { parseRoute } from "./model.ts"

export type RouteChange = { leave: () => boolean; stay: () => void }
export type Guard = (change: RouteChange | null) => void
export const RouteGuard = createContext<((guard: Guard) => () => void) | null>(
  null
)

// Hash navigation has already moved the browser by the time hashchange fires.
// Use the browser's entry index when available, so cancelling Back keeps Forward.
function entryIndex() {
  const browser: Window & {
    navigation?: { currentEntry?: { index: number } | null }
  } = window
  return browser.navigation?.currentEntry?.index
}

export function useRoute(guard?: RefObject<Guard | null>) {
  const [route, setRoute] = useState(() => parseRoute(window.location.hash))
  useEffect(() => {
    let accepted = window.location.hash
    let origin = entryIndex()
    let generation = 0
    const update = () => {
      const target = window.location.hash
      const version = ++generation
      if (target === accepted) {
        origin = entryIndex()
        guard?.current?.(null)
        return
      }
      const valid = () =>
        version === generation && window.location.hash === target
      const leave = () => {
        if (!valid()) return false
        generation++
        origin = entryIndex()
        accepted = target
        setRoute(parseRoute(target))
        return true
      }
      const stay = () => {
        if (!valid()) return
        generation++
        const index = entryIndex()
        if (origin !== undefined && index !== undefined && index !== origin) {
          window.history.go(origin - index)
        } else {
          window.location.hash = accepted
        }
      }
      if (guard?.current) guard.current({ leave, stay })
      else leave()
    }
    window.addEventListener("hashchange", update)
    return () => {
      generation++
      window.removeEventListener("hashchange", update)
    }
  }, [guard])
  return route
}
