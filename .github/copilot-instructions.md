# Copilot Instructions — quant-research-platform

A config-driven backtesting platform for systematic strategies. An experiment JSON lists
strategies; each run builds market state, signals and a rebalance problem, steps a backtest
forward through time, then computes performance metrics and diagnostics. See README.md for
setup and the full walkthrough.

## Layout (`src/`)

- `application/` — FastAPI app (`controller.py`) with routers in `api/`; `research/` (`ExperimentRunner`, result export, parameter sweeps); `trading/` (trading, deployment and portfolio services)
- `reporting/` — Excel workbooks (backtest report, orders, positions)
- `analytics/` — `PerformanceAnalyzer` (metrics) and diagnostics (IC, Fama-French factor regression)
- `domain/` — the finance logic: `MarketState`, signals, strategies, optimizers (CVXPY), portfolio, machine learning
- `infrastructure/` — data gateways (yfinance, SEC EDGAR, Fama-French), the market-data cache, DuckDB results
- `models/` — data containers and config dataclasses
- `services/` — factories and builders that wire domain objects together
- `simulation/` — `BacktestingEngine`
- `config/` — experiment `*.json` files (synced into `frontend/public/` by the Vite dev server)

`frontend/` is a React + Vite app that talks to the backend at `localhost:8000`.

## Conventions

- Models are data containers; calculations belong in builders, services, or domain classes.
- Imports are absolute from the `src` root (`from domain.market_state import MarketState`), never relative.
- Lower layers don't import higher ones: `domain/` doesn't import `simulation/`, `services/` or `application/`.
- New strategy or signal: add the class under `domain/strategies/` or `domain/signals/` and decorate it with
  `@register_strategy` / `@register_signal`; the factories and the UI catalog (`GET /catalog`) pick it up.
- New optimizer: implement it under `domain/optimizers/` and register it in `services/optimizer_factory.py`.
- New config dataclasses parse with `check_keys` (`models/config_parsing.py`) so an unknown key fails at load time.

## Tests

Run `python -m pytest` from the repo root; `pytest.ini` puts `src` on the import path.
