import { useState } from "react"
import type { CSSProperties, ReactNode } from "react"

/** Shows `tip` in a box next to the cursor while hovering `children`; renders just the children
 *  when there is no tip. Each page keeps its own tip texts and passes the one for this label. */
export default function MetricTooltip({ label, tip, children }: { label: string; tip?: string; children: ReactNode }) {
  const [pos, setPos] = useState<{ x: number; y: number } | null>(null)
  return (
    <div style={{ position: "relative", display: "inline-block" }}
      onMouseEnter={(e) => tip && setPos({ x: e.clientX, y: e.clientY })}
      onMouseMove={(e) => tip && setPos({ x: e.clientX, y: e.clientY })}
      onMouseLeave={() => setPos(null)}
    >
      {children}
      {pos && tip && (
        <div style={{ ...tooltipBox, top: pos.y + 12, left: Math.min(pos.x + 8, window.innerWidth - 250) }}>
          <strong style={{ display: "block", marginBottom: 4, color: "var(--text)" }}>{label}</strong>
          {tip}
        </div>
      )}
    </div>
  )
}

const tooltipBox: CSSProperties = {
  position: "fixed", top: "auto", left: "auto",
  width: 230, background: "var(--surface)", border: "1px solid var(--border)",
  borderRadius: "var(--radius)", padding: "10px 12px", fontSize: 12,
  color: "var(--text-muted)", lineHeight: 1.5, zIndex: 9999,
  boxShadow: "0 4px 16px rgba(0,0,0,0.5)", pointerEvents: "none",
  textAlign: "left", fontWeight: 400
}
