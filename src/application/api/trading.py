"""Live trading endpoints: deploy, rebalance, submit, and the broker account."""
from typing import Optional

from fastapi import APIRouter, Body, HTTPException, Response

from application.api.responses import excel_response
from application.api.schemas import AlpacaKeys
from application.trading import deployment_service, portfolio_service, trading_service
from reporting.excel_report import orders_workbook, positions_workbook

router = APIRouter()


@router.post("/alpaca-keys")
def connect_alpaca(keys: AlpacaKeys) -> dict:
    """Connect the Alpaca paper account: check the keys and save them on this computer."""
    trading_service.connect_account(keys.key, keys.secret)
    return {"connected": True}

@router.post("/deployments")
def deploy(strategy_config: dict = Body(...)) -> dict:
    """Deploy a strategy: save it and start previewing its first orders."""
    return {"job_id": deployment_service.deploy(strategy_config)}

@router.post("/deployments/{name}/rebalance")
def rebalance(name: str) -> dict:
    """Rebalance now: start previewing a deployed strategy's orders."""
    return {"job_id": deployment_service.rebalance_now(name)}

@router.post("/deployments/{job_id}/submit_orders")
def submit(job_id: str) -> list[dict]:
    """Send a finished preview's orders to the broker."""
    return deployment_service.submit(job_id)

@router.get("/deployments/{job_id}/orders.xlsx")
def orders_excel(job_id: str) -> Response:
    preview = deployment_service.get_preview(job_id)
    return excel_response(orders_workbook(preview), f"orders_{preview['strategy_name']}_{preview['as_of']}.xlsx")

@router.get("/portfolio")
def portfolio(deployment: Optional[str] = None) -> dict:
    """The whole Alpaca paper account, or one strategy's part of it (see Portfolio in runLive.ts)."""
    try:
        return portfolio_service.portfolio(deployment)
    except ValueError as exc:     # unknown strategy
        raise HTTPException(status_code=404, detail=str(exc))

@router.get("/portfolio.xlsx")
def portfolio_excel(deployment: Optional[str] = None) -> Response:
    account = portfolio(deployment)
    return excel_response(positions_workbook(account), f"positions_{deployment or 'account'}_{account['as_of'][:10]}.xlsx")
