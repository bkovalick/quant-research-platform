import os
import threading
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Optional
from datetime import datetime
from fastapi import HTTPException
import logging
from pathlib import Path
from utils.logging_config import setup_logging

from application.experiment_runner import ExperimentRunner
from application.progress import ProgressTracker, RunCancelled
from application.result_export import experiment_ui_payload, save_experiment_files
from application.trading_service import rebalance, build_broker
from infrastructure.strategy_results_data_gateway import save_experiment
from services.catalog import build_catalog

DEFAULT_RESULTS_DB = "research.duckdb"
RESULTS_DIR = Path(__file__).resolve().parents[2] / "backtest_results"
UPLOADED_PRICES_DIR = Path(__file__).resolve().parents[2] / "data" / "uploaded_prices"
MAX_PRICE_CSV_BYTES = 200 * 1024 * 1024
MAX_PARALLEL_WORKERS = 2

setup_logging()
logger = logging.getLogger(__name__)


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

def _resolve_db(config: Optional[dict] = None) -> str:
    """One place that decides which DuckDB file results go to (and are read from)."""
    config = config or {}
    db = config.get("results_database") or config.get("database_name") or DEFAULT_RESULTS_DB
    return os.path.abspath(db)