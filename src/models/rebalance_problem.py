from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Dict, List, Optional

from models.market_config import MarketStateConfig, MarketStoreConfig
from models.rebalance_config import RebalanceProblemConfig

if TYPE_CHECKING:
    from domain.market_state import MarketState


@dataclass(frozen=True)
class RebalanceProblem:
    """Everything the strategy and optimizer need to know to rebalance."""
    investment_universe: List[str]
    initial_weights: Dict[str, float] = field(default_factory=dict)
    cash_allocation: float = 0.0
    transaction_cost: float = 0.0
    asset_class_map: Optional[dict] = None
    sector_map: Optional[dict] = None

    strategy_type: Optional[str] = None
    optimizer_type: Optional[str] = None
    signal_source: str = "risk_return"
    monitoring_type: str = "long_only"
    rebalance_frequency: Optional[str] = None
    apply_tax_objective: bool = False
    leverage: float = 1.0
    financing_spread: float = 0.005

    # Same names as ConstraintsConfig
    risk_aversion: float = 1.0
    turnover_limit: Optional[float] = None
    min_position_size: Optional[float] = None
    max_position_size: Optional[float] = None
    asset_class_constraints: Optional[Dict[str, List[float]]] = None
    sector_constraints: Optional[Dict[str, List[float]]] = None
    concentration_strength: float = 1.0
    optimizer_vol_constraint: Optional[float] = None
    max_long: Optional[float] = None
    max_short: Optional[float] = None
    max_beta_exposure: Optional[float] = None
    turnover_aversion: Optional[float] = None

    # Same names as StrategyRulesConfig
    vol_target: Optional[float] = None
    vol_max_leverage: float = 1.0

    @classmethod
    def from_config(cls,
                    config: RebalanceProblemConfig,
                    market_state: MarketState,
                    store_config: MarketStoreConfig,
                    state_config: MarketStateConfig) -> RebalanceProblem:
        return cls(
            investment_universe=market_state.investment_universe,
            initial_weights=_initial_weights(config, market_state, store_config, state_config),
            cash_allocation=state_config.cash_allocation,
            transaction_cost=store_config.transaction_cost,
            asset_class_map=market_state.asset_class_map,
            sector_map=market_state.sector_map,
            strategy_type=config.strategy_type,
            optimizer_type=config.optimizer_type,
            signal_source=config.signal_source,
            monitoring_type=config.monitoring_type,
            rebalance_frequency=config.rebalance_frequency,
            apply_tax_objective=config.apply_tax_objective,
            leverage=config.leverage,
            financing_spread=config.financing_spread,
            **vars(config.constraints),
            **vars(config.strategy_rules),
        )

    @property
    def n_assets(self) -> int:
        return len(self.investment_universe)

    @property
    def cash_index(self) -> Optional[int]:
        return next((i for i, t in enumerate(self.investment_universe) if t.upper() == "CASH"), None)

    @property
    def has_cash(self) -> bool:
        return self.cash_index is not None

    @property
    def net_exposure(self) -> float:
        if self.max_long is None or self.max_short is None:
            return 1.0
        return self.max_long - self.max_short

    @property
    def gross_exposure(self) -> float:
        if self.max_long is None or self.max_short is None:
            return 1.0
        return self.max_long + self.max_short


def _initial_weights(config: RebalanceProblemConfig,
                     market_state: MarketState,
                     store_config: MarketStoreConfig,
                     state_config: MarketStateConfig) -> Dict[str, float]:
    """Starting weights: market caps, else the configured weights, else equal weight around any cash."""
    if store_config.apply_market_caps:
        market_caps = market_state.market_caps
        return (market_caps / market_caps.sum()).to_dict()

    tickers, cash = market_state.investment_universe, state_config.cash_allocation
    weights = config.initial_weights
    if not weights:
        n = len(tickers)
        weights = [(1 - cash) / (n - 1)] * (n - 1) + [cash] if cash > 0 else [1 / n] * n
    return dict(zip(tickers, weights)) if isinstance(weights, list) else weights
