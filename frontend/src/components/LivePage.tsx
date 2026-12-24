import { useCallback, useEffect, useRef, useState } from "react"
import type { CSSProperties } from "react"
import { button, friendlyError, tableStyles } from "../utils/ui"
import { fetchPortfolio } from "../utils/runLive"
import type { Portfolio, PreviewOutcome, RebalancePreview } from "../utils/runLive"
import { runDeploymentWithProgress, submitOrders } from "../utils/runLive"
import type { RunProgress } from "../utils/runExperiment"

import MetricTooltip from "./MetricTooltip"

type SortKey = "symbol" | "quantity" | "average_cost" | "last_price" | "market_value" | "cost_basis" | "total_gain" | "total_gain_percent" | "todays_gain" | "todays_change_percent" | "current_weight" | "target_weight" | "drift"

const TOOLTIPS: Record<string, string> = {
  Quantity: "Shares held. Can be fractional; negative for a short position.",
  "Average Cost": "Average price paid per share across all buys, as reported by the broker.",
  "Last Price": "Most recent trade price from the broker. Outside market hours this is the last close.",
  "Previous Close": "Yesterday's closing price. The starting point for today's change.",
  "Market Value": "Quantity × last price: what the position is worth now.",
  "Cost Basis": "Quantity × average cost: what was paid for the shares still held.",
  "Total Gain": "Market value − cost basis. Unrealized: nothing is taxed or locked in until shares are sold.",
  "Total Gain %": "Total gain as a percentage of cost basis.",
  "Todays Gain $": "Quantity × (last price − previous close). Change in the position's value since yesterday's close.",
  "Todays Change %": "Last price ÷ previous close − 1. The stock's move today, independent of position size.",
  "Current Weight": "Market value ÷ account equity: this position's share of the account.",
  "Target Weight": "The weight the deployed strategy wants for this stock at its last rebalance. Empty until a strategy is deployed to this account.",
  Drift: "Current weight − target weight. Positive means overweight. Prices move weights between rebalances; the next rebalance trades it back toward zero.",
}

// Display Header, Account Summary, Actions, Positions Table, Open Orders
export default function LivePage({ deployRequest, onDeployHandled }: { deployRequest: any, onDeployHandled: () => void }) {
  const [portfolio, setPortfolio] = useState<Portfolio | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(false)
  const [runProgress, setRunProgress] = useState<RunProgress | null>(null)
  const [preview, setPreview] = useState<PreviewOutcome | null>(null)
  const [submitting, setSubmitting] = useState(false)
  const [notice, setNotice] = useState<string | null>(null)
  const [showOrders, setShowOrders] = useState(false)
  const handledRequest = useRef<unknown>(null)

  // A Deploy click on Results arrives as deployRequest: start its preview once, then clear the
  // request so coming back to this page doesn't start another.
  useEffect(() => {
    // StrictMode runs effects twice in development: without this, one click starts two deploy jobs.
    if (!deployRequest || handledRequest.current === deployRequest) return
    handledRequest.current = deployRequest
    onDeployHandled()
    setError(null)
    setNotice(null)
    setPreview(null)
    runDeploymentWithProgress(deployRequest, setRunProgress)
      .then(setPreview)
      .catch((err: any) => setError(friendlyError(err?.response?.data?.detail ?? err?.message ?? "Deploy failed")))
      .finally(() => setRunProgress(null))
  }, [deployRequest])   // eslint-disable-line react-hooks/exhaustive-deps -- onDeployHandled is a new function every render

  const refresh = useCallback(async () => {
    setLoading(true)
    try {
      setPortfolio(await fetchPortfolio())
      setError(null)
    } catch (e: any) {
      setError(friendlyError(e?.response?.data?.detail ?? e?.message ?? "Could not load the account"))
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => { refresh() }, [refresh])

  // Send the previewed orders. The backend sends the orders it computed for this job, not a list
  // from here, and refuses a second submit or a preview from an earlier day.
  const submit = async () => {
    if (!preview) return
    setSubmitting(true)
    setError(null)
    try {
      const acks = await submitOrders(preview.jobId)
      setPreview(null)
      setNotice(`${acks.length} orders sent to the broker. Outside market hours they fill at the next open.`)
      refresh()
    } catch (e: any) {
      setError(friendlyError(e?.response?.data?.detail ?? e?.message ?? "Submit failed"))
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div style={shell}>
        <div style={livePage}>
            <div style={liveHeader}>
                <h1 style={liveTitle}>Live Page</h1>
                <div style={headerControls}>
                    {portfolio && <span style={asOf}>as of {new Date(portfolio.as_of).toLocaleString()}</span>}
                    <button style={button("secondary", "sm")} onClick={refresh} disabled={loading}>
                        {loading ? "Refreshing…" : "Refresh"}
                    </button>
                </div>
            </div>
            {error && <div style={errorBox}>{error}</div>}
            {runProgress && <div style={statusLine}>Computing deploy orders… {Math.round(runProgress.pct)}%</div>}
            {notice && <div style={statusLine}>{notice}</div>}
            {preview && (
              <div style={{ ...statusLine, display: "flex", alignItems: "center", gap: 10 }}>
                <span>
                  {preview.preview.orders.length} orders ready for {preview.preview.strategy_name} (prices as of {preview.preview.as_of})
                </span>
                <button style={button("subtle", "sm")} onClick={() => setShowOrders(v => !v)}>
                  {showOrders ? "Hide orders" : "Show orders"}
                </button>
                <button style={button("subtle", "sm")} onClick={() => setPreview(null)} disabled={submitting}>
                  Cancel
                </button>
                <button style={button("primary", "sm")} onClick={submit} disabled={submitting || preview.preview.orders.length === 0}>
                  {submitting ? "Submitting…" : `Submit ${preview.preview.orders.length} orders`}
                </button>
              </div>
            )}
            {preview && showOrders && <OrdersPreview preview={preview.preview} />}
            {portfolio && <AccountSummary portfolio={portfolio} />}
            {portfolio && <PositionSummary portfolio={portfolio} />}
        </div>
    </div>
  )
}

/** The previewed orders, sells first as they will be sent, with each name's target weight. */
function OrdersPreview({ preview }: { preview: RebalancePreview }) {
  const { table, headerRow, leftHeader, rightHeader, row, leftCell, rightCell } = tableStyles
  const total = (side: string) => preview.orders.filter(o => o.side === side).reduce((s, o) => s + (o.estimated_value ?? 0), 0)
  return (
    <div style={{ ...summaryCard, padding: 0, marginBottom: 16, maxHeight: 360, overflowY: "auto" }}>
      <div style={{ ...cardSub, padding: "8px 10px" }}>
        Buys {dollars(total("buy"))} · Sells {dollars(total("sell"))} · Account equity {dollars(preview.equity)}.
        Values use the {preview.as_of} close; market orders fill at the next open.
      </div>
      <table style={table}>
        <thead>
          <tr style={headerRow}>
            <th style={leftHeader}>Side</th>
            <th style={leftHeader}>Symbol</th>
            <th style={rightHeader}>Quantity</th>
            <th style={rightHeader}>Est. value</th>
            <th style={rightHeader}>Target weight</th>
          </tr>
        </thead>
        <tbody>
          {preview.orders.map(o => (
            <tr key={o.symbol} style={row}>
              <td style={{ ...leftCell, color: o.side === "buy" ? "var(--success)" : "var(--danger)" }}>{o.side.toUpperCase()}</td>
              <td style={leftCell}>{o.symbol}</td>
              <td style={rightCell}>{o.quantity.toFixed(4)}</td>
              <td style={rightCell}>{o.estimated_value == null ? "-" : dollars(o.estimated_value)}</td>
              <td style={rightCell}>{pct(preview.target_weights[o.symbol] ?? 0)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

/** Account totals across the top of the Live page: one card per figure. */
function AccountSummary({ portfolio }: { portfolio: Portfolio }) {
  const invested = portfolio.positions.reduce((sum, p) => sum + (p.market_value ?? 0), 0)
  const todaysGain = portfolio.positions.reduce((sum, p) => sum + (p.todays_gain ?? 0), 0)
  const totalGain = portfolio.positions.reduce((sum, p) => sum + (p.total_gain ?? 0), 0)
  const previousEquity = portfolio.equity - todaysGain
  const cards: { label: string; value: string; sub?: string; tone?: number }[] = [
    { label: "Equity", value: dollars(portfolio.equity) },
    { label: "Cash", value: dollars(portfolio.cash), sub: pct(portfolio.equity ? portfolio.cash / portfolio.equity : null) + " of equity" },
    { label: "Invested", value: dollars(invested), sub: `${portfolio.positions.length} positions` },
    { label: "Today", value: signedDollars(todaysGain), sub: pct(previousEquity ? todaysGain / previousEquity : null), tone: todaysGain },
    { label: "Unrealized gain", value: signedDollars(totalGain), tone: totalGain },
  ]
  return (
    <div style={outerContainer}>
      <div style={headerBar}>
        <span style={headerLabel}>Account Summary</span>
      </div>
      <div style={innerContainer}>
        <div style={summaryRow}>
          {cards.map(c => (
            <div key={c.label} style={summaryCard}>
              <div style={cardLabel}>{c.label}</div>
              <div style={{ ...cardValue, color: toneColor(c.tone) }}>{c.value}</div>
              {c.sub && <div style={cardSub}>{c.sub}</div>}
            </div>
          ))}
        </div>
      </div>
    </div>
  )
}

function PositionSummary({ portfolio }: { portfolio: Portfolio }) {
  const [sortKey, setSortKey] = useState<SortKey>("symbol")
  const [ascending, setAscending] = useState(false)  
  const handleSort = (key: SortKey) => {
    if (sortKey === key) setAscending(!ascending)
    else { setSortKey(key); setAscending(false) }
  }  
  const positions = portfolio.positions
  return (
    <div style={outerContainer}>
      <div style={headerBar}>
        <span style={headerLabel}>Live Positions</span>
      </div>
      <div style={innerContainer}>
        <table style={table}>
          <thead>
            <tr style={headerRow}>
              <th style={leftHeader} onClick={() => handleSort("symbol")}>Symbol</th>
              <SortHeader label="Symbol"          k="symbol"                sortKey={sortKey} ascending={ascending} onSort={handleSort} />
              <SortHeader label="Quantity"        k="quantity"              sortKey={sortKey} ascending={ascending} onSort={handleSort} />
              <SortHeader label="Average Cost"    k="average_cost"          sortKey={sortKey} ascending={ascending} onSort={handleSort} />
              <SortHeader label="Last Price"      k="last_price"            sortKey={sortKey} ascending={ascending} onSort={handleSort} />
              <SortHeader label="Previous Close"  k="previous_close"        sortKey={sortKey} ascending={ascending} onSort={handleSort} />
              <SortHeader label="Market Value"    k="market_value"          sortKey={sortKey} ascending={ascending} onSort={handleSort} />
              <SortHeader label="Cost Basis"      k="cost_basis"            sortKey={sortKey} ascending={ascending} onSort={handleSort} />
              <SortHeader label="Total Gain"      k="total_gain"            sortKey={sortKey} ascending={ascending} onSort={handleSort} />
              <SortHeader label="Total Gain %"    k="total_gain_percent"    sortKey={sortKey} ascending={ascending} onSort={handleSort} />
              <SortHeader label="Todays Gain $"   k="todays_gain"           sortKey={sortKey} ascending={ascending} onSort={handleSort} />
              <SortHeader label="Todays Change %" k="todays_change_percent" sortKey={sortKey} ascending={ascending} onSort={handleSort} />
              <SortHeader label="Current Weight"  k="current_weight"        sortKey={sortKey} ascending={ascending} onSort={handleSort} />
              <SortHeader label="Target Weight"   k="target_weight"         sortKey={sortKey} ascending={ascending} onSort={handleSort} />
              <SortHeader label="Drift"           k="drift"                 sortKey={sortKey} ascending={ascending} onSort={handleSort} />
              <th style={rightHeader}></th>
            </tr>
          </thead>
          <tbody>
            {positions.map((pos: any) => (
              <tr key={pos.symbol}>
                <td style={leftCell}>{pos.symbol}</td>
                <td style={rightCell}>{pos.quantity}</td>
                <td style={rightCell}>{pos.average_cost}</td>
                <td style={rightCell}>{pos.last_price}</td>
                <td style={rightCell}>{pos.previous_close}</td>
                <td style={rightCell}>{pos.market_value}</td>
                <td style={rightCell}>{pos.cost_basis}</td>
                <td style={rightCell}>{pos.total_gain}</td>
                <td style={rightCell}>{pos.total_gain_percent}</td>
                <td style={rightCell}>{pos.todays_gain}</td>
                <td style={rightCell}>{pos.todays_change_percent}</td>
                <td style={rightCell}>{pos.current_weight}</td>
                <td style={rightCell}>{pos.target_weight}</td>
                <td style={rightCell}>{pos.drift}</td>
                <td style={rightCell}></td>
              </tr>
            ))}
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

const dollars = (v: number) => v.toLocaleString(undefined, { style: "currency", currency: "USD", maximumFractionDigits: 0 })
const signedDollars = (v: number) => (v > 0 ? "+" : "") + dollars(v)
const pct = (v: number | null) => v == null ? "-" : `${(v * 100).toFixed(2)}%`
const toneColor = (v?: number) => v == null || v === 0 ? "var(--text)" : v > 0 ? "var(--success)" : "var(--danger)"

const statusLine: CSSProperties = { fontSize: 12, color: "var(--text-muted)", marginBottom: 12 }
const asOf: CSSProperties = { fontSize: 11, color: "var(--text-muted)" }
const errorBox: CSSProperties = {
  border: "1px solid var(--danger-border)", color: "var(--danger)", borderRadius: "var(--radius)",
  padding: "8px 12px", fontSize: 12, marginBottom: 12,
}
const summaryRow: CSSProperties = { display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(150px, 1fr))", gap: 10, marginBottom: 16 }
const summaryCard: CSSProperties = {
  background: "var(--surface)", border: "1px solid var(--border-muted)", borderRadius: "var(--radius)", padding: "10px 14px",
}
const cardLabel: CSSProperties = { fontSize: 11, color: "var(--text-muted)", marginBottom: 4 }
const cardValue: CSSProperties = { fontSize: 18, fontWeight: 600 }
const cardSub: CSSProperties = { fontSize: 11, color: "var(--text-muted)", marginTop: 2 }

const shell: CSSProperties = {
  display: "flex",
  minHeight: "100vh",
  background: "var(--bg)",
  color: "var(--text)",
  fontFamily: "-apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif",
}
const livePage: CSSProperties = { flex: 1, minWidth: 0, padding: "16px 20px" }
const liveHeader: CSSProperties = {
  display: "flex", alignItems: "center", justifyContent: "space-between",
  marginBottom: 12, gap: 16,
}
const liveTitle: CSSProperties = {
  fontSize: 16, fontWeight: 600, color: "var(--text)", margin: 0, letterSpacing: "0.2px",
}
const headerControls: CSSProperties = {
  display: "flex", alignItems: "center", gap: 14,
}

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
const dotStyle: CSSProperties = {
  display: "inline-flex", alignItems: "center", justifyContent: "center",
  width: 12, height: 12, borderRadius: "50%", background: "var(--border)",
  color: "var(--text-muted)", fontSize: 9, fontWeight: 700, marginLeft: 3, verticalAlign: "middle"
}
const outerContainer: CSSProperties = { background: "var(--surface)", borderRadius: "var(--radius)", border: "1px solid var(--border-muted)", overflow: "hidden" }
const innerContainer: CSSProperties = { padding: "0" }
const headerBar: CSSProperties = { background: "var(--bg)", borderBottom: "1px solid var(--border-muted)", padding: "10px 16px", display: "flex", alignItems: "center", justifyContent: "space-between" }
const headerLabel: CSSProperties = { fontSize: 12, fontWeight: 600, color: "var(--text)", letterSpacing: "0.3px" }
const { rightCell } = tableStyles
const leftCell: CSSProperties = { ...tableStyles.leftCell, display: "flex", alignItems: "flex-start", gap: 6 }