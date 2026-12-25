from __future__ import annotations

from typing import TYPE_CHECKING

from trading_engine.trading_broker import AlpacaBroker, TradingBroker
from trading_engine.trading_models import Order, TradingPortfolio

if TYPE_CHECKING:
    from infrastructure.trading_data_gateway import TradingDataGateway


class StrategyBroker(TradingBroker):
    """The shared Alpaca account as one strategy sees it: its own cash and shares, nobody else's."""
    def __init__(self, broker: AlpacaBroker, store: TradingDataGateway, deployment: str):
        self._broker = broker
        self._store = store
        self._deployment = deployment

    def get_portfolio(self) -> TradingPortfolio:
        self._update_fills()
        portfolio = TradingPortfolio(cash=self._store.starting_cash(self._deployment))
        for symbol, quantity, price in self._store.fills(self._deployment):
            portfolio.apply_fill(symbol, quantity, price)

        market = self._broker.get_portfolio().positions
        for symbol, position in portfolio.positions.items():
            if symbol in market:
                position.market_price = market[symbol].market_price
                position.previous_close = market[symbol].previous_close
        return portfolio

    def execute_orders(self, orders: list[Order]) -> list:
        """Send the orders one at a time, saving each before the next, so a failure partway loses none."""
        self.check_can_send()
        sent = []
        for order in orders:
            ack = self._broker.execute_orders([order])[0]
            self._store.save_order(str(ack.id), self._deployment, order.symbol, order.side.value, order.quantity)
            sent.append(ack)
        return sent

    def check_can_send(self) -> None:
        """Raise if the deployment is unknown, or its last orders haven't finished."""
        self._store.starting_cash(self._deployment)   # raises for an unknown deployment
        self._update_fills()
        still_open = self._store.open_orders(self._deployment)
        if still_open:
            raise RuntimeError(f"{self._deployment} has {len(still_open)} orders that haven't finished; "
                               "wait for them, or it would trade the same change twice")

    def _update_fills(self) -> None:
        """Update the status of all open orders for this deployment."""
        for order_id in self._store.open_orders(self._deployment):
            order = self._broker.get_order(order_id)
            self._store.update_order(order_id, order.status.value, float(order.filled_qty or 0),
                                     float(order.filled_avg_price) if order.filled_avg_price else None)
