import type { CSSProperties } from "react"

interface Props {
  /** lookback_window_key, e.g. "1y" */
  value: string
  /** market_frequency: d, w, m, q or y */
  frequency: string
  /** Window key → number of bars at this frequency (GET /catalog); undefined until the backend answers */
  windows?: Record<string, number>
  startDate: string
  endDate: string
  /** Set when machine learning drives the strategy: its scores need this much more history */
  mlWindows?: { training: string; horizon: string }
  onChange: (key: string) => void
}

const PRESETS = ["1m", "3m", "6m", "1y", "2y", "3y", "5y"]
const FREQUENCY_NAMES: Record<string, string> = { d: "daily", w: "weekly", m: "monthly", q: "quarterly", y: "yearly" }
const UNIT_NAMES: Record<string, string> = { d: "day", w: "week", m: "month", y: "year" }

function parseKey(key: string): { count: number; unit: string } | null {
  const match = /^(\d+)([dwmy])$/.exec(key)
  return match ? { count: Number(match[1]), unit: match[2] } : null
}

function longName(key: string): string {
  const parsed = parseKey(key)
  if (!parsed) return key
  return `${parsed.count} ${UNIT_NAMES[parsed.unit]}${parsed.count === 1 ? "" : "s"}`
}

/** `from` plus a window, in calendar time (holidays and late listings are ignored). */
function addWindow(from: Date | null, key: string): Date | null {
  const parsed = parseKey(key)
  if (!parsed || !from || Number.isNaN(from.getTime())) return null
  const date = new Date(from)
  const { count, unit } = parsed
  if (unit === "d") date.setUTCDate(date.getUTCDate() + Math.ceil(count * 7 / 5))
  if (unit === "w") date.setUTCDate(date.getUTCDate() + count * 7)
  if (unit === "m") date.setUTCMonth(date.getUTCMonth() + count)
  if (unit === "y") date.setUTCFullYear(date.getUTCFullYear() + count)
  return date
}

function monthYear(date: Date): string {
  return date.toLocaleDateString("en-US", { month: "short", year: "numeric", timeZone: "UTC" })
}

/** Trailing estimation window: common tenors as one-click presets, the rest under "Other". */
export default function LookbackSelect({ value, frequency, windows, startDate, endDate, mlWindows, onChange }: Props) {
  // A one-bar window has no variance or trend to estimate, so it isn't offered
  const usable = (key: string) => !windows || windows[key] >= 2
  const presets = PRESETS.filter(usable)
  const others = Object.keys(windows ?? {}).filter(key => usable(key) && !PRESETS.includes(key))
  const isPreset = presets.includes(value)
  const invalid = !!windows && windows[value] === undefined

  const bars = windows?.[value]
  const start = new Date(`${startDate}T00:00:00Z`)
  const end = new Date(`${endDate}T00:00:00Z`)
  const tradingStarts = addWindow(start, value)
  const neverTrades = !!tradingStarts && tradingStarts >= end
  // The model needs a full training window plus the horizon it predicts before its first fit
  const mlStarts = mlWindows ? addWindow(addWindow(start, mlWindows.training), mlWindows.horizon) : null
  const mlIsLater = !!mlStarts && !!tradingStarts && mlStarts > tradingStarts
  const neverScores = mlIsLater && mlStarts >= end
  const frequencyName = FREQUENCY_NAMES[frequency] ?? frequency

  let note = longName(value)
  if (bars !== undefined) note = `${bars.toLocaleString("en-US")} ${frequencyName} bar${bars === 1 ? "" : "s"}`
  if (tradingStarts) {
    note += ` · trading starts ≈ ${monthYear(tradingStarts)}`
  }

  return (
    <div style={wrap}>
      <div role="group" aria-label="Lookback window" style={bar}>
        {presets.map(key => (
          <button key={key} type="button" aria-pressed={key === value} aria-label={longName(key)}
            style={key === value ? activeSegment : segment} onClick={() => onChange(key)}>
            {key.toUpperCase()}
          </button>
        ))}
        {(others.length > 0 || !isPreset) && (
          <select aria-label="Other lookback windows" value={isPreset ? "" : value}
            style={isPreset ? otherSelect : activeOther} onChange={e => onChange(e.target.value)}>
            <option value="" disabled hidden>Other</option>
            {!isPreset && !others.includes(value) && <option value={value}>{value.toUpperCase() || "Not set"}</option>}
            {others.map(key => <option key={key} value={key}>{key.toUpperCase()}</option>)}
          </select>
        )}
      </div>
      {invalid ? (
        <div role="alert" style={{ ...noteStyle, color: "var(--danger)" }}>
          {value ? `"${value}" is not a valid lookback for ${frequencyName} data.` : "No lookback is set."} Pick one above.
        </div>
      ) : neverTrades ? (
        <div role="alert" style={{ ...noteStyle, color: "var(--warning)" }}>
          The lookback is as long as the backtest, so the strategy never trades. Shorten it or widen the dates.
        </div>
      ) : (
        <>
          <div style={noteStyle}>{note}</div>
          {neverScores ? (
            <div role="alert" style={{ ...noteStyle, color: "var(--warning)" }}>
              The backtest is too short to train the ML model, so it would trade on historical means throughout.
              Shorten Training or widen the dates.
            </div>
          ) : mlIsLater && (
            <div style={noteStyle}>
              ML scores start ≈ {monthYear(mlStarts)}; until then it trades on historical mean returns
            </div>
          )}
        </>
      )}
    </div>
  )
}

const wrap: CSSProperties = { display: "flex", flexDirection: "column", gap: 4 }
const bar: CSSProperties = {
  display: "flex", gap: 2, padding: 2, background: "var(--bg)",
  border: "1px solid var(--border)", borderRadius: "var(--radius)",
}
const segment: CSSProperties = {
  flex: "1 1 0", minWidth: 0, height: 24, padding: 0, background: "transparent", border: "none",
  borderRadius: "var(--radius-sm)", color: "var(--text-muted)", fontSize: "var(--fs-sm)", fontWeight: 600,
  fontVariantNumeric: "tabular-nums", cursor: "pointer",
}
const activeSegment: CSSProperties = { ...segment, background: "var(--accent-strong)", color: "#fff" }
const otherSelect: CSSProperties = {
  ...segment, flex: "0 0 84px", padding: "0 4px", background: "var(--bg)",
}
const activeOther: CSSProperties = { ...otherSelect, background: "var(--accent-strong)", color: "#fff" }
const noteStyle: CSSProperties = {
  fontSize: "var(--fs-xs)", color: "var(--text-muted)", lineHeight: 1.4, fontVariantNumeric: "tabular-nums",
}
