import threading
import uuid
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Optional
from datetime import datetime
import pandas as pd
from fastapi import FastAPI, Body, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi import Response
from io import BytesIO
import hashlib
import re
import pandas as pd
import logging
import os
from pathlib import Path
from utils.logging_config import setup_logging

from application.experiment_runner import ExperimentRunner
from application.progress import ProgressTracker, RunCancelled
from application.result_export import experiment_ui_payload, save_experiment_files
from application.excel_report import ExcelGenerator
from application.trading_service import rebalance, build_broker, check_preview, submit_orders
from analytics.performance_analyzer import PerformanceAnalyzer
from models.experiment import Experiment
from models.backtest_result import BacktestResult, _sanitize_dict
from models.strategy_run import StrategyRun
from application.api_schemas import ExperimentModel, ComputeSummaryRequest
from models.market_config import MarketStoreConfig, MarketStateConfig
from infrastructure.strategy_results_data_gateway import ExperimentMetaDataDataGateway, save_experiment
from infrastructure.deployment_data_gateway import DeploymentDataGateway
from infrastructure.trading_data_gateway import TradingDataGateway
from domain.machine_learning.feature_builder import ALL_FEATURES, FEATURE_GROUPS
from services.catalog import build_catalog

DEFAULT_RESULTS_DB = "research.duckdb"
RESULTS_DIR = Path(__file__).resolve().parents[2] / "backtest_results"
UPLOADED_PRICES_DIR = Path(__file__).resolve().parents[2] / "data" / "uploaded_prices"
MAX_PRICE_CSV_BYTES = 200 * 1024 * 1024
MAX_PARALLEL_WORKERS = 2

setup_logging()
logger = logging.getLogger(__name__)

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173"
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"]
)

@app.post("/run-experiment")
def run_experiment(config: dict = Body(...)):
    """Start a new experiment with the given configuration."""
    logger.info(f"Received experiment configuration: {config}")
    runner = ExperimentRunner(config)
    experiment_results = runner.run()
    return experiment_results.to_dict()

@app.post("/run-experiment-parallel")
def run_experiment_parallel(config: dict = Body(...)):
    """Start a new experiment with parallel execution using the given configuration."""
    logger.info(f"Received experiment configuration: {config}")
    runner = ExperimentRunner(config)
    experiment_results = runner.run_parallel()
    return experiment_results.to_dict()

def _resolve_db(config: Optional[dict] = None) -> str:
    """One place that decides which DuckDB file results go to (and are read from)."""
    config = config or {}
    db = config.get("results_database") or config.get("database_name") or DEFAULT_RESULTS_DB
    return os.path.abspath(db)

@app.post("/save-experiment")
def save_experiment_endpoint(experiment: Experiment, config: dict = Body(...)):
    """Save an experiment to the specified database and return its ID and database path."""
    resolved_db = _resolve_db(config)
    save_experiment(experiment, resolved_db)
    return {"experiment_id": experiment.experiment_id, "database": resolved_db}

@dataclass
class _Job:
    tracker: ProgressTracker
    result: Optional[dict] = None
    config: Optional[dict] = None
    cancel: threading.Event = field(default_factory=threading.Event)

_JOBS: "OrderedDict[str, _Job]" = OrderedDict()
_JOBS_LOCK = threading.Lock()
_SUBMIT_LOCK = threading.Lock()   # one submit at a time, so two can't both pass the checks before either sends
_MAX_JOBS = 3   # finished jobs kept in memory; results are also saved under backtest_results/

def _run_rebalance_job(job: _Job, strategy_config: dict, broker: str, submit: bool = False, reason: str = "manual"):
    """Execute a rebalance job for the given strategy configuration."""
    name = strategy_config["strategies"][0].get("name", "strategy") if strategy_config.get("strategies") else "strategy"
    try:
        result = rebalance(strategy_config, build_broker(broker, deployment_name=name), submit=submit, reason=reason,
                           progress=lambda pct, as_of: job.tracker(name, phase="running", pct=pct,
                                                                   as_of=as_of.strftime("%Y-%m-%d")))
        job.result = result.to_dict()
        job.tracker(name, phase="done", pct=100.0)
        job.tracker.set_status("done")
    except Exception as exc:
        logger.exception("Rebalance job failed")
        job.tracker.set_status("failed", error=f"{type(exc).__name__}: {exc}")

def _run_job(job: _Job, config: dict, parallel: bool, max_workers: int, persist: bool) -> None:
    """Execute an experiment job, handling parallel execution, progress tracking, and persistence."""
    try:
        runner = ExperimentRunner(config)
        experiment = (runner.run_parallel(job.tracker, max_workers=max_workers, cancel_event=job.cancel)
                      if parallel else runner.run(job.tracker, cancel_event=job.cancel))
        job.tracker.set_status("finalizing")
        job.result = experiment_ui_payload(experiment)
    except RunCancelled:
        logger.info("Experiment job stopped by request")
        job.tracker.set_status("cancelled")
        return
    except Exception as exc:
        logger.exception("Experiment job failed")
        job.tracker.set_status("failed", error=f"{type(exc).__name__}: {exc}")
        return

    try:
        now = datetime.now()
        json_path, _ = save_experiment_files(
            experiment, RESULTS_DIR / now.strftime("%Y-%m-%d"), now.strftime("%Y%m%d%H%M%S%f"))
        logger.info("Experiment %s saved to %s", experiment.experiment_id, json_path)
    except Exception:
        logger.exception("Writing result files for experiment %s failed", experiment.experiment_id)

    if persist:
        database = _resolve_db(config)
        job.tracker.set_save(database)
        job.tracker.set_status("saving")
        try:
            save_experiment(experiment, database)
            job.tracker.set_save(database, saved=True)
        except Exception as exc:
            logger.exception("Saving experiment %s failed", experiment.experiment_id)
            job.tracker.set_save(database, error=f"{type(exc).__name__}: {exc}")
    job.tracker.set_status("done")

def _get_job(job_id: str) -> _Job:
    """Retrieve a job by its ID, raising a 404 error if not found."""
    with _JOBS_LOCK:
        job = _JOBS.get(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail=f"Unknown job {job_id}")
    return job

@app.post("/price-csv")
async def upload_price_csv(request: Request, filename: str = "prices.csv"):
    """Upload a price CSV file and return its storage path and metadata."""
    content = await request.body()
    if not content:
        raise HTTPException(status_code=400, detail="The CSV file is empty")
    if len(content) > MAX_PRICE_CSV_BYTES:
        raise HTTPException(status_code=413, detail="The CSV file is larger than 200 MB")
    try:
        prices = pd.read_csv(BytesIO(content), index_col=0, parse_dates=True)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Could not read {filename} as CSV: {exc}")
    if prices.empty or not isinstance(prices.index, pd.DatetimeIndex):
        raise HTTPException(status_code=400,
                            detail=f"{filename} needs dates in the first column and one column per ticker")

    stem = re.sub(r"[^A-Za-z0-9_-]+", "_", Path(filename).stem)[:60] or "prices"
    path = UPLOADED_PRICES_DIR / f"{hashlib.sha256(content).hexdigest()[:16]}_{stem}.csv"
    UPLOADED_PRICES_DIR.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        path.write_bytes(content)
    logger.info("Stored uploaded price CSV %s as %s (%s rows, %s tickers)", filename, path, len(prices), len(prices.columns))
    return {
        "path": str(path),
        "tickers": [str(c) for c in prices.columns],
        "start": str(prices.index.min().date()),
        "end": str(prices.index.max().date()),
        "rows": len(prices),
    }

@app.post("/experiments")
def start_experiment(config: dict = Body(...), parallel: bool = False, max_workers: int = 2, persist: bool = False):
    """Start a new experiment with the given configuration."""
    max_workers = max(1, min(max_workers, MAX_PARALLEL_WORKERS))
    names = [s.get("name", f"strategy_{i}") for i, s in enumerate(config.get("strategies", []))]
    job_id = str(uuid.uuid4())
    job = _Job(tracker=ProgressTracker(names))
    with _JOBS_LOCK:
        _JOBS[job_id] = job
        finished = [k for k, j in _JOBS.items() if j.tracker.status in ("done", "failed", "cancelled")]
        for k in finished[: max(0, len(_JOBS) - _MAX_JOBS)]:
            del _JOBS[k]
    threading.Thread(target=_run_job, args=(job, config, parallel, max_workers, persist), daemon=True).start()
    logger.info("Started experiment job %s with %s strategies (parallel=%s, max_workers=%s, persist=%s)",
                job_id, len(names), parallel, max_workers, persist)
    return {"job_id": job_id}

@app.get("/experiments/{job_id}")
def experiment_progress(job_id: str):
    """Get the progress of a running experiment."""
    return {"job_id": job_id, **_get_job(job_id).tracker.snapshot()}

@app.post("/experiments/{job_id}/cancel")
def cancel_experiment(job_id: str):
    """Ask a running job to stop."""
    job = _get_job(job_id)
    if job.tracker.status == "running":
        job.cancel.set()
        job.tracker.set_status("cancelling")
    return {"job_id": job_id, **job.tracker.snapshot()}

@app.get("/experiments/{job_id}/result")
def experiment_result(job_id: str):
    """Get the result of a completed experiment."""
    job = _get_job(job_id)
    if job.tracker.status != "done" or job.result is None:
        raise HTTPException(status_code=409, detail=f"Job {job_id} is {job.tracker.status}")
    return job.result

@app.post("/download")
def download(body: ExperimentModel = Body(...)):
    """Download the backtest report for a given experiment."""
    logger.info(f"Downloading backtest report for experiment ID: {body.experiment_id}")
    experiment = Experiment(
        experiment_id=body.experiment_id,
        created_at=datetime.now(),
        market_config=body.market_config,
    )
    for run in body.strategy_runs:
        experiment.add_run(StrategyRun(
            run_id=run.run_id,
            strategy_name=run.strategy_name,
            strategy_config=run.strategy_config,
            metadata=run.metadata,
            monitoring_stats=run.monitoring_stats,
            result=BacktestResult(
                summary=run.result.summary,
                series=run.result.series
            )
        ))

    buffer = BytesIO()
    ExcelGenerator(experiment, buffer).generate_report()
    return Response(
        content=buffer.getvalue(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename=backtest_report_{body.experiment_id}.xlsx"}
    )

@app.post("/load-experiment")
def load_experiment(config: dict) -> Experiment | None:
    logger.info(f"Loading experiment with configuration: {config}")
    with ExperimentMetaDataDataGateway(_resolve_db(config)) as gateway:
        return gateway.get_experiment_instance(config["experiment_id"])

@app.post("/list-experiments")
def list_experiments() -> list[Experiment]:
    """List all available experiments."""
    logger.info(f"Listing available experiments")
    with ExperimentMetaDataDataGateway(_resolve_db()) as gateway:
        return gateway.list_of_experiments() or []

@app.post("/compute_summary")
def compute_summary(request: ComputeSummaryRequest) -> dict:
    """Compute summary performance metrics for the portfolio based on the provided returns, turnover, and benchmark returns."""
    lengths = {
        "returns": len(request.returns),
        "turnover": len(request.turnover),
        "benchmark_returns": len(request.benchmark_returns),
    }
    if request.trading_costs is not None:
        lengths["trading_costs"] = len(request.trading_costs)
    mismatched = [name for name, length in lengths.items() if length != len(request.dates)]
    if not request.dates or mismatched:
        raise HTTPException(status_code=400, detail=f"Series must be non-empty and match dates in length: {mismatched}")

    market_store_config = MarketStoreConfig.from_dict(request.market_store_config)
    try:
        market_state_config = MarketStateConfig.from_dict(request.market_state_config)
    except KeyError as exc:
        raise HTTPException(status_code=400, detail=f"Unknown market frequency or lookback window: {exc}")

    risk_free_rate = market_store_config.risk_free_rate
    if risk_free_rate is None or risk_free_rate < 0:
        raise HTTPException(status_code=400, detail="Risk Free Rate cannot be none and must be greater than or equal to 0")

    warmup_periods = request.warmup_periods
    if request.window_offset is not None:
        if request.window_offset < 0:
            raise HTTPException(status_code=400, detail="window_offset must be non-negative")
        warmup_periods = max(0, market_state_config.lookback_window - request.window_offset)

    index = pd.to_datetime(request.dates)
    def to_series(values: list) -> pd.Series:
        return pd.Series(values, index=index, dtype=float)

    analyzer = PerformanceAnalyzer()
    try:
        summary = analyzer.compute_summary(
            returns=to_series(request.returns),
            turnover=to_series(request.turnover),
            benchmark_returns=to_series(request.benchmark_returns),
            risk_free_rate=risk_free_rate,
            annual_trading_days=market_state_config.annual_trading_days,
            warmup_periods=warmup_periods,
            trading_costs=to_series(request.trading_costs) if request.trading_costs is not None else None,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return _sanitize_dict(summary)

@app.get("/ml-features")
def ml_features():
    """Features the ML signal supports, grouped by what they need, and the default set."""
    return {"groups": FEATURE_GROUPS, "default": ALL_FEATURES}

@app.get("/catalog")
def catalog():
    """Get the catalog of registered signals and strategy types, and which signals each strategy accepts."""
    return build_catalog()

@app.post("/deployments")
def deployments(strategy_config: dict = Body(...)) -> dict:
    names = [s.get("name", f"strategy_{i}") for i, s in enumerate(strategy_config.get("strategies", []))]
    try:
        deployment = DeploymentDataGateway().create(strategy_config)   # pending until its orders are submitted
        TradingDataGateway().add_deployment(deployment.name)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    logger.info("Created pending deployment %s", deployment.name)

    job_id = str(uuid.uuid4())
    job = _Job(tracker=ProgressTracker(names), config=strategy_config)
    with _JOBS_LOCK:
        _JOBS[job_id] = job
        finished = [k for k, j in _JOBS.items() if j.tracker.status in ("done", "failed", "cancelled")]
        for k in finished[: max(0, len(_JOBS) - _MAX_JOBS)]:
            del _JOBS[k]
    threading.Thread(target=_run_rebalance_job, args=(job, strategy_config, "alpaca", False, "initial"), daemon=True).start()
    logger.info("Started initial deployment job %s for %s strategy", job_id, len(names))
    return {"job_id": job_id}

@app.post("/deployments/{name}/rebalance")
def rebalance_strategy(name: str) -> dict:
    """Rebalance now: preview a deployed strategy's orders from its saved (frozen) config."""
    deployment = DeploymentDataGateway().get(name)
    if deployment is None:
        raise HTTPException(status_code=404, detail=f"No deployment named {name}")
    if deployment.status != "active":
        raise HTTPException(status_code=409, detail=f"{name} is {deployment.status}: deploy and submit it first")
    strategy_config = deployment.config
    job_id = str(uuid.uuid4())
    names = [s.get("name", f"strategy_{i}") for i, s in enumerate(strategy_config.get("strategies", []))]
    job = _Job(tracker=ProgressTracker(names), config=strategy_config)
    with _JOBS_LOCK:
        _JOBS[job_id] = job
        finished = [k for k, j in _JOBS.items() if j.tracker.status in ("done", "failed", "cancelled")]
        for k in finished[: max(0, len(_JOBS) - _MAX_JOBS)]:
            del _JOBS[k]
    threading.Thread(target=_run_rebalance_job, args=(job, strategy_config, "alpaca", False, "manual"), daemon=True).start()
    logger.info("Started rebalance job %s for %s strategy", job_id, len(names))
    return {"job_id": job_id}    

@app.post("/deployments/{job_id}/submit_orders")
def submit(job_id: str) -> list[dict]:
    """Send the orders a finished preview job computed: once, and only on the day they were computed for."""
    with _SUBMIT_LOCK:
        return _submit_preview(job_id)

def _submit_preview(job_id: str) -> list[dict]:
    job = _get_job(job_id)
    if job.tracker.status != "done" or job.result is None or job.config is None:
        raise HTTPException(status_code=409, detail=f"Job {job_id} is {job.tracker.status}")
    if job.result.get("submitted_at"):
        raise HTTPException(status_code=409, detail=f"These orders were already submitted at {job.result['submitted_at']}")
    computed_on = datetime.fromisoformat(job.result["computed_at"]).date()
    if computed_on != datetime.now().date():
        raise HTTPException(status_code=409, detail=f"This preview is from {computed_on}; run a new rebalance")
    name = job.config["strategies"][0]["name"]
    try:
        broker = build_broker("alpaca", deployment_name=name)
        check_preview(job.result, broker)
    except (RuntimeError, ValueError) as exc:   # nothing was sent, so there is nothing to record
        raise HTTPException(status_code=409, detail=str(exc))
    job.result["submitted_at"] = datetime.now().isoformat(timespec="seconds")
    gateway = DeploymentDataGateway()
    try:
        acks = submit_orders(job.result["orders"], broker)
    except Exception as exc:
        logger.exception("Submitting orders for job %s failed", job_id)
        # Some orders may have reached the broker, so the history records the attempt as partial.
        gateway.record_submission(name, job.result, acks=[], error=str(exc))
        raise HTTPException(status_code=502, detail=f"The broker stopped at an order ({exc}). "
                                                    "Earlier orders were sent: check open orders before retrying.")

    acks = [{"id": str(getattr(a, "id", "")), "symbol": getattr(a, "symbol", None),
             "status": str(getattr(a, "status", ""))} for a in acks]
    gateway.record_submission(name, job.result, acks)
    logger.info("Recorded submission of %s orders for %s (job %s)", len(acks), name, job_id)
    return acks

@app.get("/deployments/{job_id}/orders.xlsx")
def preview_orders_excel(job_id: str):
    """The preview's orders as an Excel file: an Orders sheet (with target weights) and a Summary sheet."""
    job = _get_job(job_id)
    if job.tracker.status != "done" or job.result is None or job.config is None:
        raise HTTPException(status_code=409, detail=f"Job {job_id} is {job.tracker.status}")
    r = job.result
    orders = pd.DataFrame(r["orders"], columns=["side", "symbol", "quantity", "estimated_value"])
    orders["target_weight"] = orders["symbol"].map(r["target_weights"]).fillna(0.0)
    summary = pd.DataFrame({"value": {
        "strategy": r["strategy_name"], "reason": r["reason"], "prices as of": r["as_of"],
        "computed at": r["computed_at"], "orders": len(orders),
        "buys ($)": orders.loc[orders["side"] == "buy", "estimated_value"].sum(),
        "sells ($)": orders.loc[orders["side"] == "sell", "estimated_value"].sum(),
        "account equity ($)": r["equity"], "account cash ($)": r["cash"],
        "submitted at": r.get("submitted_at") or "not submitted",
    }})
    buffer = BytesIO()
    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        orders.to_excel(writer, sheet_name="Orders", index=False)
        summary.to_excel(writer, sheet_name="Summary")
    filename = f"orders_{r['strategy_name']}_{r['as_of']}.xlsx"
    return Response(
        content=buffer.getvalue(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )

@app.get("/portfolio")
def portfolio():
    """The Alpaca paper account: cash, equity and one row per position (see Portfolio in runLive.ts)."""
    key, secret = os.environ.get("ALPACA_API_KEY"), os.environ.get("ALPACA_API_SECRET")
    if not key or not secret:
        raise HTTPException(status_code=503, detail="Set ALPACA_API_KEY and ALPACA_API_SECRET, then restart the server")
    from trading_engine.trading_client import AlpacaTradingClient  # alpaca is only needed here
    account = AlpacaTradingClient(key, secret, paper=True).get_portfolio()

    equity = account.cash + sum(p.market_value or 0.0 for p in account.positions.values())

    # Drift is measured against the account's one active deployment (one deployment per account).
    gateway = DeploymentDataGateway()
    active = [d for d in gateway.list() if d.status == "active" and d.account == "alpaca-paper"]
    if len(active) > 1:
        logger.warning("Several active deployments in one account (%s): drift is left blank",
                       ", ".join(d.name for d in active))
    deployment = active[0] if len(active) == 1 else None
    target_weights = gateway.latest_targets(deployment.name) if deployment else None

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
            "positions": sorted(positions, key=lambda r: -(r["market_value"] or 0.0))}

@app.get("/portfolio.xlsx")
def portfolio_excel():
    """The account's positions as an Excel file: a Positions sheet (largest first) and a Summary sheet."""
    account = portfolio()
    positions = pd.DataFrame(account["positions"])
    summary = pd.DataFrame({"value": {
        "as of": account["as_of"], "equity ($)": account["equity"], "cash ($)": account["cash"],
        "invested ($)": positions["market_value"].sum() if not positions.empty else 0.0,
        "positions": len(positions),
    }})
    buffer = BytesIO()
    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        positions.to_excel(writer, sheet_name="Positions", index=False)
        summary.to_excel(writer, sheet_name="Summary")
    filename = f"positions_{account['as_of'][:10]}.xlsx"
    return Response(
        content=buffer.getvalue(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )