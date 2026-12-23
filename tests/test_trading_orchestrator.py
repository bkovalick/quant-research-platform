import pandas as pd
import pytest

from trading_engine.simulated_broker import SimulatedBroker
from trading_engine.trading_models import Order, OrderSide, Position, TradingPortfolio
from trading_engine.trading_orchestrator import build_orders


def _by_symbol(orders):
    return {o.symbol: (o.side, o.quantity) for o in orders}


def test_orders_size_targets_to_account_equity_in_whole_shares():
    account = TradingPortfolio(cash=10_000.0)
    orders = build_orders(pd.Series({"AAA": 0.5, "BBB": 0.25, "CASH": 0.25}),
                          pd.Series({"AAA": 100.0, "BBB": 30.0}), account, fractional=False)
    # 5,000 / 100 = 50 shares; 2,500 / 30 = 83.3 -> 83 (rounded down so cash never goes negative)
    assert _by_symbol(orders) == {"AAA": (OrderSide.BUY, 50.0), "BBB": (OrderSide.BUY, 83.0)}


def test_fractional_orders_buy_names_priced_above_their_allocation():
    account = TradingPortfolio(cash=10_000.0)
    orders = build_orders(pd.Series({"AZO": 0.1, "BBB": 0.9}), pd.Series({"AZO": 3_000.0, "BBB": 30.0}), account)
    # $1,000 of a $3,000 stock is 0.3333 shares; whole shares would buy none
    assert _by_symbol(orders) == {"AZO": (OrderSide.BUY, 0.3333), "BBB": (OrderSide.BUY, 300.0)}


def test_orders_trade_the_difference_sell_dropped_names_and_sell_first():
    account = TradingPortfolio(cash=0.0, positions={
        "AAA": Position("AAA", 100, 50.0, 50.0),   # $5,000
        "OLD": Position("OLD", 50, 100.0, 100.0),  # $5,000, no longer a target
    })
    orders = build_orders(pd.Series({"AAA": 0.3, "BBB": 0.7}),
                          pd.Series({"AAA": 50.0, "BBB": 70.0, "OLD": 100.0}), account)
    assert _by_symbol(orders) == {
        "AAA": (OrderSide.SELL, 40.0),   # 3,000 / 50 = 60 shares, hold 100
        "OLD": (OrderSide.SELL, 50.0),
        "BBB": (OrderSide.BUY, 100.0),   # 7,000 / 70
    }
    assert [o.side for o in orders] == [OrderSide.SELL, OrderSide.SELL, OrderSide.BUY]


def test_cash_buffer_holds_back_part_of_equity():
    orders = build_orders(pd.Series({"AAA": 1.0}), pd.Series({"AAA": 10.0}), TradingPortfolio(cash=10_000.0),
                          cash_buffer=0.01)
    assert _by_symbol(orders) == {"AAA": (OrderSide.BUY, 990.0)}


def test_orders_skip_trades_below_the_minimum_value():
    account = TradingPortfolio(cash=0.0, positions={"AAA": Position("AAA", 100, 10.0, 10.0)})
    orders = build_orders(pd.Series({"AAA": 0.97}), pd.Series({"AAA": 10.0}), account, min_trade_value=50.0)
    assert orders == []   # selling 3 shares is $30


def test_simulated_broker_fills_and_keeps_the_account_between_runs(tmp_path):
    path = tmp_path / "account.json"
    broker = SimulatedBroker(path, starting_cash=10_000.0)
    broker.update_prices({"AAA": 100.0})
    broker.execute_orders([Order("AAA", 30, OrderSide.BUY)])
    broker.update_prices({"AAA": 120.0})
    broker.execute_orders([Order("AAA", 10, OrderSide.SELL)])

    reopened = SimulatedBroker(path, starting_cash=999.0)
    account = reopened.get_portfolio()
    assert account.cash == pytest.approx(10_000 - 3_000 + 1_200)
    assert account.positions["AAA"].quantity == 20
    assert account.positions["AAA"].average_cost == pytest.approx(100.0)   # selling keeps the cost basis


def test_simulated_broker_needs_a_price():
    broker = SimulatedBroker("unused.json")
    with pytest.raises(ValueError, match="No price"):
        broker.execute_orders([Order("ZZZ", 1, OrderSide.BUY)])
