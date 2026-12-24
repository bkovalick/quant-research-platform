import { useCallback, useEffect, useState } from "react"
import type { CSSProperties } from "react"
import { button, friendlyError } from "../utils/ui"
// import { formatStrategyName } from "../utils/strategyName"
import { fetchPortfolio } from "../utils/runLive"
import type { Portfolio, Position } from "../utils/runLive"


// Display Header, Account Summary, Actions, Positions Table, Open Orders
export default function LivePage() {
  const [portfolio, setPortfolio] = useState<Portfolio | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(false)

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
            {portfolio && <AccountSummary portfolio={portfolio} />}
        </div>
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
    <div style={summaryRow}>
      {cards.map(c => (
        <div key={c.label} style={summaryCard}>
          <div style={cardLabel}>{c.label}</div>
          <div style={{ ...cardValue, color: toneColor(c.tone) }}>{c.value}</div>
          {c.sub && <div style={cardSub}>{c.sub}</div>}
        </div>
      ))}
    </div>
  )
}

const dollars = (v: number) => v.toLocaleString(undefined, { style: "currency", currency: "USD", maximumFractionDigits: 0 })
const signedDollars = (v: number) => (v > 0 ? "+" : "") + dollars(v)
const pct = (v: number | null) => v == null ? "-" : `${(v * 100).toFixed(2)}%`
const toneColor = (v?: number) => v == null || v === 0 ? "var(--text)" : v > 0 ? "var(--success)" : "var(--danger)"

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