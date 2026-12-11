/** Words in strategy ids that are abbreviations, shown in their usual capitalisation. */
const ACRONYMS: Record<string, string> = {
  ml: "ML", bl: "BL", ls: "L/S", gbr: "GBR", ewma: "EWMA", garch: "GARCH", vix: "VIX",
  etf: "ETF", etfs: "ETFs", sp500: "S&P 500", spx: "SPX", pca: "PCA", ic: "IC", mv: "MV",
  tfc: "TFC", zion: "ZION", vol: "Vol", rsi: "RSI", macd: "MACD", hrp: "HRP",
}

/** "ml_bl_mean_reversion_portfolio" -> "ML BL Mean Reversion". A name that is already a
 *  ticker or written with capitals ("SPY", "My Strategy") is left as it is. */
export function formatStrategyName(name: string | null | undefined): string {
  const raw = (name ?? "").replace(/_portfolio$/, "")
  if (!raw.includes("_") && raw !== raw.toLowerCase()) return raw
  return raw
    .split(/[_\s]+/)
    .filter(Boolean)
    .map(w => ACRONYMS[w.toLowerCase()] ?? w.charAt(0).toUpperCase() + w.slice(1))
    .join(" ")
}
