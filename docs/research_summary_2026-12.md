# Research summary, December 2026

What three research suites on point-in-time S&P 500 stocks found, what changed in the platform along the way, and what to do next.

## Bottom line

- **Price-based ML signals don't work here.** No price feature, alone or combined, predicts next month's returns among S&P 500 stocks. Information coefficients (IC: rank correlation between scores and later returns) are between −0.02 and +0.02.
- **Fundamentals do.** A ridge model on 7 EDGAR fundamentals, rebalanced and retrained quarterly, beat SPY by about 3.5% a year before tax from 2015 to 2026, with a Fama-French-plus-momentum alpha of about 3% a year (t ≈ 2.2–2.4).
- **The tax-aware version is the best candidate.** Strategy 07 (fundamentals, quarterly, tax objective on) earned about 16.2% a year after tax from 2011, against about 14.6% without the tax objective and about 13.6% for buy-and-hold SPY. Doubling transaction costs costs it about 0.6% a year.
- **The tax benefit is the most reliable part.** It comes from deferring gains and choosing which lots to sell, not from luck in picking stocks. Stock-selection alpha at t ≈ 2.4 after about 30 variants is promising but not proven.

## Setup

- **Universe:** point-in-time S&P 500 members with yfinance prices, long-only unless noted.
- **Data limits:**
  - yfinance is missing most delisted companies. About 47% of 2000's members have prices, 68% by 2012 and 96% by 2025. This flatters long portfolios and biases short books against themselves.
  - EDGAR fundamentals start around 2009–2010, so fundamentals suites start in 2010.
- **Costs:** 0.3% per side unless noted. Risk-free rate 1.5% from suite 2 on.
- **Taxes:** 37% short-term and 20% long-term on realized gains, net of realized losses with carryforward. Dividends are not taxed. Tax owed on unrealized gains at the end isn't counted.
- **Judging period:** 2015 onward for anything using ML. A 1-year lookback plus 2–3 years of training means models only start trading around 2013–2014.

## Platform fixes that changed results

| Fix | Effect |
|---|---|
| `_restrict_to_tradable` rescaled near-zero net books by about 10⁻⁶ | Market-neutral books were wiped out (flat line). Fixed for solver rounding and floating-point residue. |
| Shorts were charged margin interest on the whole gross book | Market-neutral paid 3.5%/yr and 130/30 paid 2.1%/yr that real accounts don't. Now only net exposure above 100% is financed. |
| Turnover cap replaced by a `turnover_aversion` penalty in both optimizers | ML strategies' turnover fell from 5–10x to about 1x a year at 0.3. |
| Realized taxes reported for every run (`realized_tax`, `after_tax_return`) | Taxes-on and taxes-off can now be compared on taxes actually paid. |
| Losses offset gains, netted once per rebalance, with carryforward, in the ledger and the tax objective | Taxes fell for every strategy (for example 2.2% to 1.8% a year for strategy 06). |
| Clarabel as fallback when OSQP fails | The netting term made OSQP fail on most taxes-on rebalances, which froze those strategies. |
| ARPACK failures in the factor risk model fall back to a full eigendecomposition | Two suite 3 strategies had crashed at their first rebalance. |

## Suite 1: price-based ML (2010–2026, monthly)

`strategy_configs/experiments/experiment_research_suite.json`

| Strategy | Return | Sharpe | Turnover |
|---|---|---|---|
| SPY | 13.6% | 0.74 | — |
| 01 Equal weight | 12.7% | 0.68 | 0.35 |
| 04 12-1 momentum | 12.3% | 0.51 | 3.0 |
| 02 Inverse volatility | 11.5% | 0.66 | 1.4 |
| 03 Mean-variance on historical means | 11.6% | 0.49 | 2.2 |
| 09 ML, gradient boosting | 5.1% | 0.27 | 5.5 |
| 05 ML, ridge, price features | 3.0% | 0.18 | 5.2 |
| 10 ML 130/30 | −3.3% | −0.06 | 8.3 |
| 11 ML market neutral | −16.0% | −0.86 | 10.5 |

- The ML signal had an IC of −0.018 (t = −1.3): no skill. Returns were eaten by turnover costs.
- Market-neutral also suffered from the since-fixed financing charge, and from shorting a survivor-only universe.
- A 2000–2026 rerun with turnover aversion 0.3 cut costs to under 1% a year, but the IC stayed near zero (−0.009, t = −0.8). Market-neutral lost 51% in the 2009 momentum crash.

**Single-feature ICs (2000–2026)** confirmed the pipeline is correct. Every feature has the sign the literature expects, but all are weak:
- Short-term reversal: −0.019 (t = −1.9).
- 12-1 momentum: about 0.
- Beta and volatility: +0.01 to +0.02. That's likely survivorship bias, since the volatile stocks that failed are missing.
- Fundamentals (2011–2026): −0.035 to +0.035. Profitability and value are positive, size is negative.

## Suite 2: fundamentals and horizon (2010–2026, monthly)

`strategy_configs/experiments/experiment_research_suite_2.json`. These figures are from 2015 onward, using the 2000-start run. The tax figures predate loss netting.

| Strategy | Return 2015+ | vs equal weight | IC (t) |
|---|---|---|---|
| 03 Fundamentals only | 16.3% | +5.1% | 0.029 (3.9) |
| 08 Theory set, quarterly | 16.0% | +4.7% | 0.022 (1.9) |
| 04 Theory set, monthly | 15.0% | +3.8% | 0.012 (1.8) |
| 06 Theory set, 1-month horizon | 13.3% | +2.1% | 0.013 (1.8) |
| 07 Theory set, gradient boosting | 13.1% | +1.9% | 0.017 (3.0) |
| 05 All 17 features | 12.8% | +1.6% | 0.002 (0.2) |
| 02 Price only, 3-month horizon | 9.8% | −1.4% | −0.020 (−1.8) |

- Fundamentals work and price features dilute them.
- A 3-month horizon beats 1-month, ridge beats gradient boosting, and quarterly rebalancing beats monthly.
- The theory set is return on equity, gross profit, book-to-market, accruals, asset growth, size and 1-month reversal.

## Suite 3: baselines, taxes and robustness (2010–2026, quarterly)

`strategy_configs/experiments/experiment_research_suite_3.json`, plus `_taxes.json` and `_costs.json` for the reruns after the tax fixes.

| Strategy | Pre-tax 2015+ | Tax/yr | After-tax 2011+ | Factor alpha (t) |
|---|---|---|---|---|
| **07 Fundamentals, taxes on** | **17.9%** | **1.1%** | **16.2%** | 3.3% (2.4) |
| 09 Theory set, taxes on | 17.5% | 1.1% | 16.0% | 3.5% (2.6) |
| 06 Fundamentals | 16.6% | 1.8% | 14.6% | 3.2% (2.2) |
| 08 Theory set | 15.8% | 2.0% | 13.8% | 2.9% (2.0) |
| 07 at double cost | 17.2% | 1.1% | 15.7% | 3.0% (2.2) |
| 06 at double cost | 16.4% | 1.8% | 14.4% | 3.0% (2.1) |
| SPY | 13.1% | ≈0 | ≈13.6% | — |
| 01 Equal weight | 11.0% | 1.1% | 11.4% | 0.1% (0.2) |

Robustness checks on strategy 06 (before the tax fixes):

| Variant | Pre-tax 2015+ | Reading |
|---|---|---|
| Trained on 2 years instead of 3 | 13.8% | Much worse: too little history |
| Trained on 5 years | about 16.6% | Same as 3 years |
| Positions capped at 2% instead of 5% | 13.7% | A few concentrated names drive part of the return |
| Single-feature sorts (ROE, gross profit, book-to-market) | 8.4–12.8% | All trail 06; the value is in combining fundamentals |
| 2015–2020 vs 2021–2026 | 18.1% vs 15.0% (SPY 12.7% vs 13.4%) | The edge over SPY shrank from +5.4% to +1.6% a year |

## Caveats

- **Multiple testing:** about 30 variants across three suites. The best stock-selection alpha has t ≈ 2.4–2.6, short of the roughly t > 3 usually asked of mined results.
- **One regime:** 2015–2026 is mostly a bull market led by mega-caps.
- **Survivorship bias:** flatters long-only results and hurts short books. Long/short results before about 2015 shouldn't be trusted.
- **Tax model simplifications:**
  - Netting is per rebalance with carryforward, not per calendar year.
  - Dividends aren't taxed.
  - Tax owed on unrealized gains at the end isn't counted, which favors low-turnover strategies and SPY.
- **Fragility:** results depend on the training window and on position concentration.

## Next steps

1. **Freeze strategy 07 as the candidate.** More tuning on the same history mostly fits noise.
2. **Paper trade it forward** on its quarterly schedule. That's the only out-of-sample test left.
3. **Optional:** report after-tax return as if liquidated at the end, for the most conservative comparison with SPY.
4. **Optional platform fixes:**
   - Factor regression that skips the warm-up.
   - Tax metrics in the results grid and in date-window recalculations.
   - Pins identified by run rather than by name.
   - Caching yfinance "no data" responses for delisted tickers.
