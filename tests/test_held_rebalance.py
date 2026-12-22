"""A strategy that can't trade keeps its weights, and the engine must not leverage them again."""
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from domain.market_state import MarketState
from domain.portfolio.portfolio import Portfolio
from domain.strategies.inverse_vol_strategy import InverseVolStrategy
from domain.strategies.mean_reversion_strategy import MeanReversionStrategy
from domain.strategies.pairs_trading_strategy import PairsTradingStrategy
from domain.strategies.systematic_strategy import SystematicStrategy
from domain.strategies.vix_basis_strategy import VixBasisStrategy
from models.market_config import MarketStateConfig
from models.rebalance_problem import RebalanceProblem
from models.rebalance_solution import RebalanceSolution
from simulation.backtesting_engine import BacktestingEngine


class EqualWeightOptimizer:
    def optimize(self, context, signal):
        n = len(context.investment_universe)
        return RebalanceSolution(pd.Series(1 / n, index=context.investment_universe), {}, 0.0, None)


def _gross_after_each_rebalance(universe, signals_by_step, leverage=1.5):
    """Flat prices, so weights only move when the engine trades."""
    dates = pd.bdate_range("2024-01-01", periods=5 + len(signals_by_step))
    state = MarketState(
        SimpleNamespace(prices=pd.DataFrame(100.0, index=dates, columns=universe), sp500_membership=None),
        MarketStateConfig.from_dict({"market_frequency": "d", "lookback_window_key": "1w",
                                     "investment_universe": universe}),
    )
    problem = RebalanceProblem(investment_universe=universe, rebalance_frequency="daily", leverage=leverage,
                               initial_weights={t: 1 / len(universe) for t in universe})
    steps = iter(signals_by_step)
    signals = SimpleNamespace(update=lambda cursor, date: None, build_signals=lambda: next(steps))
    portfolio = Portfolio()
    BacktestingEngine(portfolio, SystematicStrategy(problem, EqualWeightOptimizer()), state, signals).run_backtest(problem)
    return portfolio.weights_frame.abs().sum(axis=1).iloc[-len(signals_by_step):].tolist()


SIGNAL = {"risk_return": object()}


def test_leverage_is_applied_once_when_the_strategy_then_holds():
    assert _gross_after_each_rebalance(["A", "B"], [SIGNAL, {}, {}, SIGNAL]) == pytest.approx([1.5] * 4)


def test_leverage_still_applies_when_the_new_target_equals_the_current_weights():
    assert _gross_after_each_rebalance(["A"], [SIGNAL, SIGNAL]) == pytest.approx([1.5, 1.5])


@pytest.mark.parametrize("strategy", [SystematicStrategy, MeanReversionStrategy, PairsTradingStrategy,
                                      InverseVolStrategy, VixBasisStrategy])
def test_missing_signal_is_a_hold(strategy):
    context = SimpleNamespace(signals={}, cursor=0, investment_universe=["A", "B"],
                              current_weights=pd.Series({"A": 0.9, "B": 0.6}))
    solution = strategy(RebalanceProblem(investment_universe=["A", "B"])).rebalance(context)
    assert solution.held
    np.testing.assert_array_equal(solution.target_weights, [0.9, 0.6])
