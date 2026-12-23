import json
import uuid
from collections.abc import Mapping
from datetime import datetime
from pathlib import Path

from trading_engine.trading_broker import TradingBroker
from trading_engine.trading_models import Order, OrderSide, Position, Trade, TradingPortfolio


class SimulatedBroker(TradingBroker):
    """Paper account kept on disk: fills every order in full at the latest price, no commission.

    The account (cash and positions) is saved to `state_path` after each fill, so it carries
    over between runs the way a real account would.
    """

    def __init__(self, state_path: str | Path, starting_cash: float = 100_000.0):
        self._path = Path(state_path)
        self._prices: dict[str, float] = {}
        self.trades: list[Trade] = []
        if self._path.exists():
            state = json.loads(self._path.read_text())
            self._portfolio = TradingPortfolio(
                cash=state["cash"],
                positions={s: Position(**p) for s, p in state["positions"].items()},
            )
        else:
            self._portfolio = TradingPortfolio(cash=starting_cash)

    def update_prices(self, prices: Mapping[str, float]) -> None:
        self._prices.update({s: float(p) for s, p in prices.items()})
        for symbol, position in self._portfolio.positions.items():
            if symbol in self._prices:
                position.market_price = self._prices[symbol]

    def get_portfolio(self) -> TradingPortfolio:
        return self._portfolio

    def execute_orders(self, orders: list[Order]) -> list[Trade]:
        """Fill each order at its limit price if set, else the latest price; then save the account."""
        filled = []
        for order in orders:
            price = order.price if order.price is not None else self._prices.get(order.symbol)
            if price is None:
                raise ValueError(f"No price for {order.symbol}: call update_prices first")
            signed_qty = order.quantity if order.side == OrderSide.BUY else -order.quantity
            self._fill(order.symbol, signed_qty, price)
            trade = Trade(trade_id=uuid.uuid4().hex, trade_date=datetime.now(), symbol=order.symbol,
                          quantity=order.quantity, price=price, side=order.side)
            self.trades.append(trade)
            filled.append(trade)
        self._save()
        return filled

    def _fill(self, symbol: str, signed_qty: float, price: float) -> None:
        self._portfolio.cash -= signed_qty * price
        position = self._portfolio.positions.get(symbol)
        if position is None:
            self._portfolio.positions[symbol] = Position(symbol, signed_qty, price, price)
            return
        new_qty = position.quantity + signed_qty
        if abs(new_qty) < 1e-9:
            del self._portfolio.positions[symbol]
            return
        if signed_qty * position.quantity > 0:  # adding to the position: average the cost
            position.average_cost = (position.average_cost * position.quantity + price * signed_qty) / new_qty
        position.quantity = new_qty
        position.market_price = price

    def _save(self) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        state = {
            "cash": self._portfolio.cash,
            "positions": {s: vars(p) for s, p in self._portfolio.positions.items()},
        }
        self._path.write_text(json.dumps(state, indent=2))
