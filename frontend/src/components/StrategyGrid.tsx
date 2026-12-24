import { useState, useMemo } from "react"
import type { CSSProperties } from "react"
import type React from "react"
import { useEffectiveSummary } from "../utils/metricsUtils"
import type { DateWindow } from "../utils/metricsUtils"
import { button } from "../utils/ui"
import { formatStrategyName } from "../utils/strategyName"

type SortKey = "strategy_name" | "return" | "volatility" | "sharpe_ratio" | "max_drawdown" | "turnover"

const COLORS = ["#3fb950", "#1f6feb", "#d29922", "#f85149", "#a371f7", "#56d364"]

const TOOLTIPS: Record<string, string> = {
  Return: "Annualized total return over the backtest period.",
  Vol: "Annualized standard deviation of returns. Measures total variability — both up and down.",
  Sharpe: "Annualized excess return divided by annualized volatility. The primary risk-adjusted performance measure — higher is better.",
  "Max DD": "Largest peak-to-trough decline over the backtest. The worst-case loss an investor would have experienced.",
  Turnover: "Average annual portfolio turnover. High turnover increases transaction costs and drag on returns.",
}

interface Props {
  runs: any[]
  onSelect: (run: any) => void
  onRemove?: (run: any) => void
  onRename?: (run: any, name: string) => void
  selectedRunId?: string | null
  pinnedIds: Set<string>
  onPin: (run: any) => void
  onDeploy?: (run: any) => void
  dateWindow: DateWindow | null
}

export default function StrategyGrid({ runs, onSelect, onRemove, onRename, selectedRunId, pinnedIds, onPin, onDeploy, dateWindow }: Props) {
  const [editingId, setEditingId] = useState<string | null>(null)
  const [draftName, setDraftName] = useState("")

  const beginRename = (run: any) => {
    setEditingId(run.run_id)
    setDraftName(run.strategy_name)
  }

  const commitRename = (run: any) => {
    const next = draftName.trim()
    if (next && next !== run.strategy_name) onRename?.(run, next)
    setEditingId(null)
  }
  const [sortKey, setSortKey] = useState<SortKey>("sharpe_ratio")
  const [ascending, setAscending] = useState(false)

  const handleSort = (key: SortKey) => {
    if (sortKey === key) setAscending(!ascending)
    else { setSortKey(key); setAscending(false) }
  }

  // Precompute effective summaries for all runs given current window
  const effectiveSummaries = useEffectiveSummary(runs, dateWindow)
  const sortedRuns = useMemo(() => {
    return [...runs].sort((a, b) => {
      const getSummaryVal = (run: any) => {
        const s = effectiveSummaries[run.run_id]
        if (sortKey === "strategy_name") return run.strategy_name
        return s?.[sortKey] ?? null
      }
      const valA = getSummaryVal(a)
      const valB = getSummaryVal(b)
      if (valA == null) return 1
      if (valB == null) return -1
      if (typeof valA === "string") return ascending ? valA.localeCompare(valB) : valB.localeCompare(valA)
      return ascending ? valA - valB : valB - valA
    })
  }, [runs, sortKey, ascending, effectiveSummaries])

  return (
    <div style={outerContainer}>
      <div style={headerBar}>
        <span style={headerLabel}>Strategy Overview</span>
        {dateWindow && (
          <span style={windowIndicator}>
            {formatDate(dateWindow.start)} – {formatDate(dateWindow.end)}
          </span>
        )}
      </div>
      <div style={innerContainer}>
        <table style={table}>
          <thead>
            <tr style={headerRow}>
              <th style={leftHeader} onClick={() => handleSort("strategy_name")}>Strategy</th>
              <SortHeader label="Return"   k="return"       sortKey={sortKey} ascending={ascending} onSort={handleSort} />
              <SortHeader label="Vol"      k="volatility"   sortKey={sortKey} ascending={ascending} onSort={handleSort} />
              <SortHeader label="Sharpe"   k="sharpe_ratio" sortKey={sortKey} ascending={ascending} onSort={handleSort} />
              <SortHeader label="Max DD"   k="max_drawdown" sortKey={sortKey} ascending={ascending} onSort={handleSort} />
              <SortHeader label="Turnover" k="turnover"     sortKey={sortKey} ascending={ascending} onSort={handleSort} />
              <th style={rightHeader}></th>
            </tr>
          </thead>
          <tbody>
            {sortedRuns.map((run: any) => {
              const s = effectiveSummaries[run.run_id]
              const colorIdx = runs.findIndex((r: any) => r.run_id === run.run_id)
              const isPinned = pinnedIds?.has(run.run_id)
              const isSelected = run.run_id === selectedRunId
              return (
                <tr
                  key={run.run_id}
                  onClick={() => onSelect(run)}
                  style={isSelected ? selectedRow : row}
                  aria-selected={isSelected}
                >
                  <td style={leftCell}>
                    <span style={{ ...colorDot, backgroundColor: COLORS[colorIdx % COLORS.length] }} />
                    {editingId === run.run_id ? (
                      <input
                        autoFocus
                        style={renameInput}
                        value={draftName}
                        onClick={(e) => e.stopPropagation()}
                        onChange={(e) => setDraftName(e.target.value)}
                        onBlur={() => commitRename(run)}
                        onKeyDown={(e) => {
                          if (e.key === "Enter") commitRename(run)
                          if (e.key === "Escape") setEditingId(null)
                        }}
                      />
                    ) : (
                      <span
                        onDoubleClick={(e) => { e.stopPropagation(); beginRename(run) }}
                        title="Double-click to rename"
                      >
                        {formatStrategyName(run.strategy_name)}
                      </span>
                    )}
                    {isPinned && <span style={pinnedBadge}>pinned</span>}
                  </td>
                  <td style={rightCellGreen(s?.return)}>{formatPct(s?.return)}</td>
                  <td style={rightCell}>{formatPct(s?.volatility)}</td>
                  <td style={rightCell}>{formatNumber(s?.sharpe_ratio)}</td>
                  <td style={rightCellRed(s?.max_drawdown)}>{formatPct(s?.max_drawdown)}</td>
                  <td style={rightCell}>{formatTurnover(s?.turnover)}</td>
                  <td style={rightCell}>
                    <button
                      style={isPinned ? unpinBtn : pinBtn}
                      onClick={(e) => { e.stopPropagation(); onPin(run) }}
                    >
                      {isPinned ? "Unpin" : "Pin"}
                    </button>
                    {onRemove && (
                      <button
                        style={removeBtn}
                        title="Remove from results"
                        onClick={(e) => { e.stopPropagation(); onRemove(run) }}
                      >✕</button>
                    )}
                    {onDeploy && run.strategy_config && (
                      <button
                        style={deployBtn}
                        onClick={(e) => { e.stopPropagation(); onDeploy(run) }}
                      >
                        Deploy
                      </button>
                    )}
                  </td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
    </div>
  )
}

function SortHeader({ label, k, sortKey, ascending, onSort }: any) {
  const active = sortKey === k
  return (
    <th style={{ ...rightHeader, color: active ? "var(--text)" : "var(--text-muted)" }} onClick={() => onSort(k)}>
      <MetricTooltip label={label}>
        <span>
          {label}
          {TOOLTIPS[label] && <span style={dotStyle}>?</span>}
          {active && (ascending ? " ↑" : " ↓")}
        </span>
      </MetricTooltip>
    </th>
  )
}

function MetricTooltip({ label, children }: { label: string; children: React.ReactNode }) {
  const [pos, setPos] = useState<{ x: number; y: number } | null>(null)
  const tip = TOOLTIPS[label]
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

function formatDate(d: string): string {
  return new Date(d).toLocaleDateString("en-US", { year: "numeric", month: "short" })
}

function formatPct(v: number | null | undefined) { return v == null ? "-" : (v * 100).toFixed(2) + "%" }
function formatTurnover(v: number | null | undefined) {
  if (v == null) return "-"
  return `${(v).toFixed(2)}x`
}
function formatNumber(v: number | null | undefined) { return v == null ? "-" : v.toFixed(2) }

const outerContainer: CSSProperties = { background: "var(--surface)", borderRadius: "var(--radius)", border: "1px solid var(--border-muted)", overflow: "hidden" }
const headerBar: CSSProperties = { background: "var(--bg)", borderBottom: "1px solid var(--border-muted)", padding: "10px 16px", display: "flex", alignItems: "center", justifyContent: "space-between" }
const headerLabel: CSSProperties = { fontSize: 12, fontWeight: 600, color: "var(--text)", letterSpacing: "0.3px" }
const windowIndicator: CSSProperties = { fontSize: 10, color: "var(--accent)", fontWeight: 500 }
const innerContainer: CSSProperties = { padding: "0" }
const table: CSSProperties = { width: "100%", borderCollapse: "collapse" }
const headerRow: CSSProperties = { borderBottom: "1px solid var(--border-muted)" }
const leftHeader: CSSProperties = { padding: "8px 10px", textAlign: "left", fontSize: 12, fontWeight: 600, color: "var(--text-muted)", cursor: "pointer", userSelect: "none" }
const rightHeader: CSSProperties = { padding: "8px 10px", textAlign: "right", fontSize: 12, fontWeight: 600, cursor: "pointer", userSelect: "none" }
const row: CSSProperties = { borderBottom: "1px solid var(--surface-2)", cursor: "pointer" }
const selectedRow: CSSProperties = {
  ...row,
  background: "rgba(56,139,253,0.10)",
  boxShadow: "inset 2px 0 0 var(--accent)",
}
const leftCell: CSSProperties = { padding: "8px 10px", textAlign: "left", fontSize: 12, display: "flex", alignItems: "flex-start", gap: 6 }
const rightCell: CSSProperties = { padding: "8px 10px", textAlign: "right", fontSize: 12 }
const rightCellGreen = (val: number | null | undefined): CSSProperties => ({
  ...rightCell, color: val != null && val > 0 ? "var(--success)" : "var(--danger)"
})
const rightCellRed = (_: number | null | undefined): CSSProperties => ({
  ...rightCell, color: "var(--danger)"
})
const colorDot: CSSProperties = {
  display: "inline-block", width: 8, height: 8, borderRadius: "50%", flexShrink: 0, marginTop: 3
}
const dotStyle: CSSProperties = {
  display: "inline-flex", alignItems: "center", justifyContent: "center",
  width: 12, height: 12, borderRadius: "50%", background: "var(--border)",
  color: "var(--text-muted)", fontSize: 9, fontWeight: 700, marginLeft: 3, verticalAlign: "middle"
}
const tooltipBox: CSSProperties = {
  position: "fixed", top: "auto", left: "auto",
  width: 230, background: "var(--surface)", border: "1px solid var(--border)",
  borderRadius: "var(--radius)", padding: "10px 12px", fontSize: 12,
  color: "var(--text-muted)", lineHeight: 1.5, zIndex: 9999,
  boxShadow: "0 4px 16px rgba(0,0,0,0.5)", pointerEvents: "none",
  textAlign: "left", fontWeight: 400
}
const pinBtn: CSSProperties = button("subtle", "sm", { padding: "2px 8px" })
const unpinBtn: CSSProperties = {
  ...pinBtn, border: "1px solid var(--accent)", color: "var(--accent)"
}
const renameInput: CSSProperties = {
  background: "var(--bg)", border: "1px solid var(--accent)", borderRadius: "var(--radius-sm)",
  color: "var(--text)", fontSize: 12, padding: "1px 5px", width: 190,
}
const removeBtn: CSSProperties = button("subtle", "sm", { padding: "2px 7px", marginLeft: 4 })
const deployBtn: CSSProperties = button("subtle", "sm", { padding: "2px 8px", marginLeft: 4 })
const pinnedBadge: CSSProperties = {
  fontSize: 9, color: "var(--accent)", border: "1px solid var(--accent)",
  borderRadius: "var(--radius-sm)", padding: "0 4px", marginLeft: 4
}
