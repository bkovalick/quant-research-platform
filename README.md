# Quant Research Platform

A config-driven backtesting platform for systematic strategies. You define an experiment in JSON, or build it in the UI's Strategy Lab. The platform generates signals, optimizes the portfolio at each rebalance, steps a backtest through time, and reports performance, statistical diagnostics and Excel reports.

## Setup

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
cd frontend && npm install
```

Python 3.10 to 3.12 (the pinned numpy doesn't support 3.13). Main dependencies: numpy, pandas, scikit-learn, cvxpy, statsmodels, arch, yfinance, edgartools, fastapi, duckdb, pyarrow, openpyxl and alpaca-py.

## Running

**From the UI** (backend on :8000, frontend on :5173):

```bash
cd src && uvicorn application.controller:app
cd frontend && npm run dev
```

- Restart uvicorn after changing backend code. `--reload` does that automatically, but saving a file then kills any backtest in progress.
- The frontend fetches the signal and strategy catalog once on page load, so refresh the page after restarting the backend.

**As one server**, for everyday use or an always-on computer: build the pages once, then start only the backend and open http://localhost:8000.

```bash
cd frontend && npm run build
cd ../src && uvicorn application.controller:app
```

- After pulling new code, build again and restart the server.
- The app has no login. Leave it on its default address, which only this computer can reach, and don't open its port on your router: anyone who can open it can trade the connected account. To reach it from your own phone, use a private network such as [Tailscale](https://tailscale.com/) (`tailscale serve 8000`).

**From the command line:** pick a run in the `__main__` block of `src/run_local.py`, then from the repo root:

```bash
python src/run_local.py
```

Results are saved to `backtest_results/<date>/`: `experiment_<stamp>.json` (open it from the UI's Lab under Saved Results), `experiment_<stamp>.pkl` (everything), and an Excel report.

**Tests**, from the repo root (`pytest.ini` puts `src` on the import path):

```bash
python -m pytest
```

## How it works

An experiment lists one or more strategies that share one market data store. For each strategy, the runner builds market state from prices, builds the signals, creates a `RebalanceProblem`, and steps the backtest. The engine moves a cursor forward one bar at a time and drifts the weights with realized returns. On rebalance dates it asks the strategy for target weights, which for optimizer-based strategies means solving a mean-variance problem with cvxpy.

No trades happen until the lookback window has filled, and performance metrics skip that warm-up. Strategies run in parallel worker processes (two at a time from the UI). A strategy that fails is reported and the others carry on.

```text
src/
├── run_local.py           command-line runs
├── analytics/             PerformanceAnalyzer, diagnostics (IC, factor regression), attribution
├── reporting/             Excel workbooks (backtest report, orders, positions)
├── application/           controller.py (the FastAPI app), errors, jobs, progress
│   ├── api/               routers: experiments.py (backtests, Lab), trading.py (deployments, portfolio)
│   ├── research/          ExperimentRunner, experiment service, result files, parameter sweeps
│   └── trading/           trading, deployment and portfolio services
├── domain/
│   ├── market_state.py    prices, returns, tradable assets and the backtest cursor
│   ├── machine_learning/  FeatureBuilder, CrossSectionalModel (ridge, gradient boosting, random forest)
│   ├── optimizers/        mean-variance optimizers (cvxpy), fixed-weight optimizer
│   ├── portfolio/         Portfolio (weights, returns, turnover, costs), TaxLotLedger
│   ├── signals/           risk/return, momentum, mean reversion, moving average, vol forecast,
│   │                      ML, Black-Litterman, pairs, VIX basis
│   └── strategies/        turn signals into target weights
├── infrastructure/        price, fundamentals and factor data gateways, market data cache,
│                          S&P 500 membership, DuckDB persistence
├── models/                configs and data containers (RebalanceProblem, StrategyRun, ...)
├── reference/             asset class and sector maps
├── services/              strategy, optimizer and signal factories, UI catalog
├── simulation/            BacktestingEngine
├── run_trading.py         trade a deployed strategy in a simulated or Alpaca paper account
├── run_rebalances.py      rebalance the deployed strategies that are due (for a scheduler)
├── trading_engine/        orchestrator (target weights to orders), simulated and Alpaca brokers
└── utils/                 lookback windows, rebalance steps, logging
```

Strategy configs live outside `src/`, in `strategy_configs/`:

- `experiments/`: experiment files for research runs. The UI's Load dropdown lists them (Vite copies them into `frontend/public/`).
- `deployed/`: configs of the strategies chosen for trading, read by `src/run_trading.py`. What is actually deployed is kept in `data/live/deployed/`.

### Data

- **Prices** come from yfinance or a CSV (dates in the first column, one column per ticker). Downloads are cached as Parquet in `data/market_cache/`. Set `QRP_MARKET_CACHE` to another folder to move it, or to `off` to bypass it.
- **Fundamentals** come from SEC EDGAR filings and are cached for 30 days. The first run downloads one ticker at a time, so it is slow. Only the ML model's fundamental features use them.
- **Point-in-time S&P 500 membership** comes from `data/S&P 500 Historical Components & Changes.csv`, so a strategy can only hold stocks that were in the index on each date.
- **Factor returns** (Fama-French 5 plus momentum) are downloaded for the factor regression.

## Config

An experiment has a `market_store_config` shared by every strategy, and a list of `strategies`. In the UI, the Experiment tab edits the shared part and the Strategy Lab edits each strategy.

```json
{
  "market_store_config": {
    "start_date": "2010-01-01",
    "end_date": "2026-12-18",
    "data_source": { "yfinance": null },
    "fundamental_data_source": { "edgar": null },
    "historical_sp500_tickers_path": "data/S&P 500 Historical Components & Changes.csv",
    "benchmark": "SPY",
    "transaction_cost": 0.003,
    "risk_free_rate": 0.03,
    "tickers": ["SPY", "AGG"]
  },
  "strategies": [{
    "name": "ml_example",
    "market_state_config": {
      "lookback_window_key": "1y",
      "market_frequency": "d",
      "cash_allocation": 0.0,
      "include_sp500_members": true,
      "investment_universe": [],
      "exogenous_tickers": ["^VIX"]
    },
    "signals_config": {
      "ml_signals_config": { "signals_model": "ridge", "training_window": "2y", "horizon": "1m" }
    },
    "rebalance_problem": {
      "strategy_type": "systematic_strategy",
      "signal_source": "ml_cross_sectional",
      "optimizer_type": "parameterized_optimizer",
      "rebalance_frequency": "monthly",
      "apply_tax_objective": false,
      "constraints": { "risk_aversion": 1.0, "turnover_aversion": 0.05, "max_position_size": 0.05 }
    }
  }]
}
```

- **Universe:** `investment_universe` is what the optimizer can hold. `exogenous_tickers` (such as `^VIX`) feed signals but are never held. `include_sp500_members` adds every historical index member.
- **Lookback:** `lookback_window_key` and `market_frequency` set both the estimation window and the warm-up. The valid keys for each frequency are in `utils/lookback_windows.py`, and `GET /catalog` serves them to the UI.
- **Signals:** `signal_source` picks the signal. Machine Learning, Black-Litterman, Pairs Trading and VIX Basis need their `signals_config` block. A run without it fails with an error rather than holding its weights.
- **Black-Litterman:** its settings only apply when it is the `signal_source`. Add an `ml_signals_config` to use ML predictions as its views; otherwise the views come from recent returns.
- **Turnover:** `turnover_aversion` charges a penalty per unit of turnover (buys plus sells) in the objective, on top of the transaction cost. It's off when blank or 0; about 0.01 to 0.1 suits ML rank scores. A trade only happens when the gain in expected return beats twice the penalty. `turnover_limit` is still accepted as an optional hard cap per rebalance.
- **Taxes:** `apply_tax_objective` goes directly under `rebalance_problem`, not under `constraints`.

## Usage

```python
import json
from application.research.experiment_runner import ExperimentRunner

with open("strategy_configs/experiments/experiment_full_suite.json") as f:
    config = json.load(f)

experiment = ExperimentRunner(config).run_parallel()
```

Per strategy that resolves to (see `_run_strategy` in `application/research/experiment_runner.py`):

```python
problem   = RebalanceProblem.from_config(rebalance_config, market_state, store_config, state_config)
optimizer = OptimizerFactory.create_optimizer(problem.optimizer_type, problem)
strategy  = StrategyFactory.create_strategy(problem, optimizer)

run = BacktestingEngine(portfolio, strategy, market_state, signal_factory, tax_lot_ledger).run_backtest(problem)
```

## Live and paper trading

`trading_engine/` submits orders to an [Alpaca](https://alpaca.markets/) account and reads its holdings.

**From the UI:** open the Live page. The first time, it asks for your Alpaca paper key and secret, checks them, and saves them on this computer. Then run a backtest, press Deploy on the Results page, look over the orders and submit them.

- Each strategy starts with $100,000 of the account, so open the paper account with $1,000,000 (the maximum), which is room for ten. Its balance can't be changed later.
- Keys, deployments, orders and rebalance history all live in `data/live/`, which Git ignores. Back that folder up: it is the only record of which strategy owns which shares.
- `ALPACA_API_KEY` and `ALPACA_API_SECRET` are used instead of the saved keys when both are set.
- New keys for the **same** account: delete `data/live/alpaca_keys.json` and reload the Live page. For a **different** account, move the whole `data/live/` folder away first, because its orders belong to the old account.

**On a schedule:** `python src/run_rebalances.py` rebalances every strategy that is due and skips the rest. It only logs the orders unless you add `--send`. To run it every weekday at 8:00 with Windows Task Scheduler:

```bash
powershell -ExecutionPolicy Bypass -File scripts/schedule_rebalances.ps1          # log the orders only
powershell -ExecutionPolicy Bypass -File scripts/schedule_rebalances.ps1 -Send    # send them
```

- Pass `-At 07:00` for another time. It is this computer's local time and should be before the 9:30 New York open.
- Connect Alpaca through the Live page first: a scheduled task doesn't see keys set in a terminal.
- You must be signed in to Windows (locked is fine). If the computer was off, it runs when it's next on.
- Results are in `logs/<date>.log`. If Alpaca stops partway through the orders, it is not retried: check that strategy's open orders yourself.
- Don't submit from the Live page while it is running.

**From Python**, the pieces underneath are:

| Type | Meaning |
|---|---|
| `Order` | An instruction to buy or sell. With a `price` it is a limit order, without one a market order |
| `Trade` | A record of an execution, with price and commission. Nothing in the engine creates these yet |
| `Position` | The current holding in one symbol, with average cost and unrealized P&L. Negative quantity is short |
| `TradingPortfolio` | Account cash and positions by symbol. Separate from the backtest `Portfolio` in `domain/portfolio/` |

The client takes API keys as arguments, so keep them out of source control. With `src` on the import path:

```python
import os

from trading_engine.trading_broker import PaperTradingBroker
from trading_engine.trading_client import AlpacaTradingClient
from trading_engine.trading_models import Order, OrderSide

client = AlpacaTradingClient(os.environ["ALPACA_API_KEY"], os.environ["ALPACA_API_SECRET"], paper=True)
broker = PaperTradingBroker(client)

broker.execute_orders([Order(symbol="SPY", quantity=1, side=OrderSide.BUY)])
portfolio = broker.get_portfolio()
```

- `PaperTradingBroker` needs a client with `paper=True`, and `LiveTradingBroker` one with `paper=False`. A live broker trades real money.
- `execute_orders` sends orders one at a time and stops at the first failure. Orders already sent are not cancelled.
- It returns Alpaca's order acknowledgements, which don't mean the orders have filled.
- `time_in_force` defaults to `DAY`; `GTC` is also available.
- A position with no market price reports `None` for market value and unrealized P&L.

## Metrics and diagnostics

`PerformanceAnalyzer` produces annualized return, volatility, Sharpe, Sortino, Calmar, tracking error, information ratio, VaR/CVaR, drawdown stats, turnover and trading costs. `POST /compute_summary` recomputes them for a date range, which the UI uses when you narrow the chart window.

Diagnostics are stored in `StrategyRun.monitoring_stats`. The factor regression runs for every strategy; the IC diagnostic depends on the strategy's `monitoring_type` (`long_only` or `pairs`):

- `FactorRegressionDiagnostics`: Fama-French 5-factor plus momentum regression with Newey-West standard errors, reporting alpha and factor loadings
- `LongOnlyICDiagnostics`: Spearman IC series, IC IR, hit rate, AR(1) half-life, t-test
- `PairsSpreadDiagnostics`: IC from entry z-score against realized spread return

`PerformanceAttribution` (`StrategyRun.attribution`) is wired through to the UI but doesn't compute anything yet.

## Frontend

A collapsible nav rail on the left switches between:

- **Lab:** a drawer with two tabs. Experiment loads or merges strategy JSON files, sets dates, data sources, benchmark, costs and the risk-free rate, and runs the experiment with live progress. Strategy Lab edits each strategy, with controls built from `GET /catalog`, so new signals and strategies appear without frontend changes.
- **Results:** strategy table, wealth chart with benchmark and date-range slider, calendar returns, return distribution, risk/tail/drawdown/trade-quality tabs, and statistical evidence (performance, factor regression, rolling alpha and IC).
- **Attribution:** factor contributions and rolling loadings, empty until attribution is implemented.
- **Live:** connect an Alpaca paper account, then deploy, rebalance and follow strategies.

Runs started from the UI stay in the browser session unless **Save results to database** is on, which writes them to DuckDB.

## Known limitations

- **Survivorship bias:** yfinance lacks many delisted companies, and only about half of the early-2000s S&P 500 has prices. Treat absolute returns before about 2013 as optimistic.
- **Fundamentals start around 2009 to 2010,** when XBRL filings began. Before that, fundamental features are filled with a neutral value.
- **Taxes:** the tax-aware optimizer penalizes realizing gains. Losses don't offset gains or carry forward, there is no wash-sale rule, and reported returns are pre-tax.
- **Turnover cap (`turnover_limit`, optional):** forced sales of assets that become untradable (they left the index or have a gap in their price history) count toward the cap. With a tight cap, a rebalance can become infeasible. It then logs `solver_failure_fallback` and keeps the previous weights.
- **`optimizer_vol_constraint` is accepted but not applied.** Use `strategy_rules.vol_target` for volatility targeting.
- **Logging:** logs go to `logs/<YYYY-MM-DD>.log` at the repo root, one file per date; every run that day (server, `run_local.py`, `run_trading.py`) appends to it. Backtest workers only log warnings to the uvicorn terminal.

## Conventions

Models are data containers; calculations belong in builders, services or domain classes. Imports are absolute from the `src` root, never relative.

To add a strategy or signal, implement it under `domain/strategies/` or `domain/signals/` and decorate it with `@register_strategy` or `@register_signal`. The factories and the UI catalog pick it up. A signal that can't run without its own `signals_config` block declares it with `required_config`. To add an optimizer, implement it under `domain/optimizers/` and register it in `services/optimizer_factory.py`.
