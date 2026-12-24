import type { CSSProperties } from "react"

/** The app's button styles. Pick a variant and a size; don't write new button styles inline.
 *  primary: the one main action in a view. secondary: everyday actions.
 *  subtle: low-emphasis actions next to content. danger: removes something. */
type Variant = "primary" | "secondary" | "subtle" | "danger"
type Size = "sm" | "md" | "lg"

const base: CSSProperties = {
  display: "inline-flex",
  alignItems: "center",
  justifyContent: "center",
  gap: 6,
  borderRadius: "var(--radius)",
  fontWeight: 600,
  lineHeight: 1.2,
  whiteSpace: "nowrap",
  cursor: "pointer",
}

const variants: Record<Variant, CSSProperties> = {
  primary: { background: "var(--success-strong)", border: "1px solid var(--success-strong)", color: "#fff" },
  secondary: { background: "var(--surface-2)", border: "1px solid var(--border)", color: "var(--text)" },
  subtle: { background: "transparent", border: "1px solid var(--border)", color: "var(--text-muted)" },
  danger: { background: "transparent", border: "1px solid var(--danger-border)", color: "var(--danger)" },
}

const sizes: Record<Size, CSSProperties> = {
  sm: { padding: "3px 9px", fontSize: "var(--fs-xs)" },
  md: { padding: "6px 12px", fontSize: "var(--fs-sm)" },
  lg: { padding: "9px 14px", fontSize: "var(--fs-md)" },
}

export function button(variant: Variant = "secondary", size: Size = "md", extra?: CSSProperties): CSSProperties {
  return { ...base, ...variants[variant], ...sizes[size], ...extra }
}

/** The app's data-table styles: plain, non-interactive cells. Numbers go in right-aligned cells.
 *  A table that sorts or selects rows spreads these and adds its own cursor or highlight. */
export const tableStyles = {
  table: { width: "100%", borderCollapse: "collapse" },
  headerRow: { borderBottom: "1px solid var(--border-muted)" },
  leftHeader: { padding: "8px 10px", textAlign: "left", fontSize: 12, fontWeight: 600, color: "var(--text-muted)" },
  rightHeader: { padding: "8px 10px", textAlign: "right", fontSize: 12, fontWeight: 600, color: "var(--text-muted)" },
  row: { borderBottom: "1px solid var(--surface-2)" },
  leftCell: { padding: "8px 10px", textAlign: "left", fontSize: 12 },
  rightCell: { padding: "8px 10px", textAlign: "right", fontSize: 12 },
} satisfies Record<string, CSSProperties>

/** Backend errors arrive as "FileNotFoundError: CSV file not found: x". Users need the
 *  message, not the Python exception class. */
export function friendlyError(message: string): string {
  return message.replace(/^[A-Za-z_.]*(Error|Exception|Warning): /, "")
}
