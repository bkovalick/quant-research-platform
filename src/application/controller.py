"""The web API. Endpoints only read the request, call a service and return its answer."""
from typing import Optional

from fastapi import Body, FastAPI, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from application import deployment_service, experiment_service, portfolio_service
from application.api_schemas import ComputeSummaryRequest, ExperimentModel
from application.errors import BrokerStopped, Conflict, InvalidInput, NotFound
from application.excel_report import orders_workbook, positions_workbook
from application.experiment_runner import ExperimentRunner
from application.jobs import JOBS
from domain.machine_learning.feature_builder import ALL_FEATURES, FEATURE_GROUPS
from infrastructure.price_csv_store import save_price_csv
from models.experiment import Experiment
from services.catalog import build_catalog
from utils.logging_config import setup_logging

MAX_PRICE_CSV_BYTES = 200 * 1024 * 1024

setup_logging()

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

# The HTTP status each service error becomes. Anything else is a 500, logged with its traceback.
for error, status in {InvalidInput: 400, NotFound: 404, Conflict: 409, BrokerStopped: 502}.items():
    app.add_exception_handler(
        error, lambda request, exc, status=status: JSONResponse(status_code=status, content={"detail": str(exc)}))

def _excel(content: bytes, filename: str) -> Response:
    return Response(
        content=content,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )


# --- Backtests

@app.post("/run-experiment")
def run_experiment(config: dict = Body(...)):
    """Run an experiment and wait for it."""
    return ExperimentRunner(config).run().to_dict()

@app.post("/run-experiment-parallel")
def run_experiment_parallel(config: dict = Body(...)):
    """Run an experiment's strategies in parallel and wait for them."""
    return ExperimentRunner(config).run_parallel().to_dict()

@app.post("/experiments")
def start_experiment(config: dict = Body(...), parallel: bool = False, max_workers: int = 2, persist: bool = False):
    """Start an experiment in the background."""
    return {"job_id": experiment_service.start(config, parallel, max_workers, persist)}

@app.get("/experiments/{job_id}")
def experiment_progress(job_id: str):
    """How far a job is. Works for deploy and rebalance previews too."""
    return JOBS.progress(job_id)

@app.post("/experiments/{job_id}/cancel")
def cancel_experiment(job_id: str):
    """Ask a running job to stop."""
    return JOBS.cancel(job_id)

@app.get("/experiments/{job_id}/result")
def experiment_result(job_id: str):
    """The result of a finished job. Works for deploy and rebalance previews too."""
    return JOBS.finished(job_id).result

@app.post("/save-experiment")
def save_experiment(experiment: Experiment, config: dict = Body(...)):
    """Save an experiment to the database."""
    return experiment_service.save(experiment, config)

@app.post("/load-experiment")
def load_experiment(config: dict) -> Experiment | None:
    return experiment_service.load(config)

@app.post("/list-experiments")
def list_experiments() -> list[Experiment]:
    return experiment_service.list_all()

@app.post("/download")
def download(body: ExperimentModel = Body(...)) -> Response:
    """An experiment's backtest report as an Excel file."""
    return _excel(experiment_service.report(body), f"backtest_report_{body.experiment_id}.xlsx")

@app.post("/compute_summary")
def compute_summary(request: ComputeSummaryRequest) -> dict:
    """Performance metrics for one run over the date window picked in the UI."""
    return experiment_service.compute_summary(request)


# --- What the Lab offers

@app.post("/price-csv")
async def upload_price_csv(request: Request, filename: str = "prices.csv"):
    """Store a price CSV for backtests to use."""
    content = await request.body()
    if len(content) > MAX_PRICE_CSV_BYTES:
        raise HTTPException(status_code=413, detail="The CSV file is larger than 200 MB")
    try:
        return save_price_csv(content, filename)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

@app.get("/ml-features")
def ml_features():
    """Features the ML signal supports, grouped by what they need, and the default set."""
    return {"groups": FEATURE_GROUPS, "default": ALL_FEATURES}

@app.get("/catalog")
def catalog():
    """Registered signals and strategy types, and which signals each strategy accepts."""
    return build_catalog()


# --- Live trading

@app.post("/deployments")
def deploy(strategy_config: dict = Body(...)) -> dict:
    """Deploy a strategy: save it and start previewing its first orders."""
    return {"job_id": deployment_service.deploy(strategy_config)}

@app.post("/deployments/{name}/rebalance")
def rebalance(name: str) -> dict:
    """Rebalance now: start previewing a deployed strategy's orders."""
    return {"job_id": deployment_service.rebalance_now(name)}

@app.post("/deployments/{job_id}/submit_orders")
def submit(job_id: str) -> list[dict]:
    """Send a finished preview's orders to the broker."""
    return deployment_service.submit(job_id)

@app.get("/deployments/{job_id}/pending_orders")
def pending_orders(job_id: str) -> list[dict]:
    """Return the orders that are still pending for the given job."""
    return deployment_service.pending_orders(job_id)

@app.get("/deployments/{job_id}/orders.xlsx")
def orders_excel(job_id: str) -> Response:
    preview = deployment_service.get_preview(job_id)
    return _excel(orders_workbook(preview), f"orders_{preview['strategy_name']}_{preview['as_of']}.xlsx")

@app.get("/portfolio")
def portfolio(deployment: Optional[str] = None) -> dict:
    """The whole Alpaca paper account, or one strategy's part of it (see Portfolio in runLive.ts)."""
    try:
        return portfolio_service.portfolio(deployment)
    except ValueError as exc:     # unknown strategy
        raise HTTPException(status_code=404, detail=str(exc))
    except RuntimeError as exc:   # Alpaca keys not set
        raise HTTPException(status_code=503, detail=str(exc))

@app.get("/portfolio.xlsx")
def portfolio_excel(deployment: Optional[str] = None) -> Response:
    account = portfolio(deployment)
    return _excel(positions_workbook(account), f"positions_{deployment or 'account'}_{account['as_of'][:10]}.xlsx")
