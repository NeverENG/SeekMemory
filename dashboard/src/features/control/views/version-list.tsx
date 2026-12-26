import { Button, JsonView } from "@/ui"
import type { ArtifactDetail } from "../model"
import { versionChoice } from "../version-choice"

export function VersionList({
  detail,
  draft,
  onLoad,
}: {
  detail: ArtifactDetail
  draft: string
  onLoad: (index: number) => void
}) {
  const choiceFor = versionChoice(detail.artifact.header.revision, draft)
  return (
    <>
      <h3 className="font-semibold">版本快照</h3>
      {!detail.versions.length && (
        <p className="text-sm text-muted-foreground">暂无历史版本。</p>
      )}
      {detail.versions.map((version, index) => {
        const choice = choiceFor(version)
        return (
          <section key={index} className="space-y-3 rounded-xl border p-3">
            <h4 className="text-sm font-medium">
              {typeof version["revision"] === "number"
                ? "v" + version["revision"]
                : "未知版本"}
            </h4>
            <details>
              <summary className="cursor-pointer text-sm">查看原始快照</summary>
              <JsonView value={version} />
            </details>
            {choice.payload === undefined ? (
              <p className="text-sm text-muted-foreground">{choice.reason}</p>
            ) : (
              <details name="version-load" className="space-y-3">
                <summary className="cursor-pointer text-sm font-medium text-primary">
                  载入 v{choice.revision} 到修订草稿
                </summary>
                <JsonView value={choice.preview} />
                <p className="text-sm leading-6">
                  将替换草稿中的记忆内容，保留修改原因、可见范围和记忆状态。请核对共享范围。载入后仍需重新确认并保存。
                </p>
                <Button
                  type="button"
                  variant="outline"
                  onClick={() => onLoad(index)}
                >
                  确认载入 v{choice.revision}
                </Button>
              </details>
            )}
          </section>
        )
      })}
    </>
  )
}
