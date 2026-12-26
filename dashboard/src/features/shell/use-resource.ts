import { useCallback, useEffect, useRef, useState } from "react"
export function useResource<T>(read: () => Promise<T>) {
  const [state, setState] = useState<{
    owner: typeof read
    data: T | null
    loading: boolean
    error: string
  }>({ owner: read, data: null, loading: true, error: "" })
  const gate = useRef({ version: 0, pending: false })
  const reload = useCallback(() => {
    const current = ++gate.current.version
    gate.current.pending = true
    return Promise.resolve()
      .then(read)
      .then((data) => {
        if (current === gate.current.version)
          setState({ owner: read, data, loading: false, error: "" })
      })
      .catch((error: unknown) => {
        if (current === gate.current.version)
          setState({
            owner: read,
            data: null,
            loading: false,
            error: error instanceof Error ? error.message : "读取失败",
          })
      })
      .finally(() => {
        if (current === gate.current.version) gate.current.pending = false
      })
  }, [read])
  // A manual refresh must not supersede a post-write reload or clear data on failure.
  const refreshIf = async (accept: () => boolean) => {
    const current = gate.current
    if (current.pending || !accept()) return false
    const version = ++current.version
    const valid = () => current.version === version && accept()
    try {
      const data = await read()
      if (!valid()) return false
      setState({ owner: read, data, loading: false, error: "" })
      return true
    } catch (error) {
      if (!valid()) return false
      throw error
    }
  }
  useEffect(() => {
    const current = gate.current
    void reload()
    return () => {
      current.version++
    }
  }, [reload])
  if (state.owner !== read)
    return { data: null, loading: true, error: "", reload, refreshIf }
  return { ...state, reload, refreshIf }
}
