import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from domain.signals.registry import signal_specs
from domain.strategies.registry import get_strategy_spec, strategy_specs
from models.market_config import MarketStateConfig
from services.catalog import build_catalog
from services.signals_factory import check_signal_settings


def test_every_signal_drives_a_registered_strategy():
    strategy_keys = {s.key for s in strategy_specs()}
    for spec in signal_specs():
        assert spec.strategies, f"{spec.key} names no strategy, so the UI can never select it"
        unknown = set(spec.strategies) - strategy_keys
        assert not unknown, f"{spec.key} names unregistered strategies {unknown}"


def test_every_signal_using_strategy_has_a_signal():
    catalog = build_catalog()
    for strategy in catalog["strategies"]:
        if get_strategy_spec(strategy["key"]).uses_signals:
            assert strategy["signals"], f"{strategy['key']} uses signals but no signal names it"


def test_catalog_matches_the_ui_lists_it_replaces():
    catalog = build_catalog()
    assert [s["key"] for s in catalog["signals"]] == [
        "risk_return", "mean_reversion", "moving_average", "volatility_forecast",
        "momentum", "ml_cross_sectional", "black_litterman", "pairs_trading", "vix_basis",
    ]
    assert {s["key"]: s["signals"] for s in catalog["strategies"]} == {
        "systematic_strategy": ["risk_return", "mean_reversion", "moving_average", "volatility_forecast",
                                "momentum", "ml_cross_sectional", "black_litterman"],
        "mean_reversion_strategy": ["moving_average"],
        "pairs_trading_strategy": ["pairs_trading"],
        "vix_basis_strategy": ["vix_basis"],
        "inverse_vol_strategy": ["volatility_forecast"],
        "fwp_strategy": [],
        "ewp_strategy": [],
    }
    # dict order is the UI's dropdown order
    assert list({s["key"]: None for s in catalog["strategies"]}) == [
        "systematic_strategy", "mean_reversion_strategy", "pairs_trading_strategy",
        "vix_basis_strategy", "inverse_vol_strategy", "fwp_strategy", "ewp_strategy",
    ]


def test_unknown_strategy_type_is_rejected():
    with pytest.raises(ValueError, match="Unknown strategy type: nope"):
        get_strategy_spec("nope")


def test_catalog_lookbacks_are_the_ones_a_run_accepts():
    for frequency, windows in build_catalog()["lookback_windows"].items():
        for key, bars in windows.items():
            config = MarketStateConfig.from_dict({"market_frequency": frequency, "lookback_window_key": key})
            assert config.lookback_window == bars


REQUIRED = [s for s in signal_specs() if s.required_config]


def _strategy(spec, signals_config):
    return {"rebalance_problem": {"strategy_type": spec.strategies[0], "signal_source": spec.key},
            "signals_config": signals_config}


def test_signals_that_need_settings():
    assert {s.key for s in REQUIRED} == {"ml_cross_sectional", "black_litterman", "pairs_trading", "vix_basis"}


@pytest.mark.parametrize("spec", REQUIRED, ids=lambda s: s.key)
@pytest.mark.parametrize("empty", [None, {}])
def test_signal_without_its_settings_is_rejected(spec, empty):
    with pytest.raises(ValueError, match=spec.required_config):
        check_signal_settings(_strategy(spec, empty))
    with pytest.raises(ValueError, match=spec.required_config):
        check_signal_settings(_strategy(spec, {spec.required_config: empty}))
    check_signal_settings(_strategy(spec, {spec.required_config: {"any": 1}}))


def test_signals_with_defaults_and_signal_free_strategies_need_no_settings():
    for spec in signal_specs():
        if not spec.required_config:
            check_signal_settings(_strategy(spec, None))
    check_signal_settings({"rebalance_problem": {"strategy_type": "ewp_strategy",
                                                 "signal_source": "ml_cross_sectional"}})
