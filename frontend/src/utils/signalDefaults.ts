/** Settings a signal starts from when it is picked in the Strategy Lab, keyed by its
 *  signals_config block. Pairs and VIX match the backend's own defaults
 *  (PairsTradingConfig, VixBasisConfig), so a field missing from a loaded file shows
 *  the value the run will use. */
export const PAIRS_DEFAULTS: Record<string, number> = {
  pairs_lookback_horizon: 50,
  cointegration_threshold: 0.05,
  correlation_filter: 0.7,
  pairs_entry: 2,
  pairs_exit: 0.5,
  pairs_stop_loss: 3.5,
}

const VIX_BASIS_DEFAULTS = {
  front_index: "^VIX",
  back_index: "^VIX3M",
  short_vol_ticker: "SVXY",
  long_vol_ticker: "VIXM",
  short_entry: 0.9,
  short_exit: 0.95,
  long_entry: 1.05,
  long_exit: 1.0,
  enable_long: true,
  use_prior_close: true,
}

const BLACK_LITTERMAN_DEFAULTS = {
  delta: 2.5, view_uncertainty: 1.0, reversion_view: 0.03, ml_view_spread: 0.03, view_direction: "momentum",
}

export function signalDefaults(configKey: string, marketFrequency: string): Record<string, unknown> {
  if (configKey === "pairs_trading") return { ...PAIRS_DEFAULTS }
  if (configKey === "vix_basis") return { ...VIX_BASIS_DEFAULTS }
  if (configKey === "black_litterman") return { ...BLACK_LITTERMAN_DEFAULTS }
  if (configKey === "ml_signals_config") {
    const monthly = marketFrequency === "m"   // weekly steps don't exist in monthly data
    return {
      enabled: true,
      features_model: "cross_sectional_model",
      signals_model: "ridge",
      training_window: "2y",
      horizon: "1m",
      alpha: 1.0,
      rebal_cadence: monthly ? "3m" : "1m",
      sample_stride: monthly ? "1m" : "1w",
    }
  }
  return {}
}
