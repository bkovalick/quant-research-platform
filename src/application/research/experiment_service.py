"""Run backtests in the background, save and load their results, and build their report and statistics."""
import logging
import os
from datetime import datetime
from io import BytesIO
from pathlib import Path
from typing import Optional

import pandas as pd

from analytics.performance_analyzer import PerformanceAnalyzer
from application.api.schemas import ComputeSummaryRequest, ExperimentModel
from application.errors import InvalidInput
from reporting.excel_report import ExcelGenerator
from application.research.experiment_runner import ExperimentRunner
from application.jobs import JOBS, Job, strategy_names
from application.research.result_export import experiment_ui_payload, save_experiment_files
from infrastructure.strategy_results_data_gateway import ExperimentMetaDataDataGateway, save_experiment
from models.backtest_result import BacktestResult, _sanitize_dict
from models.experiment import Experiment
from models.market_config import MarketStateConfig, MarketStoreConfig
from models.strategy_run import StrategyRun

logger = logging.getLogger(__name__)

DEFAULT_RESULTS_DB = "research.duckdb"
RESULTS_DIR = Path(__file__).resolve().parents[2] / "backtest_results"
MAX_PARALLEL_WORKERS = 2


def results_db(config: Optional[dict] = None) -> str:
    """One place that decides which DuckDB file results go to (and are read from)."""
    config = config or {}
    return os.path.abspath(config.get("results_database") or config.get("database_name") or DEFAULT_RESULTS_DB)


def start(config: dict, parallel: bool, max_workers: int, persist: bool) -> str:
    """Start a backtest job; returns its id. `persist` also saves the results to the database."""
    max_workers = max(1, min(max_workers, MAX_PARALLEL_WORKERS))

    def work(job: Job) -> dict:
        runner = ExperimentRunner(config)
        experiment = (runner.run_parallel(job.tracker, max_workers=max_workers, cancel_event=job.cancel)
                      if parallel else runner.run(job.tracker, cancel_event=job.cancel))
        job.tracker.set_status("finalizing")
        payload = experiment_ui_payload(experiment)
        _save_files(experiment)
        if persist:
            _save_to_db(experiment, results_db(config), job)
        return payload

    return JOBS.start(work, strategy_names(config))


def _save_files(experiment: Experiment) -> None:
    """A failed save is logged but doesn't fail the backtest: its results can still be shown."""
    now = datetime.now()
    try:
        save_experiment_files(experiment, RESULTS_DIR / now.strftime("%Y-%m-%d"), now.strftime("%Y%m%d%H%M%S%f"))
    except Exception:
        logger.exception("Writing result files for experiment %s failed", experiment.experiment_id)


def _save_to_db(experiment: Experiment, database: str, job: Job) -> None:
    job.tracker.set_save(database)
    job.tracker.set_status("saving")
    try:
        save_experiment(experiment, database)
        job.tracker.set_save(database, saved=True)
    except Exception as exc:
        logger.exception("Saving experiment %s failed", experiment.experiment_id)
        job.tracker.set_save(database, error=f"{type(exc).__name__}: {exc}")


def save(experiment: Experiment, config: dict) -> dict:
    database = results_db(config)
    save_experiment(experiment, database)
    return {"experiment_id": experiment.experiment_id, "database": database}


def load(config: dict) -> Optional[Experiment]:
    with ExperimentMetaDataDataGateway(results_db(config)) as gateway:
        return gateway.get_experiment_instance(config["experiment_id"])


def list_all() -> list[Experiment]:
    with ExperimentMetaDataDataGateway(results_db()) as gateway:
        return gateway.list_of_experiments() or []


def report(body: ExperimentModel) -> bytes:
    """The backtest report as an Excel file."""
    experiment = Experiment(experiment_id=body.experiment_id, created_at=datetime.now(), market_config=body.market_config)
    for run in body.strategy_runs:
        experiment.add_run(StrategyRun(
            run_id=run.run_id,
            strategy_name=run.strategy_name,
            strategy_config=run.strategy_config,
            metadata=run.metadata,
            monitoring_stats=run.monitoring_stats,
            result=BacktestResult(summary=run.result.summary, series=run.result.series),
        ))
    buffer = BytesIO()
    ExcelGenerator(experiment, buffer).generate_report()
    return buffer.getvalue()


def compute_summary(request: ComputeSummaryRequest) -> dict:
    """Performance metrics for one run over a date window."""
    series = {"returns": request.returns, "turnover": request.turnover, "benchmark_returns": request.benchmark_returns}
    if request.trading_costs is not None:
        series["trading_costs"] = request.trading_costs
    mismatched = [name for name, values in series.items() if len(values) != len(request.dates)]
    if not request.dates or mismatched:
        raise InvalidInput(f"Series must be non-empty and match dates in length: {mismatched}")

    risk_free_rate = MarketStoreConfig.from_dict(request.market_store_config).risk_free_rate
    try:
        market_state_config = MarketStateConfig.from_dict(request.market_state_config)
    except KeyError as exc:
        raise InvalidInput(f"Unknown market frequency or lookback window: {exc}")
    if risk_free_rate is None or risk_free_rate < 0:
        raise InvalidInput("Risk Free Rate cannot be none and must be greater than or equal to 0")

    warmup_periods = request.warmup_periods
    if request.window_offset is not None:
        if request.window_offset < 0:
            raise InvalidInput("window_offset must be non-negative")
        warmup_periods = max(0, market_state_config.lookback_window - request.window_offset)

    index = pd.to_datetime(request.dates)
    try:
        summary = PerformanceAnalyzer().compute_summary(
            **{"trading_costs": None, **{name: pd.Series(values, index=index, dtype=float) for name, values in series.items()}},
            risk_free_rate=risk_free_rate,
            annual_trading_days=market_state_config.annual_trading_days,
            warmup_periods=warmup_periods,
        )
    except ValueError as exc:
        raise InvalidInput(str(exc))
    return _sanitize_dict(summary)
