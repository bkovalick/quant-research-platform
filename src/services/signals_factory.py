from functools import cached_property
from typing import Any, Dict, Optional
from datetime import datetime

from domain.machine_learning.cross_sectional_model import CrossSectionalModel
from domain.machine_learning.feature_builder import FeatureBuilder
from domain.signals.machine_learning_signals import MLPredictorSignalsState
from domain.signals.registry import signal_specs
from domain.strategies.registry import get_strategy_spec
from models.signals_config import SignalsConfig
from domain.market_state import MarketState


def check_signal_settings(strategy_cfg: Dict[str, Any]) -> None:
    """Raise if the strategy's signal needs a signals_config block that is missing or empty.
    Without this the signal is never built (or falls back to historical means) and the
    backtest completes looking normal."""
    problem = strategy_cfg.get("rebalance_problem") or {}
    if not get_strategy_spec(problem.get("strategy_type")).uses_signals:
        return
    source = problem.get("signal_source", "risk_return")
    spec = next((s for s in signal_specs() if s.key == source), None)
    if spec is None:
        raise ValueError(f"Unknown signal_source: {source!r}")
    if spec.required_config and not (strategy_cfg.get("signals_config") or {}).get(spec.required_config):
        raise ValueError(
            f"The {spec.label} signal has no settings. Add signals_config.{spec.required_config}, "
            f"or pick the signal in the Strategy Lab to start from defaults."
        )


class SignalBuildContext:
    """What a signal's `build(cls, ctx)` hook can use. State shared between signals
    is built lazily, once, and only when a signal asks for it."""

    def __init__(self, signals_config: SignalsConfig, market_state: MarketState):
        self.signals_config = signals_config
        self.market_state = market_state

    @cached_property
    def ml_state(self) -> Optional[MLPredictorSignalsState]:
        """Feature matrix, model and cached scores shared by the ML and Black-Litterman
        signals; None when the strategy has no ml_signals_config."""
        ml_config = self.signals_config.ml_signals_config
        if ml_config is None:
            return None
        feature_builder = FeatureBuilder(
            self.market_state,
            self.market_state.market_frequency,
            ml_config.features
        )
        feature_builder.precompute(ml_config.horizon)
        return MLPredictorSignalsState(ml_config, feature_builder, CrossSectionalModel(ml_config))


class SignalFactory:
    """Builds every registered signal (see domain.signals.registry) that the strategy's
    signals_config supports, keyed by signal key (rebalance_problem.signal_source)."""

    def __init__(self,
                 signals_config: SignalsConfig,
                 market_state: MarketState):
        self._signals: Dict[str, Any] = {}
        if signals_config is None:
            return

        ctx = SignalBuildContext(signals_config, market_state)
        for spec in signal_specs():
            build = getattr(spec.cls, "build", None)
            signal = build(ctx) if build is not None else spec.cls(market_state, signals_config)
            if signal is not None:
                self._signals[spec.key] = signal

    def update(self,
               cursor: int,
               as_of_date: datetime) -> None:
        """Update the signals state based on the current market state."""
        for signal in self._signals.values():
            if hasattr(signal, "update"):
                signal.update(cursor, as_of_date)

    def get_diagnostics(self) -> Dict[str, Any]:
        """Get diagnostics information from all signals."""
        diagnostics: Dict[str, Any] = {}
        for signal in self._signals.values():
            if hasattr(signal, "get_diagnostics"):
                diagnostics.update(signal.get_diagnostics())
        return diagnostics

    def build_signals(self) -> Dict[str, Any]:
        return self._signals
