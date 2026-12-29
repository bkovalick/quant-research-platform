"""Rebalance every deployed strategy that is due. Meant to run once each weekday morning, before the open.

Run from the repository root:
    python src/run_rebalances.py            # work out the orders, send nothing
    python src/run_rebalances.py --send     # send them to Alpaca

What happened goes to logs/<date>.log. scripts/schedule_rebalances.ps1 adds this to Windows Task Scheduler.
"""
import argparse
import logging
import sys
from datetime import date

from application.trading.deployment_service import rebalance_on_schedule
from infrastructure.deployment_data_gateway import DeploymentDataGateway
from utils.logging_config import setup_logging

logger = logging.getLogger(__name__)


def run_rebalances(send: bool) -> bool:
    """Rebalance what is due today. Returns False if any strategy failed."""
    ok = True
    for deployment in DeploymentDataGateway().list():
        name = deployment.name
        if not deployment.is_due(date.today()):
            logger.info("[%s] Not due until %s (%s)", name, deployment.next_rebalance, deployment.status)
            continue
        try:
            result = rebalance_on_schedule(deployment, send=send)
            logger.info("[%s] %s orders, %s", name, len(result["orders"]), "sent" if send else "not sent")
            for order in result["orders"]:
                logger.info("[%s] %s %s %s", name, order["side"], order["quantity"], order["symbol"])
        except Exception:   # one strategy failing shouldn't stop the others
            logger.exception("[%s] Rebalance failed", name)
            ok = False
    return ok


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--send", action="store_true", help="send the orders to Alpaca")
    args = parser.parse_args()

    setup_logging()
    sys.exit(0 if run_rebalances(args.send) else 1)   # 1 tells the scheduler that something failed
