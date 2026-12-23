"""Pseudo trading: run a strategy through today's data and trade a paper account toward it.

Run from the repository root, e.g.:
    python src/run_trading.py --dry-run                     # show today's orders, trade nothing
    python src/run_trading.py                               # fill them in the simulated account
    python src/run_trading.py --broker alpaca               # send them to Alpaca paper trading

The simulated account lives in a JSON file (cash and positions) and carries over between runs.
Run it on the strategy's rebalance dates (quarterly for the research candidate).
Configs live in strategy_configs/: deployed/ for strategies being traded, experiments/ for research.
"""
import argparse
import json
import logging
import os
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from application.experiment_runner import build_strategy_components
from models.market_config import MarketStoreConfig
from trading_engine.simulated_broker import SimulatedBroker
from trading_engine.trading_orchestrator import TradingOrchestrator

CONFIG_DIR = Path(__file__).resolve().parent.parent / "strategy_configs"


def build_broker(name: str, state_path: Path, starting_cash: float):
    if name == "sim":
        return SimulatedBroker(state_path, starting_cash)
    from trading_engine.trading_broker import PaperTradingBroker  # needs alpaca-py installed
    from trading_engine.trading_client import AlpacaTradingClient
    client = AlpacaTradingClient(os.environ["ALPACA_API_KEY"], os.environ["ALPACA_API_SECRET"], paper=True)
    return PaperTradingBroker(client)


def run_trading(config_path: Path, strategy_name: str | None, broker_name: str, state_path: Path,
                starting_cash: float, dry_run: bool, whole_shares: bool = False) -> None:
    config = json.loads(config_path.read_text())
    strategies = config["strategies"]
    if strategy_name is None and len(strategies) == 1:
        strategy_name = strategies[0]["name"]
    strategy_cfg = next((s for s in strategies if s["name"] == strategy_name), None)
    if strategy_cfg is None:
        raise SystemExit(f"No strategy {strategy_name!r} in {config_path.name}: "
                         f"{[s['name'] for s in config['strategies']]}")

    # Same market settings as the research run, but with data through today.
    market_store_config = MarketStoreConfig.from_dict(
        dict(config["market_store_config"], end_date=date.today().isoformat()))
    c = build_strategy_components(strategy_cfg, market_store_config)
    broker = build_broker(broker_name, state_path, starting_cash)

    orchestrator = TradingOrchestrator(
        market_state=c.market_state,
        portfolio=c.portfolio,
        strategy=c.strategy,
        signal_factory=c.signals_factory,
        broker=broker,
        tax_lot_ledger=c.tax_lot_ledger,
        fractional=not whole_shares,
    )
    orders = orchestrator.place_orders(c.rebalance_problem, dry_run=dry_run)

    as_of = c.market_state.current_date().date()
    prices = orchestrator.latest_prices()
    print(f"\n{strategy_name}: {len(orders)} orders as of {as_of}" + (" (dry run, nothing sent)" if dry_run else ""))
    for o in orders:
        print(f"  {o.side.value:4s} {o.quantity:>10.4f} {o.symbol:6s} ~${o.quantity * prices.get(o.symbol, float('nan')):>12,.0f}")
    account = broker.get_portfolio()
    invested = sum(p.market_value or 0.0 for p in account.positions.values())
    print(f"Account: cash ${account.cash:,.0f}, invested ${invested:,.0f}, {len(account.positions)} positions")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--config", default="deployed/07_fundamentals_q_tax.json",
                        help="config file in strategy_configs (or a path)")
    parser.add_argument("--strategy", help="strategy name in that file; defaults to its only strategy")
    parser.add_argument("--broker", choices=["sim", "alpaca"], default="sim")
    parser.add_argument("--state", default="data/paper_account.json", help="simulated account file")
    parser.add_argument("--cash", type=float, default=100_000.0, help="simulated account's starting cash")
    parser.add_argument("--whole-shares", action="store_true", help="no fractional shares")
    parser.add_argument("--dry-run", action="store_true", help="compute and print orders without sending them")
    args = parser.parse_args()

    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")
    config_path = Path(args.config) if Path(args.config).exists() else CONFIG_DIR / args.config
    run_trading(config_path, args.strategy, args.broker, Path(args.state), args.cash, args.dry_run, args.whole_shares)
