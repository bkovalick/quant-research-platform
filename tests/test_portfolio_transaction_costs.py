import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from domain.portfolio.portfolio import Portfolio

DATES = pd.date_range("2024-01-01", periods=3, freq="B")
TICKERS = np.array(["AAPL", "MSFT", "CASH"])


def _portfolio(transaction_cost: float, cash_index=2) -> tuple[Portfolio, np.ndarray]:
    portfolio = Portfolio(transaction_cost=transaction_cost, cash_index=cash_index)
    start = np.array([0.5, 0.5, 0.0])
    portfolio.initialize(DATES, TICKERS, start)
    return portfolio, start


def test_zero_cost_leaves_returns_unchanged():
    portfolio, start = _portfolio(transaction_cost=0.0)
    drifted = portfolio.drift(start, np.array([0.01, 0.01, 0.0]), cursor=1)
    portfolio.apply(np.array([1.0, 0.0, 0.0]), drifted, cursor=1)

    assert portfolio.returns[1] == pytest.approx(0.01)
    assert portfolio.trading_costs[1] == 0.0


def test_cost_is_charged_on_both_sides_of_the_trade():
    portfolio, start = _portfolio(transaction_cost=0.003)
    drifted = portfolio.drift(start, np.array([0.01, 0.01, 0.0]), cursor=1)
    # Sell all of MSFT (50%) and buy 50% AAPL: one dollar traded per dollar of NAV.
    portfolio.apply(np.array([1.0, 0.0, 0.0]), drifted, cursor=1)

    assert portfolio.trading_costs[1] == pytest.approx(0.003)
    assert portfolio.returns[1] == pytest.approx(1.01 * (1 - 0.003) - 1)
    assert portfolio.turnover[1] == pytest.approx(0.5)


def test_moving_into_cash_only_pays_for_the_risky_leg():
    portfolio, start = _portfolio(transaction_cost=0.003)
    drifted = portfolio.drift(start, np.array([0.0, 0.0, 0.0]), cursor=1)
    # Sell 20% AAPL into cash: 20% traded, the cash leg is free.
    portfolio.apply(np.array([0.3, 0.5, 0.2]), drifted, cursor=1)

    assert portfolio.trading_costs[1] == pytest.approx(0.003 * 0.2)


def test_without_cash_every_leg_is_charged():
    portfolio, start = _portfolio(transaction_cost=0.001, cash_index=None)
    drifted = portfolio.drift(start, np.array([0.0, 0.0, 0.0]), cursor=1)
    portfolio.apply(np.array([0.3, 0.5, 0.2]), drifted, cursor=1)

    assert portfolio.trading_costs[1] == pytest.approx(0.001 * 0.4)


def test_costs_compound_into_wealth():
    gross, start = _portfolio(transaction_cost=0.0)
    net, _ = _portfolio(transaction_cost=0.003)
    flip = [np.array([1.0, 0.0, 0.0]), np.array([0.0, 1.0, 0.0])]

    for portfolio in (gross, net):
        weights = start
        for cursor in (1, 2):
            weights = portfolio.drift(weights, np.array([0.002, 0.002, 0.0]), cursor)
            portfolio.apply(flip[cursor - 1], weights, cursor)
            weights = flip[cursor - 1]

    gross_wealth = (1 + gross.returns_series).prod()
    net_wealth = (1 + net.returns_series).prod()
    # Rebalance 1 trades 1.0 of NAV, rebalance 2 trades 2.0 (a full flip).
    assert net_wealth == pytest.approx(gross_wealth * (1 - 0.003) * (1 - 0.006))
    assert net.trading_costs_series.sum() == pytest.approx(0.009)
