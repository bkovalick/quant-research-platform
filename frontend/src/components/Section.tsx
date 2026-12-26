import { useState } from "react"
import type { CSSProperties, ReactNode } from "react"
import { button } from "../utils/ui"

/** A titled box with a −/+ button that hides its contents. Closed sections stay closed after a reload. */
export default function Section({ id, title, actions, children }: { id: string; title: string; actions?: ReactNode; children: ReactNode }) {
  const key = `closed.${id}`
  const [open, setOpen] = useState(() => {
    try { return localStorage.getItem(key) !== "1" } catch { return true }
  })
  const toggle = () => {
    try { localStorage.setItem(key, open ? "1" : "0") } catch { /* storage unavailable */ }
    setOpen(!open)
  }
  return (
    <div style={container}>
      <div style={{ ...headerBar, ...(open ? {} : { borderBottom: "none" }) }}>
        <span style={{ display: "flex", alignItems: "center", gap: 10 }}>
          <button style={{ ...button("subtle", "sm"), width: 24, padding: 0, justifyContent: "center" }} onClick={toggle}
            aria-expanded={open} aria-label={`${open ? "Collapse" : "Expand"} ${title}`}>
            {open ? "−" : "+"}
          </button>
          <span style={headerLabel}>{title}</span>
        </span>
        {open && actions}
      </div>
      {open && children}
    </div>
  )
}

const container: CSSProperties = {
  background: "var(--surface)", borderRadius: "var(--radius)", border: "1px solid var(--border-muted)",
  overflow: "hidden", marginBottom: 16,
}
const headerBar: CSSProperties = {
  background: "var(--bg)", borderBottom: "1px solid var(--border-muted)", padding: "10px 16px",
  display: "flex", alignItems: "center", justifyContent: "space-between",
}
const headerLabel: CSSProperties = { fontSize: 12, fontWeight: 600, color: "var(--text)", letterSpacing: "0.3px" }
