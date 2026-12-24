import logging
import math

import numpy as np
import pandas as pd

from domain.market_state import MarketState
from domain.portfolio.portfolio import Portfolio
from domain.portfolio.tax_lot_ledger import TaxLotLedger
from domain.strategies.base_strategy import BaseStrategy
from models.rebalance_problem import RebalanceProblem
from services.signals_factory import SignalFactory
from simulation.backtesting_engine import BacktestingEngine
from trading_engine.trading_broker import TradingBroker
from trading_engine.trading_models import Order, OrderSide, TradingPortfolio

logger = logging.getLogger(__name__)


class TradingOrchestrator:
    """Runs a strategy up to the latest market date and trades a broker account toward its weights.

    The strategy keeps its own model portfolio (and tax lots), replayed from the start of the
    data each run: that trains the signals and gives the optimizer the holdings it expects.
    The broker account only receives the resulting target weights, sized to its own equity.
    """

    def __init__(self,
                 market_state: MarketState,
                 portfolio: Portfolio,
                 strategy: BaseStrategy,
                 signal_factory: SignalFactory,
                 broker: TradingBroker,
                 tax_lot_ledger: TaxLotLedger = None,
                 min_trade_value: float = 50.0,
                 fractional: bool = True,
                 cash_buffer: float = 0.005,
                 progress_callback=None):
        self.market_state = market_state
        self.broker = broker
        self.min_trade_value = min_trade_value
        self.fractional = fractional
        self.cash_buffer = cash_buffer
        self.last_target_weights: pd.Series | None = None  # set by place_orders
        self._engine = BacktestingEngine(portfolio, strategy, market_state, signal_factory, tax_lot_ledger,
                                         progress_callback=progress_callback)

    def target_weights(self, rebalance_problem: RebalanceProblem) -> pd.Series:
        """Replay the strategy through the latest date and return the weights to hold now."""
        self._engine.run_backtest(rebalance_problem)
        weights = self._engine.rebalance_now(rebalance_problem)
        return pd.Series(weights, index=rebalance_problem.investment_universe)

    def latest_prices(self) -> pd.Series:
        return self.market_state.investment_prices.iloc[self.market_state.cursor]

    def place_orders(self, rebalance_problem: RebalanceProblem, dry_run: bool = False) -> list[Order]:
        """Compute today's target weights, turn them into orders and (unless dry_run) send them."""
        target = self.target_weights(rebalance_problem)
        self.last_target_weights = target
        prices = self.latest_prices()
        self.broker.update_prices(prices.dropna().to_dict())
        orders = build_orders(target, prices, self.broker.get_portfolio(), self.min_trade_value,
                              self.fractional, self.cash_buffer)
        logger.info("%s orders for %s (dry_run=%s)", len(orders), self.market_state.current_date().date(), dry_run)
        if orders and not dry_run:
            self.broker.execute_orders(orders)
        return orders


def build_orders(target_weights: pd.Series,
                 prices: pd.Series,
                 account: TradingPortfolio,
                 min_trade_value: float = 50.0,
                 fractional: bool = True,
                 cash_buffer: float = 0.0) -> list[Order]:
    """Build orders to move the account to the target weights."""
    step = 1e-4 if fractional else 1.0
    targets = target_weights[[str(t).upper() != "CASH" for t in target_weights.index]]
    held = {s: p.quantity for s, p in account.positions.items()}
    price_of = {s: p.market_price for s, p in account.positions.items() if p.market_price}
    price_of.update({s: float(p) for s, p in prices.items() if np.isfinite(p) and p > 0})

    equity = account.cash + sum(q * price_of.get(s, account.positions[s].average_cost) for s, q in held.items())
    equity *= 1.0 - cash_buffer
    orders = []
    for symbol in sorted(set(targets.index) | set(held)):
        weight = float(targets.get(symbol, 0.0))
        price = price_of.get(symbol)
        if price is None:
            if weight != 0.0 or held.get(symbol):
                logger.warning("No price for %s; leaving it untraded", symbol)
            continue
        target_qty = math.floor(abs(weight) * equity / price / step) * step * np.sign(weight)
        delta = round(target_qty - held.get(symbol, 0.0), 4)
        if abs(delta) * price < min_trade_value:
            continue
        orders.append(Order(symbol=symbol, quantity=float(abs(delta)),
                            side=OrderSide.BUY if delta > 0 else OrderSide.SELL))
    return sorted(orders, key=lambda o: o.side != OrderSide.SELL)
