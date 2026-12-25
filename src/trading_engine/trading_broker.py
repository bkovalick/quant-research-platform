from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Mapping
from typing import TYPE_CHECKING

from trading_engine.trading_models import Order, TradingPortfolio

if TYPE_CHECKING:  # alpaca is only needed for the Alpaca brokers, not the simulated one
    from alpaca.trading.models import Order as AlpacaOrder
    from trading_engine.trading_client import AlpacaTradingClient


class TradingBroker(ABC):
    @abstractmethod
    def execute_orders(self, orders: list[Order]) -> list:
        """Submit the orders and return the broker's acknowledgements."""

    @abstractmethod
    def get_portfolio(self) -> TradingPortfolio:
        """Retrieve the current portfolio."""

    def update_prices(self, prices: Mapping[str, float]) -> None:
        """Latest prices from the market data. Real brokers have their own quotes and ignore them."""


class AlpacaBroker(TradingBroker):
    paper: bool

    def __init__(self, client: AlpacaTradingClient):
        if client.paper != self.paper:
            raise ValueError(f"{type(self).__name__} requires a client with paper={self.paper}")

        self._client = client
        self._total_orders: list[Order] = []
        self._submitted_orders: list[AlpacaOrder] = []

    def execute_orders(self, orders: list[Order]) -> list[AlpacaOrder]:
        """Submit orders in sequence, stopping at the first failure."""
        submitted = []
        for order in orders:
            self._total_orders.append(order)
            response = self._client.submit_order(order)
            self._submitted_orders.append(response)
            submitted.append(response)
        return submitted

    def get_portfolio(self) -> TradingPortfolio:
        return self._client.get_portfolio()

    def get_order(self, order_id: str) -> AlpacaOrder:
        """An order as it stands now: its status and how much has filled."""
        return self._client.get_order(order_id)


class LiveTradingBroker(AlpacaBroker):
    paper = False


class PaperTradingBroker(AlpacaBroker):
    paper = True