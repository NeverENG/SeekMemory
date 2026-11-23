import { useId, type ReactNode } from "react"
import type { GraphSnapshot } from "@/features/shell/model"
import { kindLabels } from "../model"

export function StarNodeBrowser({
  graph,
  selected,
  hovered,
  onHover,
  onSelect,
  focusNode,
  rotate,
  zoom,
  children,
}: {
  graph: GraphSnapshot
  selected: string
  hovered: string
  onHover: (id: string) => void
  onSelect: (id: string) => void
  focusNode: (id: string) => void
  rotate: (yaw: number, pitch: number) => void
  zoom: (factor: number) => void
  children: ReactNode
}) {
  const id = useId()
  const index = graph.nodes.findIndex(
    (node) => node.id === (selected || hovered)
  )
  const preview = (next: number) => {
    const node = graph.nodes[next]
    if (!node) return
    onSelect("")
    onHover(node.id)
    focusNode(node.id)
  }
  return (
    <>
      <span id={`${id}-help`} className="sr-only">
        方向键切换记忆，Home / End 跳到首尾，Enter 展开详情。 Shift
        加方向键旋转，加减键缩放，Escape 取消选择。
      </span>
      <div
        className="sphere-node-browser"
        role="listbox"
        aria-label="记忆星图节点"
        aria-describedby={`${id}-help`}
        aria-activedescendant={index >= 0 ? `${id}-${index}` : undefined}
        tabIndex={0}
        onFocus={(event) => {
          if (event.target === event.currentTarget && index < 0)
            onHover(graph.nodes[0]?.id ?? "")
        }}
        onBlur={() => onHover("")}
        onKeyDown={(event) => {
          if (event.altKey || event.ctrlKey || event.metaKey) return
          const { key } = event
          const arrow = [
            "ArrowLeft",
            "ArrowRight",
            "ArrowUp",
            "ArrowDown",
          ].includes(key)
          if (arrow && event.shiftKey) {
            rotate(
              (Number(key === "ArrowRight") - Number(key === "ArrowLeft")) *
                0.12,
              (Number(key === "ArrowDown") - Number(key === "ArrowUp")) * 0.12
            )
          } else if (arrow && graph.nodes.length) {
            const step = key === "ArrowLeft" || key === "ArrowUp" ? -1 : 1
            let next = (index + step + graph.nodes.length) % graph.nodes.length
            if (index < 0) next = step > 0 ? 0 : graph.nodes.length - 1
            preview(next)
          } else if (key === "Home") preview(0)
          else if (key === "End") preview(graph.nodes.length - 1)
          else if (key === "Enter") {
            const node = graph.nodes[Math.max(0, index)]
            if (node) {
              onSelect(node.id)
              focusNode(node.id)
            }
          } else if (key === "+" || key === "=") zoom(1.15)
          else if (key === "-") zoom(1 / 1.15)
          else if (key === "Escape") {
            onHover("")
            onSelect("")
          } else return
          event.preventDefault()
        }}
      >
        <div className="sr-only">
          {graph.nodes.map((node, position) => (
            <div
              key={node.id}
              id={`${id}-${position}`}
              role="option"
              aria-selected={node.id === selected}
            >
              {kindLabels[node.kind] ?? node.kind} · {node.label}
            </div>
          ))}
        </div>
        {children}
      </div>
    </>
  )
}
