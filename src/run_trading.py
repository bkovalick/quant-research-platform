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
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from application.trading.trading_service import build_broker, rebalance, select_strategy
from utils.logging_config import setup_logging

CONFIG_DIR = Path(__file__).resolve().parent.parent / "strategy_configs"


def run_trading(config_path: Path, strategy_name: str | None, broker_name: str, state_path: Path,
                starting_cash: float, dry_run: bool, whole_shares: bool = False) -> None:
    config = json.loads(config_path.read_text())
    broker = build_broker(broker_name, state_path, starting_cash,
                          deployment_name=select_strategy(config, strategy_name)["name"])
    r = rebalance(config, broker, strategy_name=strategy_name, submit=not dry_run, whole_shares=whole_shares)

    print(f"\n{r.strategy_name}: {len(r.orders)} orders as of {r.as_of}" + (" (dry run, nothing sent)" if dry_run else ""))
    for o in r.orders:
        value = f"~${o['estimated_value']:>12,.0f}" if o["estimated_value"] is not None else ""
        print(f"  {o['side']:4s} {o['quantity']:>10.4f} {o['symbol']:6s} {value}")
    print(f"Account: cash ${r.cash:,.0f}, equity ${r.equity:,.0f}, {r.positions} positions")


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

    setup_logging()
    config_path = Path(args.config) if Path(args.config).exists() else CONFIG_DIR / args.config
    run_trading(config_path, args.strategy, args.broker, Path(args.state), args.cash, args.dry_run, args.whole_shares)
