from typing import Any, Dict

from domain.signals.registry import signal_specs
from domain.strategies.registry import strategy_specs
from utils.lookback_windows import LOOKBACK_WINDOWS


def build_catalog() -> Dict[str, Any]:
    """The signals and strategy types the backend can run, for the UI (GET /catalog).
    A strategy's `signals` lists, in UI order, the signals declared to drive it;
    it is empty for strategies that allocate without a signal. `lookback_windows` maps
    each market frequency to its valid lookback keys and their length in bars."""
    signals = signal_specs()
    return {
        "signals": [
            {"key": s.key, "label": s.label, "config_keys": list(s.config_keys),
             "required_config": s.required_config}
            for s in signals
        ],
        "strategies": [
            {
                "key": st.key,
                "label": st.label,
                "signals": [s.key for s in signals if st.key in s.strategies] if st.uses_signals else [],
            }
            for st in strategy_specs()
        ],
        "lookback_windows": LOOKBACK_WINDOWS,
    }
