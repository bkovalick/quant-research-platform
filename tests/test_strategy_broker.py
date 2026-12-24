"""Several strategies sharing one Alpaca account, each seeing only its own cash and shares."""
from types import SimpleNamespace

import pandas as pd
import pytest

from infrastructure.trading_data_gateway import TradingDataGateway
from trading_engine.strategy_broker import StrategyBroker
from trading_engine.trading_broker import PaperTradingBroker
from trading_engine.trading_client import AlpacaTradingClient
from trading_engine.trading_models import Order, OrderSide
from trading_engine.trading_orchestrator import build_orders

PRICES = {"AAPL": 250.0, "MSFT": 500.0, "XOM": 110.0, "JNJ": 150.0}


class FakeAlpacaApi:
    """One combined position per symbol, like the real account. Orders wait until fill() is called."""

    def __init__(self):
        self.orders, self.shares, self.reject = {}, {}, None

    def submit_order(self, order_data):
        if order_data.symbol == self.reject:
            raise RuntimeError(f"{order_data.symbol} rejected")
        order = SimpleNamespace(id=f"alpaca-{len(self.orders) + 1}", symbol=order_data.symbol, side=order_data.side,
                                qty=order_data.qty, status=SimpleNamespace(value="accepted"),
                                filled_qty="0", filled_avg_price=None)
        self.orders[order.id] = order
        return order

    def fill(self, share=1.0):
        for o in self.orders.values():
            if o.status.value == "accepted":
                o.filled_qty, o.filled_avg_price = str(o.qty * share), str(PRICES[o.symbol])
                o.status = SimpleNamespace(value="filled" if share == 1.0 else "partially_filled")
                signed = o.qty * share * (1 if o.side.value == "buy" else -1)
                self.shares[o.symbol] = self.shares.get(o.symbol, 0.0) + signed

    def get_order_by_id(self, order_id):
        return self.orders[order_id]

    def get_account(self):
        return SimpleNamespace(cash="1000000")

    def get_all_positions(self):
        return [SimpleNamespace(symbol=s, qty=str(q), avg_entry_price="1", current_price=str(PRICES[s]),
                                lastday_price="1") for s, q in self.shares.items() if abs(q) > 1e-9]


@pytest.fixture
def api():
    return FakeAlpacaApi()


@pytest.fixture
def store(tmp_path):
    store = TradingDataGateway(tmp_path / "trading.db")
    store.add_deployment("one")
    store.add_deployment("two")
    return store


def _broker(api, store, deployment):
    client = AlpacaTradingClient("key", "secret", paper=True)
    client._trading_client = api
    return StrategyBroker(PaperTradingBroker(client), store, deployment)


def _rebalance(broker, targets):
    orders = build_orders(pd.Series(targets), pd.Series(PRICES), broker.get_portfolio())
    broker.execute_orders(orders)
    return {(o.side.value, o.symbol) for o in orders}


def _shares(broker):
    return {s: round(p.quantity, 4) for s, p in broker.get_portfolio().positions.items()}


def test_a_new_strategy_starts_with_100k_and_no_shares(api, store):
    portfolio = _broker(api, store, "one").get_portfolio()
    assert portfolio.cash == 100_000 and portfolio.positions == {}


def test_strategies_holding_the_same_stock_only_trade_their_own_shares(api, store):
    one, two = _broker(api, store, "one"), _broker(api, store, "two")
    _rebalance(one, {"AAPL": 0.5, "MSFT": 0.5})
    api.fill()
    assert _rebalance(two, {"AAPL": 0.4, "XOM": 0.6}) == {("buy", "AAPL"), ("buy", "XOM")}   # sells nothing of one's
    api.fill()
    twos_shares = _shares(two)
    assert api.shares["AAPL"] == pytest.approx(_shares(one)["AAPL"] + twos_shares["AAPL"])

    _rebalance(one, {"JNJ": 0.5, "MSFT": 0.5})
    api.fill()
    assert "AAPL" not in _shares(one) and _shares(two) == twos_shares


def test_cash_and_value_follow_the_fills(api, store):
    broker = _broker(api, store, "one")
    broker.execute_orders([Order("AAPL", 100, OrderSide.BUY)])
    assert broker.get_portfolio().cash == 100_000          # sent, not filled yet
    api.fill(share=0.4)
    portfolio = broker.get_portfolio()
    assert portfolio.cash == 90_000 and portfolio.positions["AAPL"].quantity == 40
    assert portfolio.positions["AAPL"].previous_close == 1.0   # prices come from the account


def test_orders_sent_before_a_failure_are_still_saved(api, store):
    broker, api.reject = _broker(api, store, "one"), "MSFT"
    with pytest.raises(RuntimeError, match="MSFT rejected"):
        broker.execute_orders([Order(s, 10, OrderSide.BUY) for s in ("AAPL", "MSFT", "XOM")])
    api.fill()
    assert _shares(broker) == {"AAPL": 10}


def test_wont_send_more_while_its_own_orders_are_open(api, store):
    one, two = _broker(api, store, "one"), _broker(api, store, "two")
    one.execute_orders([Order("AAPL", 10, OrderSide.BUY)])
    with pytest.raises(RuntimeError, match="haven't finished"):
        one.execute_orders([Order("AAPL", 10, OrderSide.BUY)])
    two.execute_orders([Order("AAPL", 10, OrderSide.BUY)])     # another strategy's orders don't matter


def test_holdings_survive_a_restart(api, store, tmp_path):
    _broker(api, store, "one").execute_orders([Order("AAPL", 10, OrderSide.BUY)])
    api.fill()
    assert _shares(_broker(api, TradingDataGateway(tmp_path / "trading.db"), "one")) == {"AAPL": 10}


def test_unknown_deployment_is_an_error(api, store):
    with pytest.raises(ValueError, match="No deployment named three"):
        _broker(api, store, "three").get_portfolio()


def test_unknown_deployment_sends_nothing(api, store):
    with pytest.raises(ValueError, match="No deployment named three"):
        _broker(api, store, "three").execute_orders([Order("AAPL", 10, OrderSide.BUY)])
    assert api.orders == {}
