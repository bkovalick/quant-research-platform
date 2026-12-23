import { useEffect, useState } from "react"
import { computeSummary, type ComputeSummaryRequest } from "./runExperiment"

export interface ComputedMetrics {
  return: number | null
  volatility: number | null
  sharpe_ratio: number | null
  sortino_ratio: number | null
  calmar_ratio: number | null
  max_drawdown: number | null
  avg_drawdown: number | null
  max_drawdown_duration: number | null
  turnover: number | null
  win_rate: number | null
  loss_rate: number | null
  average_win: number | null
  average_loss: number | null
  skewness: number | null
  kurtosis: number | null
  var_95: number | null
  cvar_95: number | null
  alpha: null
  tracking_error: null
}

export interface DateWindow {
  start: string
  end: string
}

export interface DeserializedSeries {
  returns: { date: string; value: number }[]
  turnover: { date: string; value: number }[]
  wealth: { date: string; value: number }[]
  benchmark: { date: string; value: number }[]
  benchmark_returns: { date: string; value: number }[]
}

export interface DeserializedIcSeries {
  ic_series: { date: string; value: number }[]
}

/** Deserialize a series from JSON round-trip into {date, value} pairs */
export function deserializeToArray(data: any): { date: string; value: number }[] {
  if (!data) return []
  if (typeof data === "object" && "index" in data && "values" in data) {
    return (data.index as string[]).map((d: string, i: number) => ({ date: d, value: data.values[i] }))
  }
  if (typeof data === "object" && !Array.isArray(data)) {
    return Object.entries(data).map(([date, value]) => ({ date, value: value as number }))
  }
  return []
}

/**
 * Cache deserialized series on the run object itself.
 * This means deserialization only happens once per run regardless of
 * how many times getEffectiveSummary is called.
 */
const seriesCache = new WeakMap<object, DeserializedSeries>()

export function getCachedSeries(run: any): DeserializedSeries {
  if (seriesCache.has(run)) {
    return seriesCache.get(run)!
  }
  const series: DeserializedSeries = {
    returns: deserializeToArray(run.result.series?.portfolio_returns),
    turnover: deserializeToArray(run.result.series?.portfolio_turnover),
    wealth: deserializeToArray(run.result.series?.portfolio_wealth_factors),
    benchmark: deserializeToArray(run.result.series?.benchmark_wealth_factors),
    benchmark_returns: deserializeToArray(run.result.series?.benchmark_returns),
  }
  seriesCache.set(run, series)
  return series
}

const icSeriesCache = new WeakMap<object, DeserializedIcSeries>()

export function getCachedIcSeries(run: any): DeserializedIcSeries {
  if (icSeriesCache.has(run)) {
    return icSeriesCache.get(run)!
  }
  const ic_series: DeserializedIcSeries = {
    ic_series: deserializeToArray(run.monitoring_stats?.ic_statistics?.spearman)
  }
  icSeriesCache.set(run, ic_series)
  return ic_series
}

/** Slice a series array to a date window */
export function sliceSeries(
  series: { date: string; value: number }[],
  window: DateWindow | null
): { date: string; value: number }[] {
  if (!window) return series
  return series.filter(p => p.date >= window.start && p.date <= window.end)
}

/** Get effective summary for a run — recomputed if window set, original otherwise */
export async function getEffectiveSummary(run: any, window: DateWindow | null): Promise<any> {
  if (!window) return run.result.summary

  const cached = getCachedSeries(run)
  const slicedReturns = sliceSeries(cached.returns, window)
  const slicedTurnover = sliceSeries(cached.turnover, window)

  if (slicedReturns.length < 2) return {}

  const market_state_config = run.market_state_config
  if (!market_state_config) return {}

  const market_store_config = run.market_config
  if (!market_store_config) return {}

  const dates = slicedReturns.map(p => p.date)
  const alignTo = (series: { date: string; value: number }[]): (number | null)[] => {
    const byDate = new Map(series.map(p => [p.date, p.value]))
    return dates.map(d => byDate.get(d) ?? null)
  }
  const request: ComputeSummaryRequest = {
    dates,
    returns: slicedReturns.map(p => p.value),
    turnover: alignTo(slicedTurnover),
    benchmark_returns: alignTo(sliceSeries(cached.benchmark_returns, window)),
    trading_costs: null,
    market_store_config,
    market_state_config,
    window_offset: cached.returns.findIndex(p => p.date >= window.start)
  }
  const recomputed = await computeSummary(request)

  return {...recomputed}
}

/** How long the window must hold still before its metrics are requested */
const SUMMARY_DEBOUNCE_MS = 300

export function useEffectiveSummary(runs: any[], window: DateWindow | null): Record<string, any> {
  // 1. Latest summary for each run id
  const [summaries, setSummaries] = useState<Record<string, any>>({})

  // 2. Fetch effective summaries for all runs whenever the window changes
  useEffect(() => {
    if(!window) return
    let cancelled = false
    
    // Dragging the slider changes the window on every mouse move; each change clears the previous timer
    const timer = setTimeout(async () => {
      const results = await Promise.all(runs.map(async run => {
        try {
          const summary = await getEffectiveSummary(run, window)
          return [run.run_id, summary] as const
        }
        catch (err) {
          // Shown as a blank row; log why so a failed /compute_summary call is visible in the console
          console.error(`Windowed summary failed for ${run.strategy_name}:`, err)
          return [run.run_id, {}] as const
        }
      }))
      if (!cancelled) setSummaries(Object.fromEntries(results))
    }, SUMMARY_DEBOUNCE_MS)

    return () => {
      cancelled = true
      clearTimeout(timer)
    }
      
  }, [runs, window?.start, window?.end])

  // 5. Return the effective summaries aligned with the original run order
  return Object.fromEntries(runs.map(run => [run.run_id, (window && summaries[run.run_id]) || run.result.summary]))
}