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

/** Backend errors arrive as "FileNotFoundError: CSV file not found: x". Users need the
 *  message, not the Python exception class. */
export function friendlyError(message: string): string {
  return message.replace(/^[A-Za-z_.]*(Error|Exception|Warning): /, "")
}
