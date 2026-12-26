from types import SimpleNamespace

import pandas as pd
import pytest

import application.trading.trading_service as service
from infrastructure import alpaca_keys
from trading_engine.simulated_broker import SimulatedBroker
from trading_engine.trading_models import Order, OrderSide

CONFIG = {"market_store_config": {"start_date": "2020-01-01"}, "strategies": [{"name": "only"}]}


class FakeOrchestrator:
    """Stands in for the replay: fixed targets, prices and orders."""
    def __init__(self, broker, **_):
        self.broker = broker
        self.last_target_weights = None

    def place_orders(self, rebalance_problem, dry_run=False):
        self.last_target_weights = pd.Series({"AAA": 0.6, "BBB": 0.0})
        self.broker.update_prices({"AAA": 100.0})
        orders = [Order("AAA", 60, OrderSide.BUY)]
        if not dry_run:
            self.broker.execute_orders(orders)
        return orders

    def latest_prices(self):
        return pd.Series({"AAA": 100.0})


@pytest.fixture
def fake_replay(monkeypatch):
    market_state = SimpleNamespace(current_date=lambda: pd.Timestamp("2026-12-22"))
    components = SimpleNamespace(market_state=market_state, portfolio=None, strategy=None, signals_factory=None,
                                 tax_lot_ledger=None, rebalance_problem=None)
    monkeypatch.setattr(service, "build_strategy_components", lambda *_: components)
    monkeypatch.setattr(service, "TradingOrchestrator", FakeOrchestrator)


def test_preview_computes_orders_without_sending_them(fake_replay, tmp_path):
    broker = SimulatedBroker(tmp_path / "acct.json", starting_cash=10_000.0)
    r = service.rebalance(CONFIG, broker)
    assert not r.submitted and r.strategy_name == "only" and r.reason == "manual"
    assert r.orders == [{"symbol": "AAA", "side": "buy", "quantity": 60, "estimated_value": 6000.0}]
    assert r.target_weights == {"AAA": 0.6}          # zero targets left out
    assert r.cash == 10_000.0 and r.positions == 0  # nothing traded
    assert r.to_dict()["as_of"] == "2026-12-22"


def test_submit_sends_the_orders(fake_replay, tmp_path):
    broker = SimulatedBroker(tmp_path / "acct.json", starting_cash=10_000.0)
    r = service.rebalance(CONFIG, broker, submit=True, reason="initial")
    assert r.submitted and r.reason == "initial"
    assert r.cash == 4_000.0 and r.positions == 1


def test_unknown_strategy_is_a_value_error():
    with pytest.raises(ValueError, match="No strategy 'missing'"):
        service.select_strategy({"strategies": [{"name": "a"}, {"name": "b"}]}, "missing")


def test_alpaca_broker_needs_keys(monkeypatch, tmp_path):
    monkeypatch.delenv("ALPACA_API_KEY", raising=False)
    monkeypatch.setattr(alpaca_keys, "KEYS_PATH", tmp_path / "keys.json")
    with pytest.raises(RuntimeError, match="ALPACA_API_KEY"):
        service.build_broker("alpaca")


def test_result_records_when_it_was_computed(fake_replay, tmp_path):
    r = service.rebalance(CONFIG, SimulatedBroker(tmp_path / "acct.json"))
    assert "computed_at" in r.to_dict()
