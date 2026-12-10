import threading
import uuid
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Optional
from datetime import datetime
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
from reporting.report_generation import ExcelGenerator
from models.experiment import Experiment
from models.backtest_result import BacktestResult
from models.strategy_run import StrategyRun
from models.experiment_model import ExperimentModel
from infrastructure.strategy_results_data_gateway import ExperimentMetaDataDataGateway, save_experiment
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
    logger.info(f"Received experiment configuration: {config}")
    runner = ExperimentRunner(config)
    experiment_results = runner.run()
    return experiment_results.to_dict()

@app.post("/run-experiment-parallel")
def run_experiment_parallel(config: dict = Body(...)):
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
    resolved_db = _resolve_db(config)
    save_experiment(experiment, resolved_db)
    return {"experiment_id": experiment.experiment_id, "database": resolved_db}

@dataclass
class _Job:
    tracker: ProgressTracker
    result: Optional[dict] = None
    cancel: threading.Event = field(default_factory=threading.Event)

_JOBS: "OrderedDict[str, _Job]" = OrderedDict()
_JOBS_LOCK = threading.Lock()
_MAX_JOBS = 20

def _run_job(job: _Job, config: dict, parallel: bool, max_workers: int, persist: bool) -> None:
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
    with _JOBS_LOCK:
        job = _JOBS.get(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail=f"Unknown job {job_id}")
    return job

@app.post("/price-csv")
async def upload_price_csv(request: Request, filename: str = "prices.csv"):
    """Store a price CSV picked in the browser and return the path to put in data_source.
    The file is the raw request body. It's named by content hash, so uploading the same
    file again reuses the same path (and the same in-process market store)."""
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
    return {"job_id": job_id, **_get_job(job_id).tracker.snapshot()}

@app.post("/experiments/{job_id}/cancel")
def cancel_experiment(job_id: str):
    """Ask a running job to stop. Strategies stop at their next progress report (a data
    download in progress finishes first); the job then ends as "cancelled". Once results
    are being finalized or saved the run can no longer be stopped, and this is a no-op."""
    job = _get_job(job_id)
    if job.tracker.status == "running":
        job.cancel.set()
        job.tracker.set_status("cancelling")
    return {"job_id": job_id, **job.tracker.snapshot()}

@app.get("/experiments/{job_id}/result")
def experiment_result(job_id: str):
    job = _get_job(job_id)
    if job.tracker.status != "done" or job.result is None:
        raise HTTPException(status_code=409, detail=f"Job {job_id} is {job.tracker.status}")
    return job.result

@app.get("/ml-features")
def ml_features():
    """Features the ML signal supports, grouped by what they need, and the default set."""
    return {"groups": FEATURE_GROUPS, "default": ALL_FEATURES}

@app.get("/catalog")
def catalog():
    """Registered signals and strategy types, and which signals each strategy accepts."""
    return build_catalog()

@app.post("/download")
def download(body: ExperimentModel = Body(...)):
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