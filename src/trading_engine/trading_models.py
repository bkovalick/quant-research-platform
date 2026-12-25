import math
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum


class OrderSide(str, Enum):
    BUY = "buy"
    SELL = "sell"


class TimeInForce(str, Enum):
    DAY = "day"
    GTC = "gtc"


@dataclass(frozen=True)
class Order:
    symbol: str
    quantity: float
    side: OrderSide
    time_in_force: TimeInForce = TimeInForce.DAY
    price: float | None = None  # limit price; None means a market order

    def __post_init__(self) -> None:
        if not self.symbol:
            raise ValueError("symbol cannot be empty")
        if not math.isfinite(self.quantity) or self.quantity <= 0:
            raise ValueError("quantity must be greater than zero")
        if self.price is not None and (not math.isfinite(self.price) or self.price <= 0):
            raise ValueError("price must be greater than zero")


@dataclass(frozen=True)
class Trade:
    trade_id: str
    trade_date: datetime
    symbol: str
    quantity: float
    price: float
    side: OrderSide
    commission: float = 0.0

    def __post_init__(self) -> None:
        if not self.trade_id:
            raise ValueError("trade_id cannot be empty")
        if not self.symbol:
            raise ValueError("symbol cannot be empty")
        if self.quantity <= 0:
            raise ValueError("quantity must be greater than zero")
        if self.price < 0:
            raise ValueError("price cannot be negative")
        if self.commission < 0:
            raise ValueError("commission cannot be negative")

    @property
    def notional(self) -> float:
        return self.quantity * self.price


@dataclass
class Position:
    symbol: str
    quantity: float
    average_cost: float
    market_price: float | None = None
    previous_close: float | None = None

    def __post_init__(self) -> None:
        if not self.symbol:
            raise ValueError("symbol cannot be empty")
        if self.average_cost < 0:
            raise ValueError("average_cost cannot be negative")
        if self.market_price is not None and self.market_price < 0:
            raise ValueError("market_price cannot be negative")

    @property
    def market_value(self) -> float | None:
        if self.market_price is None:
            return None
        return self.quantity * self.market_price

    @property
    def notional(self) -> float | None:
        if self.market_price is None:
            return None
        return abs(self.quantity) * self.market_price

    @property
    def unrealized_pnl(self) -> float | None:
        if self.market_price is None:
            return None
        return self.quantity * (self.market_price - self.average_cost)

    @property
    def cost_basis(self) -> float:
        return self.quantity * self.average_cost
    

@dataclass
class TradingPortfolio:
    cash: float
    positions: dict[str, Position] = field(default_factory=dict)
    last_equity: float | None = None     # equity at the previous close, when the broker reports it

    def apply_fill(self, symbol: str, signed_qty: float, price: float) -> None:
        """Move cash and shares for one trade; signed_qty is negative for a sell."""
        self.cash -= signed_qty * price
        position = self.positions.get(symbol)
        if position is None:
            self.positions[symbol] = Position(symbol, signed_qty, price, price)
            return
        new_qty = position.quantity + signed_qty
        if abs(new_qty) < 1e-9:
            del self.positions[symbol]
            return
        if signed_qty * position.quantity > 0:  # adding to the position: average the cost
            position.average_cost = (position.average_cost * position.quantity + price * signed_qty) / new_qty
        position.quantity = new_qty
        position.market_price = price
