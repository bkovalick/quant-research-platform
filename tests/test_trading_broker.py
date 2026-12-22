from types import SimpleNamespace

import pytest
from alpaca.trading.requests import LimitOrderRequest, MarketOrderRequest

from trading_engine.trading_broker import LiveTradingBroker, PaperTradingBroker
from trading_engine.trading_client import AlpacaTradingClient
from trading_engine.trading_models import Order, OrderSide


class FakeAlpacaApi:
    def __init__(self):
        self.requests = []

    def submit_order(self, order_data):
        self.requests.append(order_data)
        return SimpleNamespace(id=len(self.requests))

    def get_account(self):
        return SimpleNamespace(cash="2500.50")

    def get_all_positions(self):
        return [
            SimpleNamespace(symbol="AAPL", qty="10", avg_entry_price="100", current_price="110"),
            SimpleNamespace(symbol="SPY", qty="-2", avg_entry_price="500", current_price=None),
        ]


def _client(paper=True):
    client = AlpacaTradingClient("key", "secret", paper=paper)
    client._trading_client = FakeAlpacaApi()
    return client


def test_price_selects_limit_order_and_no_price_selects_market_order():
    client = _client()

    PaperTradingBroker(client).execute_orders([
        Order(symbol="AAPL", quantity=1.5, side=OrderSide.BUY),
        Order(symbol="SPY", quantity=2, side=OrderSide.SELL, price=600.0),
    ])

    market, limit = client._trading_client.requests
    assert type(market) is MarketOrderRequest
    assert (market.qty, market.side.value) == (1.5, "buy")
    assert type(limit) is LimitOrderRequest
    assert (limit.limit_price, limit.side.value) == (600.0, "sell")


@pytest.mark.parametrize("broker_type, paper", [(PaperTradingBroker, False),
                                                (LiveTradingBroker, True)])
def test_broker_rejects_client_for_the_other_environment(broker_type, paper):
    with pytest.raises(ValueError, match="requires a client"):
        broker_type(_client(paper=paper))


def test_portfolio_is_read_from_the_account():
    portfolio = PaperTradingBroker(_client()).get_portfolio()

    assert portfolio.cash == 2500.50
    assert portfolio.positions["AAPL"].unrealized_pnl == 100.0
    assert portfolio.positions["SPY"].quantity == -2.0
    assert portfolio.positions["SPY"].unrealized_pnl is None
