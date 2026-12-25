import { useCallback, useEffect, useRef, useState } from "react"
import type { CSSProperties, ReactNode } from "react"
import { button, friendlyError, tableStyles } from "../utils/ui"
import { fetchPortfolio } from "../utils/runLive"
import type { Deployment, PendingOrder, Portfolio, Position, PreviewOutcome, RebalancePreview } from "../utils/runLive"
import { downloadOrdersExcel, downloadPositionsExcel, runDeploymentWithProgress, runRebalanceWithProgress, submitOrders } from "../utils/runLive"
import type { RunProgress } from "../utils/runExperiment"

import MetricTooltip from "./MetricTooltip"

type SortKey = Exclude<keyof Position, "symbol"> | "symbol"   // any Position field
const PAGE_SIZE = 10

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
  "Current Weight": "Market value ÷ equity: this position's share of the strategy, or of the whole account.",
  "Target Weight": "The weight the strategy wanted for this stock at its last rebalance. Pick a strategy at the top to see it.",
  Drift: "Current weight − target weight. Positive means overweight. Prices move weights between rebalances; the next rebalance trades it back toward zero.",
}

// Display Header, Account Summary, Actions, Positions Table, Open Orders
export default function LivePage({ deployRequest, onDeployHandled }: { deployRequest: any, onDeployHandled: () => void }) {
  const [portfolio, setPortfolio] = useState<Portfolio | null>(null)
  const [strategy, setStrategy] = useState("")   // whose portfolio is shown; "" is the whole account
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

  // The picker only moves once the numbers arrive, so a name is never shown over another's positions.
  const load = useCallback(async (name: string) => {
    setLoading(true)
    try {
      setPortfolio(await fetchPortfolio(name))
      setStrategy(name)
      setError(null)
    } catch (e: any) {
      setError(friendlyError(e?.response?.data?.detail ?? e?.message ?? "Could not load the account"))
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => { load("") }, [load])
  const refresh = () => load(strategy)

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

  // Rebalance now: preview a deployed strategy's orders; submitting them uses the same buttons as a deploy.
  const rebalance = async (name: string) => {
    if (!name) return
    setError(null); setNotice(null); setPreview(null)
    try {
      setPreview(await runRebalanceWithProgress(name, setRunProgress))
    } catch (err: any){
      setError(friendlyError(err?.response?.data?.detail ?? err?.message ?? "Rebalance failed"))
    } finally {
      setRunProgress(null)
    }
  }
  const busy = !!runProgress || !!preview || submitting   // one preview at a time

  return (
    <div style={shell}>
        <div style={livePage}>
            <div style={liveHeader}>
                <h1 style={liveTitle}>Live Page</h1>
                <div style={headerControls}>
                    {portfolio && portfolio.deployments.length > 0 && (
                      <select value={strategy} disabled={loading} onChange={e => load(e.target.value)}
                        style={button("secondary", "sm")} aria-label="Portfolio to show">
                        <option value="">Whole account</option>
                        {portfolio.deployments.map(d => <option key={d.name} value={d.name}>{d.name}</option>)}
                      </select>
                    )}
                    {portfolio && <span style={asOf}>as of {new Date(portfolio.as_of).toLocaleString()}</span>}
                    <button style={button("secondary", "sm")} onClick={refresh} disabled={loading}>
                        {loading ? "Refreshing…" : "Refresh"}
                    </button>
                </div>
            </div>
            {portfolio && portfolio.deployments.length > 0 && (
              <DeploymentsTable deployments={portfolio.deployments} busy={busy} onRebalance={rebalance} />
            )}
            {error && <div style={errorBox}>{error}</div>}
            {runProgress && <div style={statusLine}>Computing orders… {Math.round(runProgress.pct)}%</div>}
            {notice && <div style={statusLine}>{notice}</div>}
            {preview && (
              <div style={{ ...statusLine, display: "flex", alignItems: "center", gap: 10 }}>
                <span>
                  {preview.preview.orders.length} orders ready for {preview.preview.strategy_name} (prices as of {preview.preview.as_of})
                </span>
                <button style={button("subtle", "sm")} onClick={() => setShowOrders(v => !v)}>
                  {showOrders ? "Hide orders" : "Show orders"}
                </button>
                <button style={button("subtle", "sm")}
                  onClick={() => downloadOrdersExcel(preview.jobId, preview.preview)
                    .catch((e: any) => setError(friendlyError(e?.message ?? "Download failed")))}>
                  Download Excel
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
            {portfolio && <AccountSummary portfolio={portfolio} title={strategy || "Whole account"} />}
            {portfolio && portfolio.pending_orders.length > 0 && <PendingOrders orders={portfolio.pending_orders} />}
            {portfolio && <PositionSummary key={strategy} portfolio={portfolio} strategy={strategy} />}
        </div>
    </div>
  )
}

/** A titled box with a −/+ button that hides its contents. Closed sections stay closed after a reload. */
function Section({ id, title, actions, children }: { id: string; title: string; actions?: ReactNode; children: ReactNode }) {
  const key = `live.closed.${id}`
  const [open, setOpen] = useState(() => {
    try { return localStorage.getItem(key) !== "1" } catch { return true }
  })
  const toggle = () => {
    try { localStorage.setItem(key, open ? "1" : "0") } catch { /* storage unavailable */ }
    setOpen(!open)
  }
  return (
    <div style={{ ...outerContainer, marginBottom: 16 }}>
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
/** One row per deployment in this account, with its schedule and a Rebalance now button. */
function DeploymentsTable({ deployments, busy, onRebalance }: {
  deployments: Deployment[]; busy: boolean; onRebalance: (name: string) => void
}) {
  const { table, headerRow, leftHeader, rightHeader, leftCell } = tableStyles
  return (
    <Section id="deployments" title={`Deployments (${deployments.length})`}>
      <table style={table}>
        <thead>
          <tr style={headerRow}>
            {["Name", "Status", "Since", "Last rebalance", "Next rebalance", "Schedule"].map(h => <th key={h} style={leftHeader}>{h}</th>)}
            <th style={rightHeader}></th>
          </tr>
        </thead>
        <tbody>
          {deployments.map(d => {
            const days = daysUntil(d.next_rebalance)
            return (
              <tr key={d.name} style={{ ...row, cursor: "default" }}>
                <td style={{ ...leftCell, fontWeight: 600 }} title={`account ${d.account} · config ${d.config_hash ?? "-"} · commit ${d.git_commit ?? "-"}`}>{d.name}</td>
                <td style={leftCell}><span style={statusBadge(d.status)}>{d.status}</span></td>
                <td style={leftCell}>{d.inception_date ?? "-"}</td>
                <td style={leftCell}>{d.last_rebalance ?? "-"}</td>
                <td style={{ ...leftCell, ...(days != null && days <= 0 ? { color: "var(--warning)", fontWeight: 600 } : {}) }}>
                  {d.next_rebalance ?? "-"}
                  {days != null && <span style={asOf}> · {days < 0 ? `${-days}d overdue` : days === 0 ? "due today" : `in ${days}d`}</span>}
                </td>
                <td style={leftCell}>{d.schedule}</td>
                <td style={rightCell}>
                  {days != null && days <= 0 && (
                    <button style={button("primary", "sm")} disabled={busy || d.status !== "active"} onClick={() => onRebalance(d.name)}>
                      Rebalance now
                    </button>
                  )}
                </td>
              </tr>
            )
          })}
        </tbody>
      </table>
    </Section>
  )
}

/** Whole days from today to an ISO date (negative once it has passed), or null. */
const daysUntil = (iso: string | null) => {
  if (!iso) return null
  const today = new Date(); today.setHours(0, 0, 0, 0)
  return Math.round((new Date(`${iso}T00:00:00`).getTime() - today.getTime()) / 86_400_000)
}

const statusBadge = (status: Deployment["status"]): CSSProperties => ({
  fontSize: 11, fontWeight: 600, padding: "2px 8px", borderRadius: 10,
  color: status === "active" ? "var(--success)" : status === "pending" ? "var(--warning)" : "var(--text-muted)",
  border: "1px solid currentColor",
})

function AccountSummary({ portfolio, title }: { portfolio: Portfolio; title: string }) {
  const invested = portfolio.positions.reduce((sum, p) => sum + (p.market_value ?? 0), 0)
  // Today is the account's change since the previous close. Summing the positions' day gains instead
  // would count the overnight move on shares bought today, which the account held as cash.
  const previousEquity = portfolio.last_equity
    ?? portfolio.equity - portfolio.positions.reduce((sum, p) => sum + (p.todays_gain ?? 0), 0)
  const todaysGain = portfolio.equity - previousEquity
  const totalGain = portfolio.positions.reduce((sum, p) => sum + (p.total_gain ?? 0), 0)
  const cards: { label: string; value: string; sub?: string; tone?: number }[] = [
    { label: "Equity", value: dollars(portfolio.equity) },
    { label: "Cash", value: dollars(portfolio.cash), sub: pct(portfolio.equity ? portfolio.cash / portfolio.equity : null) + " of equity" },
    { label: "Invested", value: dollars(invested), sub: `${portfolio.positions.length} positions` },
    { label: "Today", value: signedDollars(todaysGain), sub: pct(previousEquity ? todaysGain / previousEquity : null), tone: todaysGain },
    { label: "Unrealized gain", value: signedDollars(totalGain), tone: totalGain },
  ]
  return (
    <Section id="summary" title={title}>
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
    </Section>
  )
}

/** Orders sent to the broker that haven't finished, such as those waiting for the next open. */
function PendingOrders({ orders }: { orders: PendingOrder[] }) {
  const { table, headerRow, leftHeader, rightHeader, row, leftCell, rightCell } = tableStyles
  return (
    <Section id="pending" title={`Pending orders (${orders.length})`}>
      <div style={{ maxHeight: 360, overflowY: "auto" }}>
        <table style={table}>
          <thead>
            <tr style={headerRow}>
              <th style={leftHeader}>Side</th>
              <th style={leftHeader}>Symbol</th>
              <th style={rightHeader}>Quantity</th>
              <th style={rightHeader}>Filled</th>
              <th style={leftHeader}>Status</th>
            </tr>
          </thead>
          <tbody>
            {orders.map((o, i) => (
              <tr key={i} style={row}>
                <td style={{ ...leftCell, color: o.side === "buy" ? "var(--success)" : "var(--danger)" }}>{o.side.toUpperCase()}</td>
                <td style={leftCell}>{o.symbol}</td>
                <td style={rightCell}>{o.quantity.toFixed(4)}</td>
                <td style={rightCell}>{o.filled_quantity.toFixed(4)}</td>
                <td style={leftCell}>{o.status.replaceAll("_", " ")}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Section>
  )
}

/** One row per holding, 10 to a page, sortable by any column (largest position first by default). */
function PositionSummary({ portfolio, strategy }: { portfolio: Portfolio; strategy: string }) {
  const [sortKey, setSortKey] = useState<SortKey>("market_value")
  const [ascending, setAscending] = useState(false)
  const [page, setPage] = useState(0)
  const [downloading, setDownloading] = useState(false)
  const handleSort = (key: SortKey) => {
    if (sortKey === key) setAscending(!ascending)
    else { setSortKey(key); setAscending(key === "symbol") }
    setPage(0)
  }

  const sorted = [...portfolio.positions].sort((a, b) => {
    const x = a[sortKey], y = b[sortKey]
    if (x == null) return 1                // blanks last, whichever direction
    if (y == null) return -1
    const order = typeof x === "string" ? x.localeCompare(String(y)) : (x as number) - (y as number)
    return ascending ? order : -order
  })
  const pages = Math.max(1, Math.ceil(sorted.length / PAGE_SIZE))
  const current = Math.min(page, pages - 1)          // a refresh can shrink the list
  const rows = sorted.slice(current * PAGE_SIZE, (current + 1) * PAGE_SIZE)
  const first = sorted.length ? current * PAGE_SIZE + 1 : 0

  const columns: { label: string; k: SortKey; show: (p: Position) => string; tone?: (p: Position) => number | null }[] = [
    { label: "Quantity",        k: "quantity",          show: p => shares(p.quantity) },
    { label: "Last Price",      k: "last_price",        show: p => price(p.last_price) },
    { label: "Market Value",    k: "market_value",      show: p => money(p.market_value) },
    { label: "Current Weight",  k: "weight",            show: p => pct(p.weight) },
    { label: "Todays Change %", k: "todays_change_pct", show: p => pct(p.todays_change_pct), tone: p => p.todays_change_pct },
    { label: "Todays Gain $",   k: "todays_gain",       show: p => signedMoney(p.todays_gain), tone: p => p.todays_gain },
    { label: "Total Gain",      k: "total_gain",        show: p => signedMoney(p.total_gain), tone: p => p.total_gain },
    { label: "Total Gain %",    k: "total_gain_pct",    show: p => pct(p.total_gain_pct), tone: p => p.total_gain_pct },
    { label: "Average Cost",    k: "average_cost",      show: p => price(p.average_cost) },
    { label: "Cost Basis",      k: "cost_basis",        show: p => money(p.cost_basis) },
    { label: "Target Weight",   k: "target_weight",     show: p => pct(p.target_weight) },
    { label: "Drift",           k: "drift",             show: p => pct(p.drift), tone: p => p.drift },
  ]

  return (
    <Section id="positions" title={`Positions (${sorted.length})`} actions={
        <span style={pager}>
          <button style={button("subtle", "sm")} disabled={downloading || sorted.length === 0}
            onClick={() => { setDownloading(true); downloadPositionsExcel(strategy).catch(() => alert("Download failed")).finally(() => setDownloading(false)) }}>
            {downloading ? "Downloading…" : "Download Excel"}
          </button>
        {sorted.length > PAGE_SIZE && (
          <span style={pager}>
            {first}–{first + rows.length - 1} of {sorted.length}
            <button style={button("subtle", "sm")} onClick={() => setPage(current - 1)} disabled={current === 0} aria-label="Previous page">‹</button>
            <button style={button("subtle", "sm")} onClick={() => setPage(current + 1)} disabled={current >= pages - 1} aria-label="Next page">›</button>
          </span>
        )}
        </span>
    }>
      <div style={{ ...innerContainer, overflowX: "auto" }}>
        <table style={table}>
          <thead>
            <tr style={headerRow}>
              <th style={leftHeader} onClick={() => handleSort("symbol")}>
                Symbol{sortKey === "symbol" && (ascending ? " ↑" : " ↓")}
              </th>
              {columns.map(c => (
                <SortHeader key={c.k} label={c.label} k={c.k} sortKey={sortKey} ascending={ascending} onSort={handleSort} />
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.length === 0 && (
              <tr><td style={{ ...tableStyles.leftCell, color: "var(--text-muted)" }} colSpan={columns.length + 1}>No positions</td></tr>
            )}
            {rows.map(p => (
              <tr key={p.symbol} style={{ ...row, cursor: "default" }}>
                <td style={{ ...tableStyles.leftCell, fontWeight: 600 }}>{p.symbol}</td>
                {columns.map(c => {
                  const tone = c.tone?.(p)
                  return (
                    <td key={c.k} style={{ ...rightCell, whiteSpace: "nowrap", ...(c.tone ? { color: toneColor(tone ?? undefined) } : {}) }}>
                      {c.show(p)}
                    </td>
                  )
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Section>
  )
}

const money = (v: number | null) => v == null ? "-" : v.toLocaleString(undefined, { style: "currency", currency: "USD", maximumFractionDigits: 0 })
const signedMoney = (v: number | null) => v == null ? "-" : (v > 0 ? "+" : "") + money(v)
const price = (v: number | null) => v == null ? "-" : v.toLocaleString(undefined, { style: "currency", currency: "USD", minimumFractionDigits: 2, maximumFractionDigits: 2 })
const shares = (v: number) => v.toLocaleString(undefined, { maximumFractionDigits: 4 })
const pager: CSSProperties = { display: "flex", alignItems: "center", gap: 6, fontSize: 11, color: "var(--text-muted)" }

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
