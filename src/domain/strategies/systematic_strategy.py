import logging
from dataclasses import replace

from domain.strategies.base_strategy import BaseStrategy
from domain.optimizers.target_weight_optimizer import TargetWeightOptimizer
from models.rebalance_problem import RebalanceProblem
from models.rebalance_context import RebalanceContext
from models.rebalance_solution import RebalanceSolution

from domain.strategies.registry import register_strategy

logger = logging.getLogger(__name__)

@register_strategy("systematic_strategy", "Systematic (optimizer)", order=10)
class SystematicStrategy(BaseStrategy):
    """ 
    Systematic strategy that is entirely driven by configuration files. 
    The strategy logic is determined by the signal source specified in the rebalance problem, 
    and the optimizer is applied to those signals to generate new weights.
    """
    def __init__(self, 
                 rebalance_problem: RebalanceProblem, 
                 optimizer: TargetWeightOptimizer = None):
        super().__init__(rebalance_problem, optimizer)
    
    def rebalance(self, rebalance_context: RebalanceContext) -> RebalanceSolution:
        """Calculate rebalance weights"""
        signal_key = self.rebalance_problem.signal_source
        active_signal = rebalance_context.signals.get(signal_key)
        
        if active_signal is None:
            logger.warning(
                "reason_code=signal_missing strategy=systematic signal_key=%s cursor=%s",
                signal_key,
                rebalance_context.cursor,
            )
            return RebalanceSolution.hold(rebalance_context.current_weights, rebalance_context.investment_universe)

        rebalance_solution = self.optimizer.optimize(
            rebalance_context, active_signal
        )
        logger.debug(
            "reason_code=signal_present strategy=systematic signal_key=%s cursor=%s",
            signal_key,
            rebalance_context.cursor,
        )

        if self.rebalance_problem.vol_target is None or rebalance_solution.held:
            return rebalance_solution
        return replace(rebalance_solution, target_weights=self._apply_vol_targeting(
            active_signal, rebalance_solution.target_weights))
