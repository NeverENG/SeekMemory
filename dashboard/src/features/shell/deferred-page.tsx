import { useState, type ComponentType } from "react"
import { ResourceState } from "./page-parts"
import { useResource } from "./use-resource"

// Keep the shell and the authenticated session mounted when a page fails to load.
export function deferredPage<Props extends object>(
  load: () => Promise<ComponentType<Props>>
) {
  return function DeferredPage(props: Props) {
    const { data: Page, loading, reload } = useResource(load)
    const [retrying, setRetrying] = useState(false)
    if (Page) return <Page {...props} />
    return (
      <ResourceState
        loading={loading || retrying}
        error="页面资源加载失败。请重试，或从侧栏打开其他页面。"
        onRetry={async () => {
          setRetrying(true)
          await reload()
          setRetrying(false)
        }}
      />
    )
  }
}
