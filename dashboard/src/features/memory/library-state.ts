import type { MemoryCategory, MemoryRecord, MemoryState } from "./model.ts"

export type CategoryFilter = MemoryCategory | "all"
export type StateFilter = MemoryState | "all"
export interface LibraryState {
  readonly category: CategoryFilter
  readonly state: StateFilter
  readonly query: string
  readonly page: number
  readonly selectedId: string | null
}

export const initialLibraryState: LibraryState = {
  category: "all",
  state: "all",
  query: "",
  page: 0,
  selectedId: null,
}
export const pageSize = 6

export type LibraryAction =
  | { type: "category"; value: CategoryFilter }
  | { type: "state"; value: StateFilter }
  | { type: "query"; value: string }
  | { type: "page"; value: number }
  | { type: "select"; id: string }
  | { type: "navigate"; id: string; index: number }
  | { type: "reset" }

export function libraryReducer(
  state: LibraryState,
  action: LibraryAction
): LibraryState {
  switch (action.type) {
    case "category":
      return { ...state, category: action.value, page: 0, selectedId: null }
    case "state":
      return { ...state, state: action.value, page: 0, selectedId: null }
    case "query":
      return { ...state, query: action.value, page: 0, selectedId: null }
    case "page":
      return {
        ...state,
        page: Number.isFinite(action.value)
          ? Math.max(0, Math.trunc(action.value))
          : 0,
        selectedId: null,
      }
    case "select":
      return { ...state, selectedId: action.id }
    case "navigate":
      return {
        ...initialLibraryState,
        page: Math.max(0, Math.floor(action.index / pageSize)),
        selectedId: action.id,
      }
    case "reset":
      return initialLibraryState
  }
}

/** 在不修改源数据的前提下，派生一致的分页与选中状态。 */
export function selectLibrary(
  records: readonly MemoryRecord[],
  state: LibraryState
) {
  const orderedRecords = records.toSorted(
    (left, right) =>
      Date.parse(right.updatedAt) - Date.parse(left.updatedAt) ||
      left.id.localeCompare(right.id)
  )
  const query = state.query.trim().toLowerCase()
  const filtered = orderedRecords.filter((record) => {
    if (state.category !== "all" && record.category !== state.category)
      return false
    if (state.state !== "all" && record.state !== state.state) return false
    const searchText = [
      record.title,
      record.text,
      record.subject,
      record.session,
      ...record.tags,
    ]
      .join(" ")
      .toLowerCase()
    return searchText.includes(query)
  })
  const pageCount = Math.max(1, Math.ceil(filtered.length / pageSize))
  // A refresh can move an open detail across pages. Never substitute another ID.
  const index =
    state.selectedId === null
      ? -1
      : filtered.findIndex((record) => record.id === state.selectedId)
  const currentPage =
    index < 0
      ? Math.max(0, Math.min(state.page, pageCount - 1))
      : Math.floor(index / pageSize)
  const pageRecords = filtered.slice(
    currentPage * pageSize,
    (currentPage + 1) * pageSize
  )
  const selected =
    (state.selectedId === null ? pageRecords[0] : filtered[index]) ?? null
  const categoryCounts: Record<MemoryCategory, number> = {
    fact: 0,
    scene: 0,
    detail: 0,
    impression: 0,
    persona: 0,
    example: 0,
    media: 0,
    secret: 0,
    designated: 0,
  }
  let active = 0
  let versionCount = 0
  for (const record of records) {
    categoryCounts[record.category] += 1
    if (record.state === "active") active += 1
    versionCount += record.versions.length
  }
  return {
    orderedRecords,
    pageRecords,
    selected,
    currentPage,
    pageCount,
    resultCount: filtered.length,
    hasFilters:
      state.category !== "all" || state.state !== "all" || query !== "",
    categoryCounts,
    stats: {
      total: records.length,
      active,
      forgotten: records.filter((record) => record.state === "forgotten")
        .length,
      versionCount,
    },
  }
}
