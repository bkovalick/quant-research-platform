import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from domain.portfolio.portfolio import Portfolio
from analytics.performance_analyzer import PerformanceAnalyzer

PERIODS = 600
LOOKBACK = 120


def _series(seed: int, n: int = PERIODS, mean: float = 0.0004, vol: float = 0.01) -> pd.Series:
    rng = np.random.default_rng(seed)
    return pd.Series(rng.normal(mean, vol, n), index=pd.bdate_range("2019-01-01", periods=n))


def _portfolio() -> Portfolio:
    returns = _series(0)
    portfolio = Portfolio()
    portfolio.initialize(returns.index, np.array(["A", "B"]), np.array([0.5, 0.5]))
    portfolio.returns[:] = returns.to_numpy()
    portfolio.turnover[:] = 0.02
    portfolio.trading_costs[:] = 0.0001
    return portfolio


def _compute(portfolio: Portfolio):
    store = SimpleNamespace(risk_free_rate=0.02)
    state = SimpleNamespace(annual_trading_days=252, lookback_window=LOOKBACK)
    return PerformanceAnalyzer().compute(portfolio, store, state, _series(1))


def test_compute_keeps_trading_costs_and_weights_frame():
    result = _compute(_portfolio())

    assert result.summary["trading_cost"] == pytest.approx(0.0001 * 252)
    assert isinstance(result.series["portfolio_weights"], pd.DataFrame)


def test_compute_summary_skips_the_warmup_and_series_keep_the_whole_run():
    portfolio = _portfolio()
    result = _compute(portfolio)

    trading_period = PerformanceAnalyzer().compute_summary(
        returns=portfolio.returns_series.iloc[LOOKBACK:],
        turnover=portfolio.turnover_series.iloc[LOOKBACK:],
        benchmark_returns=_series(1).iloc[LOOKBACK:],
        risk_free_rate=0.02,
        annual_trading_days=252,
        trading_costs=portfolio.trading_costs_series.iloc[LOOKBACK:],
    )
    for key, value in trading_period.items():
        assert result.summary[key] == pytest.approx(value, nan_ok=True), key
    assert len(result.series["portfolio_returns"]) == PERIODS


def test_short_window_still_has_drawdowns():
    window = _series(2, n=100, mean=-0.001)
    summary = PerformanceAnalyzer().compute_summary(
        window, pd.Series(0.0, index=window.index), _series(3, n=100), 0.02, 252
    )

    assert np.isfinite(summary["max_drawdown"]) and summary["max_drawdown"] > 0
    assert summary["max_drawdown_duration"] > 0
    assert np.isfinite(summary["calmar_ratio"])


def test_rolling_volatility_annualizes_by_periods_per_year_not_window():
    returns = _series(4)
    analyzer = PerformanceAnalyzer()

    rolling = analyzer._calculate_rolling_volatility(returns, window=63, annual_trading_days=252)

    expected = returns.rolling(63).std() * np.sqrt(252)
    pd.testing.assert_series_equal(rolling, expected)


def _request(n: int = 30, **overrides):
    from application.api.schemas import ComputeSummaryRequest

    returns = _series(5, n=n)
    body = {
        "dates": returns.index.strftime("%Y-%m-%d").tolist(),
        "returns": returns.tolist(),
        "turnover": [0.01] * n,
        "benchmark_returns": [None] + _series(6, n=n).tolist()[1:],
        "trading_costs": [0.0001] * n,
        "market_store_config": {"risk_free_rate": 0.02},
        "market_state_config": {"market_frequency": "d"},
    }
    body.update(overrides)
    return ComputeSummaryRequest.model_validate(body)


def test_endpoint_returns_json_safe_summary():
    from application.api.experiments import compute_summary

    summary = compute_summary(_request())

    assert summary["trading_cost"] == pytest.approx(0.0001 * 252)
    assert all(v is None or np.isfinite(v) for v in summary.values())


def test_endpoint_sends_nan_as_null():
    from application.api.experiments import compute_summary

    summary = compute_summary(_request(n=2, turnover=[0.0, 0.0], trading_costs=None))

    assert summary["skewness"] is None
    assert summary["trading_cost"] == 0.0


@pytest.mark.parametrize("overrides", [
    {"turnover": [0.01]},
    {"dates": []},
    {"market_state_config": {"market_frequency": "hourly"}},
    {"market_store_config": {"risk_free_rate": -0.01}},
    {"warmup_periods": 30},
])
def test_endpoint_rejects_bad_input_with_400(overrides):
    from fastapi.testclient import TestClient
    from application.controller import app

    response = TestClient(app).post("/compute_summary", json=_request(**overrides).model_dump())
    assert response.status_code == 400
    assert response.json()["detail"]
