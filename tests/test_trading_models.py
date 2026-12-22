from datetime import datetime

import pytest

from trading_engine.trading_models import (
    Order,
    OrderSide,
    Position,
    Trade,
)


def test_order_requires_positive_quantity():
    with pytest.raises(ValueError, match="quantity must be greater than zero"):
        Order(symbol="AAPL", quantity=0, side=OrderSide.BUY)


def test_trade_notional_comes_from_execution():
    trade = Trade(
        trade_id="trade-1",
        trade_date=datetime(2026, 1, 2),
        symbol="AAPL",
        quantity=10,
        price=150.25,
        side=OrderSide.BUY,
        commission=1.5,
    )

    assert trade.notional == 1502.5


def test_position_tracks_holding_and_unrealized_pnl():
    position = Position(
        symbol="AAPL",
        quantity=10,
        average_cost=100.0,
        market_price=110.0,
    )

    assert position.market_value == 1100.0
    assert position.notional == 1100.0
    assert position.unrealized_pnl == 100.0
