import { useMemo } from "react"
import type { CSSProperties } from "react"
import {
  ResponsiveContainer, BarChart, Bar, Cell, XAxis, YAxis,
  LineChart, Line, ReferenceLine, Tooltip,
} from "recharts"
import { deserializeToArray, getCachedIcSeries, useEffectiveSummary } from "../utils/metricsUtils"
import type { DateWindow } from "../utils/metricsUtils"
import { formatStrategyName } from "../utils/strategyName"

/**
 * Statistical Evidence — the section that turns a backtest viewer into a
 * research instrument. Three tiers, in the order a researcher asks:
 *
 *   1. Performance  — what happened
 *   2. Attribution  — why (factor regression; the alpha verdict)
 *   3. Robustness   — whether to believe it (rolling alpha, IC)
 *
 * Where the data lives on a run (StrategyRun.to_dict() in the backend):
 *
 *   run.result.summary          performance metrics; recomputed when a date window is set
 *   run.result.series           performance over time; rolling_alpha is the annualized
 *                               1-year Jensen's alpha against the benchmark
 *   run.monitoring_stats        the source of truth for statistical tests:
 *     regression_summary = {
 *       model: "FF5 + MOM",
 *       cov_type: "HAC (Newey-West, 7 lags)",
 *       periods_per_year: 252, n_obs: 1752, r_squared: 0.821,
 *       alpha: { coef: 0.000096, annualized: 0.024, t_stat: 0.88, p_value: 0.379 },  // coef is per period
 *       factors: [{ name: "Mkt-RF", beta: 0.98, t_stat: 56.5, p_value: 0.0 }, ...],
 *     }
 *     ic_statistics.spearman    IC per date; absent when the strategy has no cross-sectional signal
 *     ic_summary = { mean_ic, t_statistic, p_value, hit_rate, n_observations, ... }
 *
 * New statistical tests belong in monitoring_stats.
 */

interface Props {
  run: any | null
  dateWindow: DateWindow | null
}

const MONO: CSSProperties = {
  fontFamily: "ui-monospace, 'SF Mono', 'JetBrains Mono', Menlo, monospace",
  fontVariantNumeric: "tabular-nums",
}

export default function StatisticalEvidence({ run, dateWindow }: Props) {
  const runList = useMemo(() => run ? [run] : [], [run]) 
  const effectiveSummaries = useEffectiveSummary(runList, dateWindow)
  if (!run) {
    return (
      <section style={container}>
        <SectionHeader />
        <EmptyState line="Select a strategy in the overview table to see its evidence." />
      </section>
    )
  }
  const summary = effectiveSummaries[run.run_id]
  const regression = run.monitoring_stats?.regression_summary
  const rollingAlpha = deserializeToArray(run.result?.series?.rolling_alpha)
    .filter(p => p.value != null)
    .map(p => ({ date: p.date, alpha: p.value }))

  return (
    <section style={container}>
      <SectionHeader strategy={run.strategy_name} />

      {/* ---- Tier 1: Performance — what happened ---- */}
      <Tier n={1} name="Performance" question="what happened">
        <PerformanceStrip summary={summary} />
      </Tier>

      {/* ---- Tier 2: Attribution — why ---- */}
      <Tier n={2} name="Attribution" question="why">
        {regression
          ? <FactorRegression reg={regression} />
          : <EmptyState line="Factor regression not available for this run. It needs the Fama-French factor data, which could not be loaded when the run finished (see the backend log). Run the strategy again once the data source is reachable." />}
      </Tier>

      {/* ---- Tier 3: Robustness — whether to believe it ---- */}
      <Tier n={3} name="Robustness" question="whether to believe it">
        {rollingAlpha.length > 0
          ? <RollingAlpha data={rollingAlpha} />
          : <EmptyCard title="Rolling alpha"
              line="Rolling alpha not available — it needs at least a year of returns and a benchmark." />}
        <IcPanel run={run} />
      </Tier>
    </section>
  )
}

/* ================= Tier scaffolding ================= */

function SectionHeader({ strategy }: { strategy?: string }) {
  return (
    <div style={headerBar}>
      <span style={headerLabel}>Statistical Evidence</span>
      {strategy && <span style={headerStrategy}>{formatName(strategy)}</span>}
    </div>
  )
}

function Tier({ n, name, question, children }: {
  n: number; name: string; question: string; children: React.ReactNode
}) {
  return (
    <div style={tier}>
      <div style={tierEyebrow}>
        <span style={tierNum}>{n}</span>
        <span style={tierName}>{name}</span>
        <span style={tierQuestion}>— {question}</span>
      </div>
      {children}
    </div>
  )
}

/* ================= Tier 1: performance strip ================= */

const STRIP_METRICS: { key: string; label: string; fmt: (v: number) => string }[] = [
  { key: "return",            label: "Return",   fmt: v => (v * 100).toFixed(1) + "%" },
  { key: "volatility",        label: "Vol",      fmt: v => (v * 100).toFixed(1) + "%" },
  { key: "sharpe_ratio",      label: "Sharpe",   fmt: v => v.toFixed(2) },
  { key: "max_drawdown",      label: "Max DD",   fmt: v => (v * 100).toFixed(1) + "%" },
  { key: "information_ratio", label: "IR",       fmt: v => v.toFixed(2) },
  { key: "turnover",          label: "Turnover", fmt: v => v.toFixed(2) + "x" },
]

function PerformanceStrip({ summary }: { summary: any }) {
  return (
    <div style={strip}>
      {STRIP_METRICS.map(m => {
        const v = summary?.[m.key]
        return (
          <div key={m.key} style={stripCell}>
            <div style={stripLabel}>{m.label}</div>
            <div style={{ ...stripValue, ...MONO }}>{v == null ? "—" : m.fmt(v)}</div>
          </div>
        )
      })}
      <div style={{ ...stripCell, borderRight: "none", flex: 1.6 }}>
        <div style={stripLabel}>Depth</div>
        <div style={stripNote}>Risk, tail, and drawdown detail in the analysis panel above.</div>
      </div>
    </div>
  )
}

/* ================= Tier 2: factor regression + verdict ================= */

function stars(p: number): string {
  if (p < 0.01) return "***"
  if (p < 0.05) return "**"
  if (p < 0.10) return "*"
  return ""
}

const PERIOD_LABELS: Record<number, string> = { 252: "day", 52: "week", 12: "month", 4: "quarter" }

function FactorRegression({ reg }: { reg: any }) {
  const alpha = reg.alpha ?? {}
  const factors: any[] = reg.factors ?? []
  const periodsPerYear: number = reg.periods_per_year ?? 252
  const periodLabel = PERIOD_LABELS[periodsPerYear] ?? "period"
  const annualizedAlpha: number | null =
    alpha.annualized ?? (alpha.coef != null ? alpha.coef * periodsPerYear : null)
  const annualizedAlphaBp = annualizedAlpha != null ? annualizedAlpha * 10000 : null
  const perPeriodBp = alpha.coef != null ? alpha.coef * 10000 : null

  const verdict = useMemo(() => {
    if (alpha.t_stat == null) return null
    const t = alpha.t_stat
    if (t >= 2)  return { tone: "#3fb950", text: "alpha is positive and statistically significant after factor controls." }
    if (t <= -2) return { tone: "#f85149", text: "alpha is negative and statistically significant — the machinery is destroying value relative to its factor exposures." }
    return { tone: "#d29922", text: "not distinguishable from zero — the return is explained by factor exposure, not by the signal." }
  }, [alpha.t_stat])

  return (
    <div>
      <div style={regGrid}>
        {/* table */}
        <div style={regTableWrap}>
          <div style={regMeta}>
            <span>{reg.model ?? "Factor model"}</span>
            <span>{reg.cov_type ?? ""}</span>
            <span style={MONO}>R² {reg.r_squared != null ? reg.r_squared.toFixed(3) : "—"}</span>
            {reg.n_obs != null && <span style={MONO}>n = {reg.n_obs} {periodLabel}s</span>}
          </div>
          <table style={regTable}>
            <thead>
              <tr>
                <th style={{ ...regTh, textAlign: "left" }}>Factor</th>
                <th style={regTh}>β</th>
                <th style={regTh}>t</th>
                <th style={{ ...regTh, width: 40 }}>sig</th>
              </tr>
            </thead>
            <tbody>
              <tr style={alphaRow}>
                <td style={{ ...regTd, textAlign: "left", fontWeight: 600, color: "var(--text)" }}>α (intercept)</td>
                <td style={{ ...regTd, ...MONO }}>{perPeriodBp != null ? perPeriodBp.toFixed(2) + " bp" : "—"}</td>
                <td style={{ ...regTd, ...MONO }}>{alpha.t_stat != null ? alpha.t_stat.toFixed(2) : "—"}</td>
                <td style={{ ...regTd, ...MONO }}>{alpha.p_value != null ? stars(alpha.p_value) : ""}</td>
              </tr>
              {factors.map(f => (
                <tr key={f.name}>
                  <td style={{ ...regTd, textAlign: "left" }}>{f.name}</td>
                  <td style={{ ...regTd, ...MONO }}>{f.beta.toFixed(3)}</td>
                  <td style={{ ...regTd, ...MONO }}>{f.t_stat.toFixed(2)}</td>
                  <td style={{ ...regTd, ...MONO }}>{stars(f.p_value)}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <div style={sigLegend}>*** p&lt;0.01&nbsp;&nbsp;** p&lt;0.05&nbsp;&nbsp;* p&lt;0.10</div>
        </div>

        {/* loadings chart */}
        <div style={loadingsWrap}>
          <div style={cardTitle}>Factor loadings</div>
          <ResponsiveContainer width="100%" height={factors.length * 34 + 20}>
            <BarChart data={factors} layout="vertical" margin={{ top: 0, right: 12, bottom: 0, left: 8 }}>
              <XAxis type="number" tick={{ fill: "#8b949e", fontSize: 10 }} />
              <YAxis type="category" dataKey="name" width={64} tick={{ fill: "#8b949e", fontSize: 11 }} />
              <ReferenceLine x={0} stroke="#444" />
              <Bar dataKey="beta" barSize={14} radius={[0, 2, 2, 0]}>
                {factors.map(f => (
                  <Cell key={f.name}
                    fill={Math.abs(f.t_stat) >= 2 ? (f.beta >= 0 ? "#1f6feb" : "#f85149") : "#30363d"} />
                ))}
              </Bar>
            </BarChart>
          </ResponsiveContainer>
          <div style={sigLegend}>Grey bars: not significant at t ≥ 2.</div>
        </div>
      </div>

      {/* the verdict — the sentence the regression exists to produce */}
      {verdict && (
        <div style={{ ...verdictBox, borderLeftColor: verdict.tone }}>
          <span style={{ ...MONO, color: verdict.tone }}>
            α = {perPeriodBp?.toFixed(1)} bp/{periodLabel}
            {annualizedAlphaBp != null ? ` (≈ ${(annualizedAlphaBp / 100).toFixed(1)}%/yr)` : ""},
            t = {alpha.t_stat?.toFixed(2)}
          </span>
          <span style={verdictText}> — {verdict.text}</span>
        </div>
      )}
    </div>
  )
}

/* ================= Tier 3: robustness ================= */

function RollingAlpha({ data }: { data: { date: string; alpha: number }[] }) {
  return (
    <div style={card}>
      <div style={cardTitle}>Rolling alpha (1y, annualized)</div>
      <ResponsiveContainer width="100%" height={140}>
        <LineChart data={data} margin={{ top: 6, right: 8, bottom: 0, left: 0 }}>
          <XAxis dataKey="date" tick={{ fill: "#8b949e", fontSize: 10 }}
            tickFormatter={(d: string) => new Date(d).getFullYear().toString()}
            minTickGap={40} />
          <YAxis tick={{ fill: "#8b949e", fontSize: 10 }} width={44}
            tickFormatter={(v: number) => (v * 100).toFixed(0) + "%"} />
          <ReferenceLine y={0} stroke="#444" strokeDasharray="3 3" />
          <Tooltip content={({ active, payload, label }: any) => {
            if (!active || !payload?.length) return null
            return (
              <div style={tooltipBox}>
                <div style={{ color: "var(--text-muted)" }}>{label}</div>
                <div style={MONO}>{(payload[0].value * 100).toFixed(1)}%/yr</div>
              </div>
            )
          }} />
          <Line type="monotone" dataKey="alpha" stroke="#a371f7" strokeWidth={1.5} dot={false} />
        </LineChart>
      </ResponsiveContainer>
      <div style={cardFoot}>Stability check: an edge that only exists in one regime shows up here.</div>
    </div>
  )
}

function IcPanel({ run }: { run: any }) {
  const icSummary = run?.monitoring_stats?.ic_summary
  const { ic_series: series } = getCachedIcSeries(run)

  if (!series.length) return null   // strategy has no cross-sectional signal — IC is a category error

  return (
    <div style={{ ...card, marginTop: 12 }}>
      <div style={cardTitle}>
        Information coefficient
        {icSummary && (
          <span style={{ ...cardTitleMeta, ...MONO }}>
            {" "}· mean {icSummary.mean_ic?.toFixed(4)} · t {icSummary.t_statistic?.toFixed(2)} · hit {(icSummary.hit_rate * 100).toFixed(0)}%
            · n {icSummary.n_observations}
          </span>
        )}
      </div>
      <ResponsiveContainer width="100%" height={140}>
        <LineChart data={series} margin={{ top: 6, right: 8, bottom: 0, left: 0 }}>
          <XAxis dataKey="date" tick={{ fill: "#8b949e", fontSize: 10 }}
            tickFormatter={(d: string) => new Date(d).getFullYear().toString()}
            minTickGap={40} />
          <YAxis tick={{ fill: "#8b949e", fontSize: 10 }} width={40}
            tickFormatter={(v: number) => v.toFixed(2)} />
          <ReferenceLine y={0} stroke="#444" strokeDasharray="3 3" />
          <Tooltip content={({ active, payload, label }: any) => {
            if (!active || !payload?.length) return null
            return (
              <div style={tooltipBox}>
                <div style={{ color: "var(--text-muted)" }}>{label}</div>
                <div style={MONO}>IC {payload[0].value.toFixed(4)}</div>
              </div>
            )
          }} />
          <Line type="monotone" dataKey="value" stroke="#56d364" strokeWidth={1.2} dot={false} />
        </LineChart>
      </ResponsiveContainer>
      <div style={cardFoot}>
        Per-date Spearman rank correlation between signal and forward returns.
        The naive t-stat overstates significance under overlapping horizons — treat it as comparative, not absolute.
      </div>
    </div>
  )
}

/* ================= empty states ================= */

function EmptyState({ line }: { line: string }) {
  return <div style={emptyBox}>{line}</div>
}

function EmptyCard({ title, line }: { title: string; line: string }) {
  return (
    <div style={card}>
      <div style={cardTitle}>{title}</div>
      <div style={emptyBox}>{line}</div>
    </div>
  )
}

/* ================= helpers & styles ================= */

function formatName(name: string) {
  return formatStrategyName(name)
}

const container: CSSProperties = {
  background: "var(--surface)",
  borderRadius: "var(--radius)",
  border: "1px solid var(--border-muted)",
  overflow: "hidden",
  marginTop: 16,
}
const headerBar: CSSProperties = {
  background: "var(--bg)",
  borderBottom: "1px solid var(--border-muted)",
  padding: "10px 16px",
  display: "flex",
  alignItems: "center",
  justifyContent: "space-between",
}
const headerLabel: CSSProperties = {
  fontSize: 12, fontWeight: 600, color: "var(--text)", letterSpacing: "0.3px",
}
const headerStrategy: CSSProperties = { fontSize: 11, color: "var(--text-muted)" }

const tier: CSSProperties = { padding: "14px 16px", borderBottom: "1px solid var(--surface-2)" }
const tierEyebrow: CSSProperties = {
  display: "flex", alignItems: "baseline", gap: 8, marginBottom: 10,
}
const tierNum: CSSProperties = {
  fontSize: 10, color: "var(--text-disabled)", border: "1px solid var(--border-muted)",
  borderRadius: "var(--radius-sm)", padding: "0 5px", lineHeight: "16px",
  fontFamily: "ui-monospace, monospace",
}
const tierName: CSSProperties = {
  fontSize: 11, fontWeight: 600, color: "var(--text)",
  textTransform: "uppercase", letterSpacing: "0.8px",
}
const tierQuestion: CSSProperties = { fontSize: 11, color: "var(--text-muted)", fontStyle: "italic" }

const strip: CSSProperties = {
  display: "flex", border: "1px solid var(--surface-2)", borderRadius: "var(--radius)", overflow: "hidden",
}
const stripCell: CSSProperties = {
  flex: 1, padding: "8px 12px", borderRight: "1px solid var(--surface-2)", minWidth: 0,
}
const stripLabel: CSSProperties = { fontSize: 10, color: "var(--text-muted)", marginBottom: 2 }
const stripValue: CSSProperties = { fontSize: 15, color: "var(--text)", textAlign: "right" }
const stripNote: CSSProperties = { fontSize: 10, color: "var(--text-disabled)", lineHeight: 1.4 }

const regGrid: CSSProperties = {
  display: "grid", gridTemplateColumns: "minmax(300px, 1.2fr) minmax(240px, 1fr)", gap: 16,
}
const regTableWrap: CSSProperties = { minWidth: 0 }
const regMeta: CSSProperties = {
  display: "flex", gap: 14, fontSize: 10, color: "var(--text-muted)", marginBottom: 6,
}
const regTable: CSSProperties = { width: "100%", borderCollapse: "collapse", fontSize: 12 }
const regTh: CSSProperties = {
  textAlign: "right", padding: "5px 8px", color: "var(--text-muted)", fontWeight: 500,
  fontSize: 10, textTransform: "uppercase", letterSpacing: "0.5px",
  borderBottom: "1px solid var(--border-muted)",
}
const regTd: CSSProperties = {
  textAlign: "right", padding: "5px 8px", color: "var(--text-2)",
  borderBottom: "1px solid var(--surface-2)",
}
const alphaRow: CSSProperties = { background: "rgba(56,139,253,0.06)" }
const sigLegend: CSSProperties = { fontSize: 9, color: "var(--text-disabled)", marginTop: 6 }

const loadingsWrap: CSSProperties = { minWidth: 0 }
const cardTitle: CSSProperties = {
  fontSize: 11, fontWeight: 600, color: "var(--text)", marginBottom: 8,
}
const cardTitleMeta: CSSProperties = { fontWeight: 400, color: "var(--text-muted)", fontSize: 10 }

const verdictBox: CSSProperties = {
  marginTop: 14,
  padding: "10px 14px",
  background: "var(--bg)",
  borderRadius: "var(--radius)",
  borderLeft: "3px solid",
  fontSize: 12.5,
  lineHeight: 1.5,
}
const verdictText: CSSProperties = { color: "var(--text-2)" }

const card: CSSProperties = {
  border: "1px solid var(--surface-2)", borderRadius: "var(--radius)", padding: "12px 14px", minWidth: 0,
}
const cardFoot: CSSProperties = { fontSize: 10, color: "var(--text-muted)", marginTop: 8, lineHeight: 1.5 }

const emptyBox: CSSProperties = {
  padding: "18px 14px",
  fontSize: 11.5,
  color: "var(--text-muted)",
  lineHeight: 1.6,
  background: "var(--bg)",
  border: "1px dashed var(--border-muted)",
  borderRadius: "var(--radius)",
}
const tooltipBox: CSSProperties = {
  background: "var(--surface)", border: "1px solid var(--border-muted)",
  padding: "6px 10px", fontSize: 11, borderRadius: "var(--radius)", color: "var(--text)",
}
