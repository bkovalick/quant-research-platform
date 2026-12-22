import abc
import pandas as pd

from models.rebalance_problem import RebalanceProblem
from models.rebalance_context import RebalanceContext
from models.rebalance_solution import RebalanceSolution
from domain.signals.signals import Signals
from domain.optimizers.target_weight_optimizer import TargetWeightOptimizer

class BaseStrategy(abc.ABC):
    """Base interface for all portfolio strategies.
    """
    def __init__(self, rebalance_problem: RebalanceProblem, optimizer=None):
        self.rebalance_problem = rebalance_problem
        self.optimizer = optimizer or TargetWeightOptimizer()

    def get_diagnostics(self) -> dict:
        """
        Returns a dictionary of strategy-specific diagnostic data (e.g. caches).
        Should be overridden by subclasses if they generate diagnostics.
        """
        return {}

    @abc.abstractmethod
    def rebalance(self, rebalance_context: RebalanceContext) -> RebalanceSolution:
        raise NotImplementedError("Derived classes must implement 'rebalance' method")

    def _apply_vol_targeting(self, signals: Signals, weights: pd.Series) -> pd.Series:
        """Scale the non-cash weights toward vol_target, by at most vol_max_leverage. Cash takes what's left."""
        problem = self.rebalance_problem
        if not problem.has_cash:
            raise ValueError("vol_target needs CASH in the universe: set cash_allocation above 0")
        vol = signals.portfolio_vol(weights.to_numpy(dtype=float))
        if not vol > 0:
            return weights
        scaled = weights * min(problem.vol_target / vol, problem.vol_max_leverage)
        scaled.iloc[problem.cash_index] += weights.sum() - scaled.sum()
        return scaled
