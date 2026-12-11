"""
Strategies register themselves here with @register_strategy; StrategyFactory and the
UI catalog (GET /catalog) read the registry. Which signals a strategy accepts is
declared on the signals (register_signal(strategies=...)), not here.
"""
from dataclasses import dataclass
from typing import Dict, List

from utils.discovery import import_submodules


@dataclass(frozen=True)
class StrategySpec:
    key: str
    label: str
    cls: type
    # False for strategies that allocate without any signal (fixed / equal weight)
    uses_signals: bool
    order: int


STRATEGIES_REGISTRY: Dict[str, StrategySpec] = {}


def register_strategy(key: str, label: str, uses_signals: bool = True, order: int = 100):
    def decorator(cls):
        if key in STRATEGIES_REGISTRY and STRATEGIES_REGISTRY[key].cls is not cls:
            raise ValueError(f"Strategy key {key!r} is registered twice "
                             f"({STRATEGIES_REGISTRY[key].cls.__name__} and {cls.__name__})")
        STRATEGIES_REGISTRY[key] = StrategySpec(key, label, cls, uses_signals, order)
        return cls
    return decorator


_discovered = False


def strategy_specs() -> List[StrategySpec]:
    """Every registered strategy, in UI order. Imports the domain.strategies package first."""
    global _discovered
    if not _discovered:
        import_submodules("domain.strategies")
        _discovered = True
    return sorted(STRATEGIES_REGISTRY.values(), key=lambda s: (s.order, s.key))


def get_strategy_spec(key: str) -> StrategySpec:
    strategy_specs()
    spec = STRATEGIES_REGISTRY.get(key)
    if spec is None:
        raise ValueError(f"Unknown strategy type: {key}")
    return spec
