import { useRef, useState } from "react"
import { Button, DetailDrawer } from "@/ui"
import { useResource } from "@/features/shell/use-resource"
import type { ManagementClient } from "../model"

const loadEditor = () =>
  import("./artifact-editor-body").then((module) => module.ArtifactEditorBody)

type Props = {
  client: ManagementClient
  id: string
  close: () => void
  onSaved: () => Promise<void>
}

export function ArtifactEditor({
  id,
  ...rest
}: Omit<Props, "id"> & { id: string | null }) {
  return id === null ? null : <EditorDrawer key={id} id={id} {...rest} />
}

function EditorDrawer(props: Props) {
  const { data: Body, loading, reload } = useResource(loadEditor)
  const [retrying, setRetrying] = useState(false)
  // Keep one focus trap while loading. Once mounted, the draft owns dismissal.
  const guard = useRef<(() => void) | null>(null)
  return (
    <DetailDrawer
      open
      onOpenChange={(open) => {
        if (!open) (guard.current ?? props.close)()
      }}
      title="编辑与审计"
      description="修订内容、范围与状态；查看版本、来源和账本"
    >
      {Body ? (
        <Body {...props} closeGuard={guard} />
      ) : (
        <div className="space-y-4 p-6">
          {loading || retrying ? (
            <p role="status">正在加载编辑器…</p>
          ) : (
            <>
              <p role="alert">编辑器加载失败，请重试或取消。</p>
              <Button
                className="mr-3"
                onClick={() => {
                  setRetrying(true)
                  void reload().finally(() => setRetrying(false))
                }}
              >
                重试
              </Button>
            </>
          )}
          <Button variant="outline" onClick={props.close}>
            取消
          </Button>
        </div>
      )}
    </DetailDrawer>
  )
}
