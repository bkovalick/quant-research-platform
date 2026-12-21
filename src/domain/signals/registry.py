"""
Signals register themselves here with @register_signal, and SignalFactory and the
UI catalog (GET /catalog) read the registry, so adding a signal is one new file in
domain/signals: no factory, controller or frontend edit.

How a registered signal is built: if the class defines a `build(cls, ctx)` classmethod,
the factory calls it (return None when the strategy's config doesn't call for the
signal); otherwise it calls `cls(ctx.market_state, ctx.signals_config)`. `ctx` is a
services.signals_factory.SignalBuildContext.
"""
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

from utils.discovery import import_submodules


@dataclass(frozen=True)
class SignalSpec:
    key: str
    label: str
    cls: type
    # signals_config keys this signal reads. The UI drops other signals' keys when
    # the signal source changes, and keeps these.
    config_keys: Tuple[str, ...]
    # strategy types (see domain.strategies.registry) this signal can drive
    strategies: Tuple[str, ...]
    # position in the UI's signal list; lower comes first
    order: int
    # signals_config block the signal can't run without; None if it runs on defaults
    required_config: Optional[str] = None


SIGNALS_REGISTRY: Dict[str, SignalSpec] = {}


def register_signal(key: str,
                    label: str,
                    strategies: Tuple[str, ...] = ("systematic_strategy",),
                    config_keys: Tuple[str, ...] = (),
                    order: int = 100,
                    required_config: Optional[str] = None):
    def decorator(cls):
        if key in SIGNALS_REGISTRY and SIGNALS_REGISTRY[key].cls is not cls:
            raise ValueError(f"Signal key {key!r} is registered twice "
                             f"({SIGNALS_REGISTRY[key].cls.__name__} and {cls.__name__})")
        SIGNALS_REGISTRY[key] = SignalSpec(key, label, cls, tuple(config_keys), tuple(strategies), order,
                                           required_config)
        return cls
    return decorator


_discovered = False


def signal_specs() -> List[SignalSpec]:
    """Every registered signal, in UI order. Imports the domain.signals package first."""
    global _discovered
    if not _discovered:
        import_submodules("domain.signals")
        _discovered = True
    return sorted(SIGNALS_REGISTRY.values(), key=lambda s: (s.order, s.key))
