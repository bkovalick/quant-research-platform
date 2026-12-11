import pandas as pd

from domain.optimizers.base_optimizer import BaseOptimizer
from domain.signals.signals import Signals
from models.rebalance_context import RebalanceContext
from models.rebalance_solution import RebalanceSolution


class FixedWeightOptimizer(BaseOptimizer):
    """Keeps the current weights: the optimizer for strategies that don't trade on signals."""
    def __init__(self):
        super().__init__()

    def optimize(self,
                 rebalance_context: RebalanceContext,
                 active_signal: Signals = None) -> RebalanceSolution:
        return RebalanceSolution(
            target_weights=pd.Series(
                rebalance_context.current_weights,
                index=rebalance_context.investment_universe,
            ),
            sell_allocations={},
            realized_tax_cost=0.0,
            tracking_error=0.0
        )
