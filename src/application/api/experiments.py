"""Backtest endpoints, and what the Lab offers (catalog, ML features, price uploads)."""
from fastapi import APIRouter, Body, HTTPException, Request, Response

from application.api.responses import excel_response
from application.api.schemas import ComputeSummaryRequest, ExperimentModel
from application.jobs import JOBS
from application.research import experiment_service
from application.research.experiment_runner import ExperimentRunner
from domain.machine_learning.feature_builder import ALL_FEATURES, FEATURE_GROUPS
from infrastructure.price_csv_store import save_price_csv
from models.experiment import Experiment
from services.catalog import build_catalog

MAX_PRICE_CSV_BYTES = 200 * 1024 * 1024

router = APIRouter()


# --- Backtests

@router.post("/run-experiment")
def run_experiment(config: dict = Body(...)):
    """Run an experiment and wait for it."""
    return ExperimentRunner(config).run().to_dict()

@router.post("/run-experiment-parallel")
def run_experiment_parallel(config: dict = Body(...)):
    """Run an experiment's strategies in parallel and wait for them."""
    return ExperimentRunner(config).run_parallel().to_dict()

@router.post("/experiments")
def start_experiment(config: dict = Body(...), parallel: bool = False, max_workers: int = 2, persist: bool = False):
    """Start an experiment in the background."""
    return {"job_id": experiment_service.start(config, parallel, max_workers, persist)}

@router.get("/experiments/{job_id}")
def experiment_progress(job_id: str):
    """How far a job is. Works for deploy and rebalance previews too."""
    return JOBS.progress(job_id)

@router.post("/experiments/{job_id}/cancel")
def cancel_experiment(job_id: str):
    """Ask a running job to stop."""
    return JOBS.cancel(job_id)

@router.get("/experiments/{job_id}/result")
def experiment_result(job_id: str):
    """The result of a finished job. Works for deploy and rebalance previews too."""
    return JOBS.finished(job_id).result

@router.post("/save-experiment")
def save_experiment(experiment: Experiment, config: dict = Body(...)):
    """Save an experiment to the database."""
    return experiment_service.save(experiment, config)

@router.post("/load-experiment")
def load_experiment(config: dict) -> Experiment | None:
    return experiment_service.load(config)

@router.post("/list-experiments")
def list_experiments() -> list[Experiment]:
    return experiment_service.list_all()

@router.post("/download")
def download(body: ExperimentModel = Body(...)) -> Response:
    """An experiment's backtest report as an Excel file."""
    return excel_response(experiment_service.report(body), f"backtest_report_{body.experiment_id}.xlsx")

@router.post("/compute_summary")
def compute_summary(request: ComputeSummaryRequest) -> dict:
    """Performance metrics for one run over the date window picked in the UI."""
    return experiment_service.compute_summary(request)


# --- What the Lab offers

@router.post("/price-csv")
async def upload_price_csv(request: Request, filename: str = "prices.csv"):
    """Store a price CSV for backtests to use."""
    content = await request.body()
    if len(content) > MAX_PRICE_CSV_BYTES:
        raise HTTPException(status_code=413, detail="The CSV file is larger than 200 MB")
    try:
        return save_price_csv(content, filename)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

@router.get("/ml-features")
def ml_features():
    """Features the ML signal supports, grouped by what they need, and the default set."""
    return {"groups": FEATURE_GROUPS, "default": ALL_FEATURES}

@router.get("/catalog")
def catalog():
    """Registered signals and strategy types, and which signals each strategy accepts."""
    return build_catalog()
