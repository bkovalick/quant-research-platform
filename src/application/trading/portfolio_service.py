from datetime import datetime
from typing import Optional

from application.trading.trading_service import build_account_broker, build_broker
from infrastructure.deployment_data_gateway import DeploymentDataGateway
from infrastructure.trading_data_gateway import TradingDataGateway

def portfolio(deployment: Optional[str] = None) -> dict:
    """One strategy's cash, equity and positions, or the whole Alpaca account's when no name is given.

    Target weights and drift are only filled in for a strategy: its weights are shares of its own
    equity, so they can't be compared with shares of an account that holds other strategies too.
    """
    broker = build_broker("alpaca", deployment_name=deployment) if deployment else build_account_broker()
    account = broker.get_portfolio()

    equity = account.cash + sum(p.market_value or 0.0 for p in account.positions.values())
    gateway = DeploymentDataGateway()
    active = [d for d in gateway.list() if d.status == "active" and d.account == "alpaca-paper"]
    target_weights = gateway.latest_targets(deployment) if deployment else None

    def ratio(a, b):
        return a / b if a is not None and b else None

    positions = []
    for p in account.positions.values():
        todays_gain = (p.quantity * (p.market_price - p.previous_close)
                       if p.market_price is not None and p.previous_close else None)
        positions.append({
            "symbol": p.symbol,
            "quantity": p.quantity,
            "average_cost": p.average_cost,
            "last_price": p.market_price,
            "previous_close": p.previous_close,
            "market_value": p.market_value,
            "cost_basis": p.cost_basis,
            "total_gain": p.unrealized_pnl,
            "total_gain_pct": ratio(p.unrealized_pnl, abs(p.cost_basis)),
            "todays_gain": todays_gain,
            "todays_change_pct": (p.market_price / p.previous_close - 1
                                  if p.market_price is not None and p.previous_close else None),
            "weight": ratio(p.market_value, equity),
        })
        row = positions[-1]
        if target_weights is not None:   # a held name the strategy no longer wants has a target of 0
            row["target_weight"] = target_weights.get(p.symbol, 0.0)
            row["drift"] = row["weight"] - row["target_weight"] if row["weight"] is not None else None
        else:
            row["target_weight"] = row["drift"] = None
    return {"cash": account.cash, "equity": equity, "last_equity": account.last_equity, "as_of": datetime.now().isoformat(timespec="seconds"),
            "deployments": [d.to_dict() for d in active],
            "positions": sorted(positions, key=lambda r: -(r["market_value"] or 0.0)),
            "pending_orders": TradingDataGateway().pending_orders(deployment) if deployment else []}
