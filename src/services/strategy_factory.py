import abc
from domain.optimizers.target_weight_optimizer import TargetWeightOptimizer
from domain.strategies.registry import get_strategy_spec
from models.rebalance_problem import RebalanceProblem

class BaseStrategyFactory(abc.ABC):
    """Interface for optimizer factories."""
    @abc.abstractmethod
    def create_strategy(self, rebalance_problem: RebalanceProblem, optimizer: TargetWeightOptimizer):
        ...

class StrategyFactory(BaseStrategyFactory):
    """Concrete implementation of a strategy factory. Strategies are looked up in the
    registry they add themselves to (see domain.strategies.registry)."""
    @classmethod
    def create_strategy(cls,
                        rebalance_problem: RebalanceProblem,
                        optimizer: TargetWeightOptimizer=None):
        strategy = get_strategy_spec(rebalance_problem.strategy_type).cls
        return strategy(rebalance_problem, optimizer)
