from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from domain.strategies.systematic_strategy import SystematicStrategy
from models.rebalance_problem import RebalanceProblem
from models.rebalance_solution import RebalanceSolution

UNIVERSE = ["A", "CASH", "B"]   # cash is found by name, not assumed last
WEIGHTS = pd.Series([0.6, 0.1, 0.3], index=UNIVERSE)


class Signal:
    """Uncorrelated assets with the same annual vol; cash has none."""
    def __init__(self, asset_vol):
        self.cov = np.diag([asset_vol ** 2, 0.0, asset_vol ** 2])

    def portfolio_vol(self, weights):
        return float(np.sqrt(weights @ self.cov @ weights))


def _rebalance(signal, optimizer_solution=None, universe=UNIVERSE, **rules):
    solution = optimizer_solution or RebalanceSolution(WEIGHTS, {}, 0.0, None)
    optimizer = SimpleNamespace(optimize=lambda context, signal: solution)
    problem = RebalanceProblem(investment_universe=universe, **{"vol_target": 0.15, **rules})
    context = SimpleNamespace(signals={"risk_return": signal}, cursor=0, investment_universe=universe)
    return SystematicStrategy(problem, optimizer).rebalance(context).target_weights


def test_volatile_portfolio_is_shrunk_to_the_target_and_cash_takes_the_rest():
    signal = Signal(0.40)
    weights = _rebalance(signal)
    assert signal.portfolio_vol(weights.to_numpy()) == pytest.approx(0.15)
    assert weights["A"] / weights["B"] == pytest.approx(2.0)
    assert weights.sum() == pytest.approx(1.0) and weights["CASH"] > WEIGHTS["CASH"]


def test_calm_portfolio_is_unchanged_unless_leverage_is_allowed():
    pd.testing.assert_series_equal(_rebalance(Signal(0.05)), WEIGHTS)
    grown = _rebalance(Signal(0.05), vol_max_leverage=1.5)
    np.testing.assert_allclose(grown, [0.9, -0.35, 0.45])


def test_net_exposure_is_kept_for_a_market_neutral_book():
    book = RebalanceSolution(pd.Series([0.8, 0.0, -0.8], index=UNIVERSE), {}, 0.0, None)
    assert _rebalance(Signal(0.40), book).sum() == pytest.approx(0.0)


def test_held_weights_and_strategies_without_a_target_are_not_scaled():
    held = RebalanceSolution.hold(WEIGHTS, UNIVERSE)
    pd.testing.assert_series_equal(_rebalance(Signal(0.40), held), WEIGHTS)
    pd.testing.assert_series_equal(_rebalance(Signal(0.40), vol_target=None), WEIGHTS)


def test_vol_target_without_cash_is_a_clear_error():
    solution = RebalanceSolution(pd.Series([0.5, 0.5], index=["A", "B"]), {}, 0.0, None)
    with pytest.raises(ValueError, match="cash_allocation"):
        _rebalance(Signal(0.40), solution, universe=["A", "B"])
