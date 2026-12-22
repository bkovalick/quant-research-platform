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
        return RebalanceSolution.hold(rebalance_context.current_weights, rebalance_context.investment_universe)
