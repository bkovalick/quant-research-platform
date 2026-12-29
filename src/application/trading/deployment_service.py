"""Deploy a strategy, preview its rebalances and submit the previewed orders."""
import logging
import threading
from datetime import datetime

from application.errors import BrokerStopped, Conflict, NotFound
from application.jobs import JOBS, Job, strategy_names
from application.trading.trading_service import Reason, build_broker, build_account_broker, check_preview, rebalance, submit_orders
from infrastructure.deployment_data_gateway import DeploymentDataGateway
from infrastructure.trading_data_gateway import TradingDataGateway
from models.deployment import Deployment

logger = logging.getLogger(__name__)

_SUBMIT_LOCK = threading.Lock()   # one submit at a time, so two can't both pass the checks before either sends

STARTING_CASH = 100_000   # near the top of the file

def deploy(config: dict) -> str:
    """Save a new deployment and start its first preview; returns the job's id."""
    # Checked before the cash so a repeat deploy gets this answer. create() enforces the same rule;
    # a pending deployment (orders never submitted) may be deployed again.
    name = (config.get("strategies") or [{}])[0].get("name")
    existing = DeploymentDataGateway().get(name) if name else None
    if existing is not None and existing.status != "pending":
        raise Conflict(f"{name} is already deployed ({existing.status} since {existing.inception_date})")

    cash = build_account_broker().get_portfolio().cash
    if cash < STARTING_CASH:
        raise Conflict(f"The account has ${cash:,.0f} in cash; a new strategy needs ${STARTING_CASH:,.0f}")
    
    try:
        deployment = DeploymentDataGateway().create(config)   # pending until its orders are submitted
        TradingDataGateway().add_deployment(deployment.name)
    except ValueError as exc:
        raise Conflict(str(exc))
    logger.info("Created pending deployment %s", deployment.name)
    return _start_preview(config, "initial")


def rebalance_now(name: str) -> str:
    """Start a preview for a deployed strategy from its saved (frozen) config; returns the job's id."""
    deployment = DeploymentDataGateway().get(name)
    if deployment is None:
        raise NotFound(f"No deployment named {name}")
    if deployment.status != "active":
        raise Conflict(f"{name} is {deployment.status}: deploy and submit it first")
    return _start_preview(deployment.config, "manual")


def rebalance_on_schedule(deployment: Deployment, send: bool = False) -> dict:
    """Compute a due strategy's orders and, if `send`, submit them. For run_rebalances.py: it waits
    for the result, since a background job would stop when the script ends."""
    broker = build_broker("alpaca", deployment_name=deployment.name)
    broker.check_can_send()   # stops if its last orders haven't finished
    result = rebalance(deployment.config, broker, reason="scheduled").to_dict()
    if send:
        _send(deployment.name, result, broker)
    return result


def _start_preview(config: dict, reason: Reason) -> str:
    name = config["strategies"][0]["name"]

    def work(job: Job) -> dict:
        def report(pct, as_of):
            job.tracker(name, phase="running", pct=pct, as_of=as_of.strftime("%Y-%m-%d"))
        result = rebalance(config, build_broker("alpaca", deployment_name=name), reason=reason, progress=report)
        job.tracker(name, phase="done")
        return result.to_dict()

    return JOBS.start(work, strategy_names(config), config)


def get_preview(job_id: str) -> dict:
    """The orders a deploy or rebalance job computed."""
    job = JOBS.finished(job_id)
    if job.config is None:
        raise Conflict(f"Job {job_id} is a backtest, not a rebalance")
    return job.result


def submit(job_id: str) -> list[dict]:
    """Send a preview's orders: once, and only on the day they were computed for."""
    with _SUBMIT_LOCK:
        preview = get_preview(job_id)
        if preview.get("submitted_at"):
            raise Conflict(f"These orders were already submitted at {preview['submitted_at']}")
        computed_on = datetime.fromisoformat(preview["computed_at"]).date()
        if computed_on != datetime.now().date():
            raise Conflict(f"This preview is from {computed_on}; run a new rebalance")
        name = preview["strategy_name"]
        try:
            broker = build_broker("alpaca", deployment_name=name)
            check_preview(preview, broker)
        except (RuntimeError, ValueError) as exc:   # nothing was sent, so there is nothing to record
            raise Conflict(str(exc))
        return _send(name, preview, broker)


def _send(name: str, preview: dict, broker) -> list[dict]:
    preview["submitted_at"] = datetime.now().isoformat(timespec="seconds")
    gateway = DeploymentDataGateway()
    try:
        acks = submit_orders(preview["orders"], broker)
    except Exception as exc:
        logger.exception("Submitting orders for %s failed", name)
        # Some orders may have reached the broker, so the history records the attempt as partial.
        gateway.record_submission(name, preview, acks=[], error=str(exc))
        raise BrokerStopped(f"The broker stopped at an order ({exc}). "
                            "Earlier orders were sent: check open orders before retrying.")
    acks = [{"id": str(getattr(a, "id", "")), "symbol": getattr(a, "symbol", None),
             "status": str(getattr(a, "status", ""))} for a in acks]
    gateway.record_submission(name, preview, acks)
    logger.info("Recorded submission of %s orders for %s", len(acks), name)
    return acks
