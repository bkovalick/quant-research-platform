"""Rebalance a strategy's broker account: the one entry point for deploys, scheduled and manual rebalances.

    broker = build_broker("alpaca", deployment_name="my_strategy")
    result = rebalance(config, broker)                                 # preview: compute orders, send nothing
    result = rebalance(config, broker, submit=True, reason="initial")  # send them

`config` is an experiment-shaped dict ({"market_store_config": ..., "strategies": [...]}), as saved in
data/live/deployed/. The strategy is replayed through today's data (which trains its signals),
its target weights for today are sized against the broker account, and the difference becomes orders.
A replay takes minutes, so call this from a background job, not inside a request.
"""
import logging
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Callable, Literal, Optional

import pandas as pd

from application.errors import Conflict, InvalidInput, NotConnected
from application.research.experiment_runner import build_strategy_components
from infrastructure.alpaca_keys import load_keys, save_keys
from models.market_config import MarketStoreConfig
from trading_engine.trading_broker import TradingBroker
from trading_engine.trading_orchestrator import TradingOrchestrator
from trading_engine.trading_models import Order, OrderSide
from trading_engine.strategy_broker import StrategyBroker

logger = logging.getLogger(__name__)

Reason = Literal["initial", "scheduled", "manual"]
ProgressCallback = Callable[[float, pd.Timestamp], None]


@dataclass
class RebalanceResult:
    """What one rebalance decided and did; to_dict() is JSON-ready for an API response or a record file."""
    strategy_name: str
    reason: str
    as_of: date                          # the market date the targets were computed on (last close)
    submitted: bool                      # False for a preview: the orders were not sent
    target_weights: dict[str, float]     # non-zero targets only
    orders: list[dict] = field(default_factory=list)   # symbol, side, quantity, estimated_value
    cash: float = 0.0                    # the account after the rebalance (before fills, if just submitted)
    equity: float = 0.0
    positions: int = 0
    computed_at: datetime = field(default_factory=datetime.now)  # when this ran: a preview is only good that day

    def to_dict(self) -> dict:
        return {**self.__dict__, "as_of": self.as_of.isoformat(),
                "computed_at": self.computed_at.isoformat(timespec="seconds")}

def build_account_broker() -> TradingBroker:
    """The whole Alpaca paper account, every strategy included."""
    keys = load_keys()
    if keys is None:
        raise NotConnected("Connect your Alpaca paper account on the Live page, "
                           "or set ALPACA_API_KEY and ALPACA_API_SECRET")
    from trading_engine.trading_broker import PaperTradingBroker  # alpaca-py is only needed here
    from trading_engine.trading_client import AlpacaTradingClient
    return PaperTradingBroker(AlpacaTradingClient(*keys, paper=True))

def connect_account(key: str, secret: str) -> None:
    """Check the keys with Alpaca and save them. Refused once an account is connected, because the
    trading database belongs to that account."""
    from alpaca.common.exceptions import APIError
    from trading_engine.trading_client import AlpacaTradingClient
    if load_keys() is not None:
        raise Conflict("An Alpaca account is already connected")
    key, secret = key.strip(), secret.strip()
    if not key or not secret:
        raise InvalidInput("Enter both the key and the secret")
    try:
        AlpacaTradingClient(key, secret, paper=True).get_account()
    except APIError:
        raise InvalidInput("Alpaca didn't accept these keys. Check that they are for a paper account")
    except OSError:   # no connection
        raise Conflict("Could not reach Alpaca. Check your internet connection and try again")
    save_keys(key, secret)

def build_broker(name: Literal["alpaca", "sim"] = "alpaca",
                 state_path: str | Path = "data/paper_account.json",
                 starting_cash: float = 100_000.0,
                 deployment_name: Optional[str] = None) -> TradingBroker:
    """One strategy's share of the Alpaca paper account, or the simulated account file."""
    if name is None or name == "":
        raise ValueError("Broker name cannot be empty")

    if name == "sim":
        from trading_engine.simulated_broker import SimulatedBroker
        return SimulatedBroker(state_path, starting_cash)
    account_broker = build_account_broker()
    if not deployment_name:
        raise ValueError("Trading through Alpaca needs a deployment name")
    from infrastructure.trading_data_gateway import TradingDataGateway
    return StrategyBroker(account_broker, TradingDataGateway(), deployment_name)

def select_strategy(config: dict, strategy_name: Optional[str] = None) -> dict:
    """The named strategy from the config, or its only strategy when no name is given."""
    strategies = config.get("strategies") or []
    if strategy_name is None and len(strategies) == 1:
        return strategies[0]
    for strategy in strategies:
        if strategy.get("name") == strategy_name:
            return strategy
    raise ValueError(f"No strategy {strategy_name!r} in the config; it has {[s.get('name') for s in strategies]}")


def rebalance(config: dict,
              broker: TradingBroker,
              *,
              strategy_name: Optional[str] = None,
              submit: bool = False,
              reason: Reason = "manual",
              whole_shares: bool = False,
              progress: Optional[ProgressCallback] = None) -> RebalanceResult:
    """Compute today's orders for the strategy and, if `submit`, send them to `broker`."""
    strategy_cfg = select_strategy(config, strategy_name)
    # Same market settings as the research run, with data through today.
    market_store_config = MarketStoreConfig.from_dict(
        dict(config["market_store_config"], end_date=date.today().isoformat()))
    c = build_strategy_components(strategy_cfg, market_store_config)

    orchestrator = TradingOrchestrator(
        market_state=c.market_state,
        portfolio=c.portfolio,
        strategy=c.strategy,
        signal_factory=c.signals_factory,
        broker=broker,
        tax_lot_ledger=c.tax_lot_ledger,
        fractional=not whole_shares,
        progress_callback=progress,
    )
    orders = orchestrator.place_orders(c.rebalance_problem, dry_run=not submit)
    targets = orchestrator.last_target_weights
    prices = orchestrator.latest_prices()

    account = broker.get_portfolio()
    invested = sum(p.market_value or 0.0 for p in account.positions.values())
    result = RebalanceResult(
        strategy_name=strategy_cfg["name"],
        reason=reason,
        as_of=c.market_state.current_date().date(),
        submitted=submit and bool(orders),
        target_weights={str(t): float(w) for t, w in targets.items() if abs(w) > 1e-9},
        orders=[{
            "symbol": o.symbol,
            "side": o.side.value,
            "quantity": o.quantity,
            "estimated_value": _value(o.quantity, prices.get(o.symbol)),
        } for o in orders],
        cash=account.cash,
        equity=account.cash + invested,
        positions=len(account.positions),
    )
    logger.info("Rebalance %s (%s): %s orders as of %s, submitted=%s",
                result.strategy_name, reason, len(orders), result.as_of, result.submitted)
    return result

def check_preview(preview: dict, broker: StrategyBroker) -> None:
    """Raise if sending this preview's orders now would trade the same change twice."""
    broker.check_can_send()
    if abs(broker.get_portfolio().cash - preview["cash"]) > 0.01:   # only fills change a strategy's cash
        raise RuntimeError(f"{preview['strategy_name']} has traded since this preview; run a new rebalance")

def submit_orders(orders: list, broker: TradingBroker) -> list:
    """Submit the given orders to the broker and return the results."""
    finalized_orders = [ Order(o["symbol"], o["quantity"], OrderSide(o["side"])) for o in orders ]
    return broker.execute_orders(finalized_orders)

def _value(quantity: float, price) -> Optional[float]:
    return None if price is None or pd.isna(price) else round(float(quantity * price), 2)
